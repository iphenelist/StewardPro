import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt, nowdate

from stewardpro.utils import get_money_precision

BOARD_ROLE = "Church Board"
TREASURER_ROLE = "Church Treasurer"
OPEN_STATUSES = ("Pending Elder Approval", "Approved")


class ExpenseRequest(Document):
	def before_insert(self):
		self.requester = frappe.session.user
		self.status = "Draft"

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

		# Allow saves triggered by workflow transitions or our own methods
		if self.flags.get("allow_workflow_save") or self.flags.get("in_apply_workflow"):
			return

		# If only the status changed (workflow transition), allow it
		if self.status != before.status and not self._items_changed(before):
			return

		# Block content edits once the request has left Draft
		if before.status != "Draft":
			frappe.throw(_("Only Draft Expense Requests can be edited"))

	def _items_changed(self, before):
		return len(self.items) != len(before.items) or any(
			row.amount != (before.items[i].amount if i < len(before.items) else None)
			for i, row in enumerate(self.items)
		)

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

		self._enforce_budget_limit()

		for row in self.items:
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: quantity must be positive").format(row.idx))
			if flt(row.rate) < 0:
				frappe.throw(_("Row {0}: rate cannot be negative").format(row.idx))
			if not row.item_code:
				frappe.throw(_("Row {0}: item description is required").format(row.idx))

	def refresh_financial_summary(self):
		department = frappe.db.get_value("Church Department", self.department, "annual_budget")
		self.annual_budget = flt(department or 0)

		year = str(self.request_date or nowdate())[:4]
		start_date = f"{year}-01-01"
		end_date = f"{year}-12-31"

		ER = frappe.qb.DocType("Expense Request")
		result = (
			frappe.qb.from_(ER)
			.select(Coalesce(Sum(ER.total_amount), 0))
			.where(ER.department == self.department)
			.where(ER.status == "Approved")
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

	def _enforce_budget_limit(self):
		"""Block new requests that would exceed the approved budget for the year."""
		annual_budget = frappe.db.get_value("Church Department", self.department, "annual_budget")
		if not annual_budget:
			return  # no budget set — allow, treasurer is aware

		year = str(self.request_date or frappe.utils.nowdate())[:4]
		start_date = f"{year}-01-01"
		end_date = f"{year}-12-31"

		ER = frappe.qb.DocType("Expense Request")
		spent_result = (
			frappe.qb.from_(ER)
			.select(Coalesce(Sum(ER.total_amount), 0))
			.where(ER.department == self.department)
			.where(ER.status == "Approved")
			.where(ER.request_date >= start_date)
			.where(ER.request_date <= end_date)
			.run()
		)
		spent = flt(spent_result[0][0] if spent_result else 0, get_money_precision())

		pending = self.get_pending_commitments()
		available = flt(annual_budget - spent - pending, get_money_precision())

		if flt(self.total_amount, get_money_precision()) > available:
			from frappe.utils import fmt_money

			frappe.throw(
				_(
					"This request ({0}) exceeds the remaining budget for {1}. "
					"Available: {2} (Budget: {3} - Spent: {4} - Other Pending: {5})"
				).format(
					fmt_money(self.total_amount),
					self.department,
					fmt_money(available),
					fmt_money(annual_budget),
					fmt_money(spent),
					fmt_money(pending),
				)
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

	def save_workflow_change(self):
		self.flags.allow_workflow_save = True
		self.save(ignore_permissions=True)

	def on_workflow_complete(self):
		if self.status == "Approved" and not self.journal_entry:
			try:
				from stewardpro.church_treasurer.erpnext_integration import make_expense_je

				je_name = make_expense_je(self)
				if je_name:
					frappe.db.set_value(
						"Expense Request", self.name, "journal_entry", je_name, update_modified=False
					)
			except Exception:
				frappe.log_error(frappe.get_traceback(), "ERPNext JE on Expense Request Approved")
