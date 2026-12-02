from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("project", "Project"),
	_column("description", "Description"),
	_column("department", "Department", "Link", "Church Department"),
	_column("qty", "Qty", "Float", width=100),
	_column("amount", "Amount", "Currency", width=150),
	_column("status", "Status"),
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
	return frappe._dict(
		filters=filters,
		settings=settings,
		from_date=start,
		to_date=end,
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
	# aggregate by project for chart
	project_totals = {}
	for row in rows:
		if row.amount and row.project:
			project_totals[row.project] = project_totals.get(row.project, 0) + flt(row.amount)
	chart = _chart(
		"Cost by Project",
		"bar",
		list(project_totals),
		[("Amount", list(project_totals.values()))],
	)
	return COLUMNS, rows, None, chart, None


def _run(context):
	"""Expense Request items with a project assigned."""
	ExpReq = frappe.qb.DocType("Expense Request")
	ExpItem = frappe.qb.DocType("Expense Request Item")
	amount_expr = Sum(ExpItem.amount)
	qty_expr = Sum(ExpItem.qty)
	q = (
		frappe.qb.from_(ExpReq)
		.inner_join(ExpItem)
		.on(ExpItem.parent == ExpReq.name)
		.select(
			ExpReq.project,
			ExpItem.description,
			ExpReq.department,
			qty_expr.as_("qty"),
			amount_expr.as_("amount"),
			ExpReq.status,
		)
		.where(ExpReq.docstatus == 1)
		.where(ExpReq.project.isnotnull())
		.where(ExpReq.project != "")
		.where(ExpReq.request_date >= context.from_date)
		.where(ExpReq.request_date <= context.to_date)
		.groupby(ExpReq.project, ExpItem.description, ExpReq.department, ExpReq.status)
		.orderby(ExpReq.project)
		.orderby(amount_expr, order=Order.desc)
	)
	if context.project:
		q = q.where(ExpReq.project == context.project)
	return [
		frappe._dict(
			project=row.project,
			description=row.description,
			department=row.department,
			qty=flt(row.qty),
			amount=flt(row.amount),
			status=row.status,
		)
		for row in q.run(as_dict=True)
	]
