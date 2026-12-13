import datetime

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count, Sum
from frappe.utils import flt

MANAGER_ROLE = "Church Board"


def setup_all_department_cost_centers():
	"""One-off: create cost centers for all existing departments."""
	for dept in frappe.get_all("Church Department", fields=["name"]):
		doc = frappe.get_doc("Church Department", dept.name)
		_ensure_cost_center(doc)
	frappe.db.commit()
	print("Done — cost centers created for all departments.")


def _ensure_cost_center(department):
	"""Auto-create the department cost center group and department cost center if missing."""
	if department.cost_center:
		return
	settings = frappe.get_cached_doc("Church Settings")
	company = getattr(settings, "company", None)
	if not company:
		return
	abbr = frappe.db.get_value("Company", company, "abbr") or ""

	group = getattr(settings, "department_cost_center_group", None)
	if not group:
		group_name = f"Departments - {abbr}" if abbr else "Departments"
		if not frappe.db.exists("Cost Center", group_name):
			default_cc = getattr(settings, "default_cost_center", None)
			parent_cc = (
				frappe.db.get_value("Cost Center", default_cc, "parent_cost_center") if default_cc else None
			)
			if not parent_cc:
				return
			frappe.get_doc(
				{
					"doctype": "Cost Center",
					"cost_center_name": "Departments",
					"parent_cost_center": parent_cc,
					"is_group": 1,
					"company": company,
				}
			).insert(ignore_permissions=True)
		group = group_name
		frappe.db.set_value("Church Settings", "Church Settings", "department_cost_center_group", group)

	cc_name = f"{department.department_name} - {abbr}" if abbr else department.department_name
	if not frappe.db.exists("Cost Center", cc_name):
		frappe.get_doc(
			{
				"doctype": "Cost Center",
				"cost_center_name": department.department_name,
				"parent_cost_center": group,
				"is_group": 0,
				"company": company,
			}
		).insert(ignore_permissions=True)
	frappe.db.set_value("Church Department", department.name, "cost_center", cc_name)


def _refresh_department_expenses(department_name):
	"""Recompute expense_ytd / budget_variance and rebuild the expense_log child table."""
	year = datetime.date.today().year
	year_start = datetime.date(year, 1, 1)
	year_end = datetime.date(year, 12, 31)

	expenses = frappe.get_all(
		"Expense Request",
		filters={
			"department": department_name,
			"docstatus": ["!=", 2],
			"status": "Approved",
			"request_date": ["between", [str(year_start), str(year_end)]],
		},
		fields=["name", "request_date", "reason", "total_amount", "status"],
		order_by="request_date asc",
	)

	expense_ytd = flt(sum(flt(e.total_amount) for e in expenses), 2)
	annual_budget = flt(frappe.db.get_value("Church Department", department_name, "annual_budget") or 0)
	budget_variance = annual_budget - expense_ytd

	frappe.db.set_value(
		"Church Department",
		department_name,
		{"expense_ytd": expense_ytd, "budget_variance": budget_variance},
		update_modified=False,
	)

	# Rebuild child table
	frappe.db.delete("Church Department Expense Log", {"parent": department_name})
	for idx, e in enumerate(expenses, start=1):
		row = frappe.new_doc("Church Department Expense Log")
		row.update(
			{
				"parent": department_name,
				"parenttype": "Church Department",
				"parentfield": "expense_log",
				"idx": idx,
				"expense_request": e.name,
				"expense_date": e.request_date,
				"description": e.reason or e.name,
				"amount": e.total_amount,
				"status": e.status,
			}
		)
		row.db_insert()

	frappe.clear_cache(doctype="Church Department")


def on_expense_request_change(doc, method):
	"""Called from doc_events when an Expense Request is submitted/cancelled/updated."""
	if doc.department:
		_refresh_department_expenses(doc.department)


