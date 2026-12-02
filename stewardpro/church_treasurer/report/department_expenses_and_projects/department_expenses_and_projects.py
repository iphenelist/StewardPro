from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Department Manager", "Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("department", "Department", "Link", "Church Department"),
	_column("project", "Project"),
	_column("description", "Description"),
	_column("qty", "Qty", "Float", width=100),
	_column("source", "Source"),
	_column("status", "Request Status"),
	_column("amount", "Amount", "Currency", width=150),
]


def _get_period_dates(period, to_date=None, from_date=None, week_start_day="Sunday"):
	anchor = getdate(to_date or nowdate())
	if period == "Custom Range":
		start = getdate(from_date or anchor.replace(day=1))
	elif period == "Weekly":
		weekdays = {"Monday": 0, "Sunday": 6, "Saturday": 5}
		start = anchor - timedelta(days=(anchor.weekday() - weekdays.get(week_start_day, 6)) % 7)
	elif period == "Monthly":
		start = anchor.replace(day=1)
	elif period == "Bi-Monthly":
		start = anchor.replace(month=((anchor.month - 1) // 2) * 2 + 1, day=1)
	elif period == "Quarterly":
		start = anchor.replace(month=((anchor.month - 1) // 3) * 3 + 1, day=1)
	elif period == "Half-Yearly":
		start = anchor.replace(month=1 if anchor.month <= 6 else 7, day=1)
	elif period == "Annually":
		start = anchor.replace(month=1, day=1)
	else:
		frappe.throw(_("Select a valid reporting period"))
	if start > anchor:
		frappe.throw(_("From Date cannot be later than To Date"))
	return start, anchor


def _authorize():
	role_set = set(frappe.get_roles())
	if "System Manager" not in role_set and not role_set.intersection(_ROLES):
		frappe.throw(_("You do not have permission to access this report"), frappe.PermissionError)


def _get_context(filters):
	filters = frappe._dict(filters or {})
	_authorize()
	settings = frappe.get_cached_doc("Church Settings")
	start, end = _get_period_dates(
		filters.get("period") or "Monthly",
		filters.get("to_date"),
		filters.get("from_date"),
		settings.week_start_day or "Sunday",
	)
	roles = set(frappe.get_roles())
	restricted_departments = None
	if "Church Department Manager" in roles and not roles.intersection(
		{"Church Treasurer", "Church Auditor", "System Manager"}
	):
		restricted_departments = frappe.get_all(
			"Church Department",
			filters={"manager_user": frappe.session.user, "is_active": 1},
			pluck="name",
		)
		requested = filters.get("department")
		if requested:
			if requested not in restricted_departments:
				frappe.throw(_("You may only report on your assigned department"), frappe.PermissionError)
			restricted_departments = [requested]
		if not restricted_departments:
			frappe.throw(_("No active department is assigned to your user"), frappe.PermissionError)
	elif filters.get("department"):
		restricted_departments = [filters.department]
	return frappe._dict(
		filters=filters,
		settings=settings,
		from_date=start,
		to_date=end,
		department=filters.get("department"),
		departments=restricted_departments,
		project=filters.get("project"),
	)


def _chart(title, chart_type, labels, datasets):
	return {
		"title": title,
		"type": chart_type,
		"data": {
			"labels": [str(l) for l in labels],
			"datasets": [{"name": n, "values": [flt(v) for v in vals]} for n, vals in datasets],
		},
	}


def execute(filters=None):
	context = _get_context(filters)
	rows = _run(context)
	dept_totals = {}
	for row in rows:
		if row.amount:
			key = row.department or "Unassigned"
			dept_totals[key] = dept_totals.get(key, 0) + flt(row.amount)
	chart = _chart(
		"Spend by Department",
		"bar",
		list(dept_totals),
		[("Expense", list(dept_totals.values()))],
	)
	return COLUMNS, rows, None, chart, None


def _run(context):
	ExpenseRequest = frappe.qb.DocType("Expense Request")
	ExpenseRequestItem = frappe.qb.DocType("Expense Request Item")
	amount_expr = Sum(ExpenseRequestItem.amount)
	qty_expr = Sum(ExpenseRequestItem.qty)
	q = (
		frappe.qb.from_(ExpenseRequest)
		.inner_join(ExpenseRequestItem)
		.on(ExpenseRequestItem.parent == ExpenseRequest.name)
		.select(
			ExpenseRequest.department,
			ExpenseRequest.project,
			ExpenseRequestItem.description.as_("description"),
			qty_expr.as_("qty"),
			ExpenseRequest.status,
			amount_expr.as_("amount"),
		)
		.where(ExpenseRequest.docstatus == 1)
		.where(
			ExpenseRequest.status.isin(
				["Pending Board Approval", "Pending Treasurer Approval", "Approved", "Completed"]
			)
		)
		.where(ExpenseRequest.request_date >= context.from_date)
		.where(ExpenseRequest.request_date <= context.to_date)
		.groupby(
			ExpenseRequest.department,
			ExpenseRequest.project,
			ExpenseRequestItem.description,
			ExpenseRequest.status,
		)
		.orderby(ExpenseRequest.department)
		.orderby(amount_expr, order=Order.desc)
	)
	if context.departments is not None:
		if not context.departments:
			return []
		q = q.where(ExpenseRequest.department.isin(context.departments))
	elif context.department:
		q = q.where(ExpenseRequest.department == context.department)
	if context.project:
		q = q.where(ExpenseRequest.project == context.project)
	return [
		frappe._dict(
			department=row.department,
			project=row.project,
			description=row.description,
			qty=flt(row.qty),
			source="Expense Request",
			status=row.status,
			amount=flt(row.amount),
		)
		for row in q.run(as_dict=True)
	]
