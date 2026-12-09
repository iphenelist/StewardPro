import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from stewardpro.utils import get_money_precision


class ChurchBudget(Document):
	def before_insert(self):
		self.submitted_by = frappe.session.user
		self.status = "Draft"

	def validate(self):
		self._validate_edit_state()
		self._calculate_total()
		self._validate_no_duplicate()

	def _validate_edit_state(self):
		before = self.get_doc_before_save()
		if not before:
			if self.status != "Draft":
				frappe.throw(_("New Church Budgets must start in Draft"))
			return
		if self.flags.get("in_apply_workflow"):
			return
		if before.status != "Draft":
			frappe.throw(_("Only Draft budgets can be edited"))

	def _calculate_total(self):
		precision = get_money_precision()
		total = 0.0
		for row in self.items:
			row.amount = flt(flt(row.quantity) * flt(row.unit_cost), precision)
			total += row.amount
		self.total_amount = flt(total, precision)

	def _validate_no_duplicate(self):
		"""Only one budget per department per fiscal year (excluding self)."""
		filters = {
			"department": self.department,
			"fiscal_year": self.fiscal_year,
			"status": ["not in", ["Rejected"]],
		}
		if self.name:
			filters["name"] = ["!=", self.name]
		existing = frappe.db.get_value("Church Budget", filters, "name")
		if existing:
			frappe.throw(
				_("An active budget for {0} in {1} already exists: {2}").format(
					self.department, self.fiscal_year, existing
				)
			)

	# ------------------------------------------------------------------
	# Workflow helpers (called by Frappe after each workflow-action save)
	# ------------------------------------------------------------------
	def on_workflow_complete(self):
		if self.status == "Approved":
			self._sync_department_budget()

	def _sync_department_budget(self):
		"""Push the approved total_amount into Church Department.annual_budget."""
		frappe.db.set_value(
			"Church Department",
			self.department,
			"annual_budget",
			self.total_amount,
			update_modified=False,
		)

	# ------------------------------------------------------------------
	# Approval stamp helpers (called from workflow actions)
	# ------------------------------------------------------------------
	@frappe.whitelist()
	def stamp_elder_approval(self):
		self.elder_approved_by = frappe.session.user
		self.elder_approved_on = now_datetime()
		self.flags.in_apply_workflow = True
		self.save(ignore_permissions=True)

	@frappe.whitelist()
	def stamp_board_approval(self):
		self.board_approved_by = frappe.session.user
		self.board_approved_on = now_datetime()
		self.flags.in_apply_workflow = True
		self.save(ignore_permissions=True)
