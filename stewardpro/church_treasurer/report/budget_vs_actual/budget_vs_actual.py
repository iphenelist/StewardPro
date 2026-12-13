from datetime import date

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Board", "Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("department", "Department", "Link", "Church Department", width=180),
	_column("annual_budget", "Annual Budget", "Currency", width=140),
	_column("budget_for_period", "Budget for Period", "Currency", width=160),
	_column("actual", "Actual Expense", "Currency", width=150),
	_column("variance", "Variance", "Currency", width=140),
	_column("used_percent", "Budget Used (%)", "Float", width=140),
]


def _authorize():
	role_set = set(frappe.get_roles())
	if "System Manager" not in role_set and not role_set.intersection(_ROLES):
		frappe.throw(_("You do not have permission to access this report"), frappe.PermissionError)


def _is_leap_year(year):
	return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	_authorize()

	fiscal_year = int(filters.get("fiscal_year") or date.today().year)
	period = filters.get("period") or "Year-to-Date"

	year_start = date(fiscal_year, 1, 1)
	year_end = date(fiscal_year, 12, 31)
	today = getdate(nowdate())

	to_date = year_end if period == "Annual" else min(today, year_end)
	days_in_year = 366 if _is_leap_year(fiscal_year) else 365
	days_elapsed = (to_date - year_start).days + 1

	# Role-based department restriction (Church Board only sees their department)
	roles = set(frappe.get_roles())
	restricted_departments = None
	if "Church Board" in roles and not roles.intersection(
		{"Church Treasurer", "Church Auditor", "System Manager"}
	):
		restricted_departments = frappe.get_all(
			"Church Department",
			filters={"manager_user": frappe.session.user, "is_active": 1},
			pluck="name",
		)
		if filters.get("department"):
			if filters.department not in restricted_departments:
				frappe.throw(_("You may only report on your assigned department"), frappe.PermissionError)
			restricted_departments = [filters.department]
		if not restricted_departments:
			frappe.throw(_("No active department is assigned to your user"), frappe.PermissionError)
	elif filters.get("department"):
		restricted_departments = [filters.department]

	# Get active departments
	dept_filters = {"is_active": 1}
	if restricted_departments is not None:
		dept_filters["name"] = ["in", restricted_departments]
	departments = frappe.get_all(
		"Church Department",
		filters=dept_filters,
		fields=["name", "department_name"],
		order_by="department_name asc",
	)
	if not departments:
		return COLUMNS, [], None, None, None

	dept_names = [d.name for d in departments]

	# Budget: from approved Church Budget for this fiscal year
	budgets = frappe.get_all(
		"Church Budget",
		filters={
			"fiscal_year": fiscal_year,
			"status": "Approved",
			"department": ["in", dept_names],
		},
		fields=["department", "total_amount"],
	)
	budget_by_dept = {b.department: flt(b.total_amount) for b in budgets}

	# Actual: from submitted + approved/completed Expense Requests in the period
	ExpReq = frappe.qb.DocType("Expense Request")
	q = (
		frappe.qb.from_(ExpReq)
		.select(ExpReq.department, Sum(ExpReq.total_amount).as_("actual"))
		.where(ExpReq.docstatus == 1)
		.where(ExpReq.status.isin(["Approved", "Completed"]))
		.where(ExpReq.request_date >= year_start)
		.where(ExpReq.request_date <= to_date)
		.where(ExpReq.department.isin(dept_names))
		.groupby(ExpReq.department)
	)
	actual_by_dept = {row.department: flt(row.actual) for row in q.run(as_dict=True)}

	rows = []
	for dept in departments:
		annual = budget_by_dept.get(dept.name, 0)
		if period == "Year-to-Date" and annual:
			budget_for_period = round(annual * days_elapsed / days_in_year, 2)
		else:
			budget_for_period = annual
		actual = actual_by_dept.get(dept.name, 0)
		variance = budget_for_period - actual
		used_pct = (actual / budget_for_period * 100) if budget_for_period else 0
		rows.append(
			frappe._dict(
				department=dept.name,
				annual_budget=annual,
				budget_for_period=budget_for_period,
				actual=actual,
				variance=variance,
				used_percent=round(used_pct, 1),
			)
		)

	labels = [d.department_name for d in departments]
	chart = {
		"title": f"Budget vs Actual — {fiscal_year}",
		"type": "bar",
		"data": {
			"labels": labels,
			"datasets": [
				{"name": "Budget", "values": [flt(r.budget_for_period) for r in rows]},
				{"name": "Actual", "values": [flt(r.actual) for r in rows]},
			],
		},
	}

	return COLUMNS, rows, None, chart, None
