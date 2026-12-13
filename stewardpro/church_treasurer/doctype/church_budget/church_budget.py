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
			return
		# Allow workflow transitions (they only change the status field)
		if before.status != self.status and not self._budget_items_changed(before):
			return
		# Block content edits once approved
		if before.status == "Approved" and "System Manager" not in frappe.get_roles():
			frappe.throw(_("Approved budgets cannot be edited"))

	def _budget_items_changed(self, before):
		return len(self.items) != len(before.items) or any(
			row.amount != (before.items[i].amount if i < len(before.items) else None)
			for i, row in enumerate(self.items)
		)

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

	def on_update(self):
		if self.status == "Approved":
			self._sync_department_budget()

	def _sync_department_budget(self):
		"""Push approved budget to Church Department and recalculate variance."""
		from stewardpro.church_secretary.doctype.church_department.church_department import (
			_refresh_department_expenses,
		)

		expense_ytd = flt(frappe.db.get_value("Church Department", self.department, "expense_ytd") or 0)
		frappe.db.set_value(
			"Church Department",
			self.department,
			{
				"annual_budget": self.total_amount,
				"budget_variance": self.total_amount - expense_ytd,
			},
			update_modified=False,
		)
		_refresh_department_expenses(self.department)

	# ------------------------------------------------------------------
	# Approval stamp helpers (called from workflow actions)
	# ------------------------------------------------------------------
	@frappe.whitelist()
	def stamp_elder_approval(self):
		if "Church Elder" not in frappe.get_roles():
			frappe.throw(_("Only Church Elders can record an elder decision"), frappe.PermissionError)
		self.elder_approved_by = frappe.session.user
		self.elder_approved_on = now_datetime()
		self.flags.in_apply_workflow = True
		self.save()

	@frappe.whitelist()
	def stamp_board_approval(self):
		if "Church Board" not in frappe.get_roles():
			frappe.throw(_("Only Church Board members can record a board decision"), frappe.PermissionError)
		self.board_approved_by = frappe.session.user
		self.board_approved_on = now_datetime()
		self.flags.in_apply_workflow = True
		self.save()
