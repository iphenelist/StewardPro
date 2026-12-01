import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, nowdate, now_datetime

from frappe.query_builder.functions import Coalesce, Sum

from stewardpro.utils import get_church_settings, get_money_precision

MANAGER_ROLE = "Church Department Manager"
BOARD_ROLE = "Church Board"
TREASURER_ROLE = "Church Treasurer"
OPEN_STATUSES = ("Pending Board Approval", "Pending Treasurer Approval", "Approved")


class ExpenseRequest(Document):
    def before_insert(self):
        self.requester = frappe.session.user
        self.status = "Draft"
        self.ensure_request_manager()

    def validate(self):
        self.validate_edit_state()
        self.calculate_total()
        self.validate_request()
        if self.status != "Draft":
            self.refresh_financial_summary()

    def validate_edit_state(self):
        before = self.get_doc_before_save()
        if not before:
            if self.status != "Draft":
                frappe.throw(_("New Expense Requests must start in Draft"))
            return

        if self.flags.get("allow_workflow_save"):
            return
        if before.status != "Draft":
            frappe.throw(_("Only Draft Expense Requests can be edited"))
        if self.status != before.status:
            frappe.throw(_("Use the approval actions to change the request status"))

    def calculate_total(self):
        precision = get_money_precision()
        total = 0
        for row in self.items:
            row.amount = flt(flt(row.qty) * flt(row.rate), precision)
            total += row.amount
        self.total_amount = flt(total, precision)

    def validate_request(self):
        if not self.department or not self.items:
            frappe.throw(_("Department and at least one requested item are required"))
        if self.total_amount <= 0:
            frappe.throw(_("The estimated total must be greater than zero"))

        department = frappe.db.get_value("Church Department", self.department, "is_active")
        if not department:
            frappe.throw(_("Select an active Church Department"))

        for row in self.items:
            if flt(row.qty) <= 0:
                frappe.throw(_("Row {0}: quantity must be positive").format(row.idx))
            if flt(row.rate) < 0:
                frappe.throw(_("Row {0}: rate cannot be negative").format(row.idx))
            if not row.description:
                frappe.throw(_("Row {0}: item description is required").format(row.idx))

    def refresh_financial_summary(self):
        department = frappe.db.get_value("Church Department", self.department, "annual_budget")
        self.annual_budget = flt(department or 0)

        # Use calendar year of the request date
        year = str(self.request_date or nowdate())[:4]
        start_date = f"{year}-01-01"
        end_date = f"{year}-12-31"

        ER = frappe.qb.DocType("Expense Request")
        result = (
            frappe.qb.from_(ER)
            .select(Coalesce(Sum(ER.total_amount), 0))
            .where(ER.department == self.department)
            .where(ER.status == "Completed")
            .where(ER.request_date >= start_date)
            .where(ER.request_date <= end_date)
            .run()
        )
        self.budget_spent = flt(result[0][0] if result else 0, get_money_precision())
        self.pending_commitments = self.get_pending_commitments()
        self.budget_remaining = flt(
            self.annual_budget - self.budget_spent - self.pending_commitments,
            get_money_precision(),
        )

    def get_pending_commitments(self):
        filters = {
            "department": self.department,
            "status": ["in", OPEN_STATUSES],
        }
        if self.name:
            filters["name"] = ["!=", self.name]
        amounts = frappe.get_all("Expense Request", filters=filters, pluck="total_amount")
        return flt(sum(flt(a) for a in amounts), get_money_precision())

    def get_is_over_budget(self):
        return self.budget_spent + self.pending_commitments + self.total_amount > self.annual_budget

    def ensure_request_manager(self):
        if frappe.has_role("System Manager"):
            return
        if not frappe.has_role(MANAGER_ROLE):
            frappe.throw(_("Only a Church Department Manager can submit an Expense Request"))
        manager_user = frappe.db.get_value("Church Department", self.department, "manager_user")
        if manager_user != frappe.session.user:
            frappe.throw(_("You are not the manager assigned to this department"))

    def ensure_workflow_role(self, role):
        if not frappe.has_role(role) and not frappe.has_role("System Manager"):
            frappe.throw(_("This action requires the {0} role").format(role))

    def save_workflow_change(self):
        self.flags.allow_workflow_save = True
        self.save(ignore_permissions=True)

    @frappe.whitelist()
    def submit_for_approval(self):
        self.check_permission("write")
        self.reload()
        self.ensure_request_manager()
        if self.status != "Draft":
            frappe.throw(_("Only Draft Expense Requests can be submitted"))
        self.calculate_total()
        self.refresh_financial_summary()
        self.status = "Pending Board Approval" if self.get_is_over_budget() else "Pending Treasurer Approval"
        self.save_workflow_change()

    @frappe.whitelist()
    def board_decision(self, approved, comments=None):
        self.check_permission("write")
        self.reload()
        self.ensure_workflow_role(BOARD_ROLE)
        if self.status != "Pending Board Approval":
            frappe.throw(_("This request is not waiting for a Board decision"))
        approved = cint(approved)
        if not approved and not comments:
            frappe.throw(_("Enter a reason when rejecting an Expense Request"))
        self.status = "Pending Treasurer Approval" if approved else "Rejected"
        self.board_approved_by = frappe.session.user
        self.board_approved_on = now_datetime()
        self.board_decision_note = comments
        self.save_workflow_change()

    @frappe.whitelist()
    def treasurer_decision(self, approved, comments=None):
        self.check_permission("write")
        self.reload()
        self.ensure_workflow_role(TREASURER_ROLE)
        if self.status != "Pending Treasurer Approval":
            frappe.throw(_("This request is not waiting for a Treasurer decision"))
        approved = cint(approved)
        if not approved and not comments:
            frappe.throw(_("Enter a reason when rejecting an Expense Request"))
        if approved:
            self.calculate_total()
            self.refresh_financial_summary()
            if self.get_is_over_budget() and not self.board_approved_by:
                frappe.throw(_("Board approval is required for this over-budget request"))
        self.status = "Approved" if approved else "Rejected"
        self.treasurer_approved_by = frappe.session.user
        self.treasurer_approved_on = now_datetime()
        self.treasurer_decision_note = comments
        self.save_workflow_change()

    @frappe.whitelist()
    def mark_completed(self):
        """Treasurer marks a request as completed after funds have been disbursed."""
        self.check_permission("write")
        self.reload()
        self.ensure_workflow_role(TREASURER_ROLE)
        if self.status != "Approved":
            frappe.throw(_("Only approved Expense Requests can be marked as completed"))
        self.status = "Completed"
        self.save_workflow_change()

    @frappe.whitelist()
    def create_erpnext_transactions(self):
        """Create ERPNext Stock Entry and/or Purchase Invoice/Payment Entry for this request."""
        self.check_permission("write")
        self.reload()
        self.ensure_workflow_role(TREASURER_ROLE)
        if self.status != "Approved":
            frappe.throw(_("Only Approved Expense Requests can generate ERPNext transactions"))
        # TODO: implement Stock Entry creation for stock items and
        # Purchase Invoice + Payment Entry for non-stock items.
        frappe.throw(_("ERPNext transaction creation is not yet implemented for this request"))