@frappe.whitelist()
def get_financial_health(department):
	"""Return budget, expense, income and monthly breakdown for the department popup."""
	frappe.has_permission("Church Department", "read", department, throw=True)
	year = datetime.date.today().year
	year_start = datetime.date(year, 1, 1)
	year_end = datetime.date(year, 12, 31)

	dept = frappe.get_doc("Church Department", department)

	# Monthly expenses
	ExpReq = frappe.qb.DocType("Expense Request")
	expense_rows = (
		frappe.qb.from_(ExpReq)
		.select(ExpReq.request_date, ExpReq.total_amount)
		.where(ExpReq.department == department)
		.where(ExpReq.docstatus != 2)
		.where(ExpReq.status == "Approved")
		.where(ExpReq.request_date >= str(year_start))
		.where(ExpReq.request_date <= str(year_end))
		.run(as_dict=True)
	)

	monthly = {m: 0.0 for m in range(1, 13)}
	for e in expense_rows:
		if e.request_date:
			d = (
				e.request_date
				if isinstance(e.request_date, datetime.date)
				else frappe.utils.getdate(e.request_date)
			)
			monthly[d.month] += flt(e.total_amount)

	# Income from department's collection batch offerings
	CB = frappe.qb.DocType("Collection Batch")
	CC = frappe.qb.DocType("Collection Contribution")
	income_rows = (
		frappe.qb.from_(CB)
		.join(CC)
		.on(CC.parent == CB.name)
		.select(Sum(CC.offering_amount).as_("income"))
		.where(CB.department == department)
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= str(year_start))
		.where(CB.collection_date <= str(year_end))
		.run(as_dict=True)
	)
	income = flt((income_rows[0].income or 0) if income_rows else 0, 2)

	month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

	return {
		"budget": flt(dept.annual_budget or 0, 2),
		"expense": flt(dept.expense_ytd or 0, 2),
		"income": income,
		"monthly_labels": month_names,
		"monthly_expenses": [round(monthly[m], 2) for m in range(1, 13)],
	}


def _revoke_manager_role_if_unneeded(user):
	if not user:
		return
	CD = frappe.qb.DocType("Church Department")
	count = (
		frappe.qb.from_(CD)
		.select(Count("*"))
		.where((CD.manager_user == user) & (CD.is_active == 1))
		.run()[0][0]
	)
	if not count:
		frappe.get_doc("User", user).remove_roles(MANAGER_ROLE)


class ChurchDepartment(Document):
	def validate(self):
		pass

	def after_insert(self):
		_ensure_cost_center(self)

	def on_update(self):
		_ensure_cost_center(self)
		before = self.get_doc_before_save()
		old_user = before.manager_user if before else None
		if old_user and old_user != self.manager_user:
			self.remove_manager_permission(old_user)
			_revoke_manager_role_if_unneeded(old_user)
		if self.manager_user:
			self.add_manager_permission(self.manager_user)

	def on_trash(self):
		if self.manager_user:
			self.remove_manager_permission(self.manager_user)
			_revoke_manager_role_if_unneeded(self.manager_user)

	@frappe.whitelist()
	def refresh_expense_summary(self):
		_refresh_department_expenses(self.name)

	def add_manager_permission(self, user):
		if MANAGER_ROLE not in frappe.get_roles(user):
			frappe.get_doc("User", user).add_roles(MANAGER_ROLE)
		if not frappe.db.exists(
			"User Permission", {"user": user, "allow": "Church Department", "for_value": self.name}
		):
			frappe.get_doc(
				{
					"doctype": "User Permission",
					"user": user,
					"allow": "Church Department",
					"for_value": self.name,
					"apply_to_all_doctypes": 1,
				}
			).insert(ignore_permissions=True)

	def remove_manager_permission(self, user):
		for name in frappe.get_all(
			"User Permission", filters={"user": user, "allow": "Church Department", "for_value": self.name}
		):
			frappe.delete_doc("User Permission", name.name, ignore_permissions=True)
