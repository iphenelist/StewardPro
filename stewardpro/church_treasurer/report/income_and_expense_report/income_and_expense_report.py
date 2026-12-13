from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Elder", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("type", "Type", width=100),
	_column("category", "Category"),
	_column("department", "Department", "Link", "Church Department"),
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
	restricted_departments = None
	if filters.get("department"):
		restricted_departments = [filters.department]
	return frappe._dict(
		filters=filters,
		settings=settings,
		from_date=start,
		to_date=end,
		department=filters.get("department"),
		departments=restricted_departments,
		service_type=filters.get("service_type"),
	)


def _income_rows(context):
	"""Income from Collection Contributions grouped by department and service type."""
	CB = frappe.qb.DocType("Collection Batch")
	CC = frappe.qb.DocType("Collection Contribution")
	tithe_expr = Sum(CC.tithe_amount)
	offering_expr = Sum(CC.offering_amount)
	q = (
		frappe.qb.from_(CC)
		.inner_join(CB)
		.on(CB.name == CC.parent)
		.select(
			CB.department,
			CB.service_type.as_("category"),
			tithe_expr.as_("tithe"),
			offering_expr.as_("offering"),
		)
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.groupby(CB.department, CB.service_type)
		.orderby(CB.department, CB.service_type)
	)
	if context.service_type:
		q = q.where(CB.service_type == context.service_type)
	if context.departments is not None:
		if not context.departments:
			return []
		q = q.where(CB.department.isin(context.departments))
	out = []
	for row in q.run(as_dict=True):
		dept = row.department or None
		if flt(row.tithe):
			out.append(
				frappe._dict(
					type="Income",
					category=_("Tithe") + f" ({row.category})",
					department=dept,
					amount=flt(row.tithe),
				)
			)
		if flt(row.offering):
			out.append(
				frappe._dict(
					type="Income",
					category=_("Offering") + f" ({row.category})",
					department=dept,
					amount=flt(row.offering),
				)
			)
	return out


def _expense_rows(context):
	"""Expenses from approved/completed Expense Requests, grouped by department."""
	ExpReq = frappe.qb.DocType("Expense Request")
	q = (
		frappe.qb.from_(ExpReq)
		.select(
			ExpReq.department,
			ExpReq.department.as_("category"),
			Sum(ExpReq.total_amount).as_("amount"),
		)
		.where(ExpReq.docstatus == 1)
		.where(ExpReq.status.isin(["Approved", "Completed"]))
		.where(ExpReq.request_date >= context.from_date)
		.where(ExpReq.request_date <= context.to_date)
		.groupby(ExpReq.department)
		.orderby(ExpReq.department)
	)
	if context.departments is not None:
		if not context.departments:
			return []
		q = q.where(ExpReq.department.isin(context.departments))
	return [
		frappe._dict(type="Expense", category=row.category, department=row.department, amount=flt(row.amount))
		for row in q.run(as_dict=True)
	]


def _month_labels(context):
	labels = []
	current = context.from_date.replace(day=1)
	end = context.to_date.replace(day=1)
	while current <= end:
		labels.append(current.strftime("%Y-%m"))
		if current.month == 12:
			current = date(current.year + 1, 1, 1)
		else:
			current = date(current.year, current.month + 1, 1)
	return labels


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
	income_rows = _income_rows(context)
	expense_rows = _expense_rows(context)
	rows = income_rows + expense_rows

	total_income = flt(sum(r.amount for r in income_rows))
	total_expense = flt(sum(r.amount for r in expense_rows))
	net = flt(total_income - total_expense)

	# pie chart of income by category
	labels = [r.category for r in income_rows]
	chart = _chart(
		"Income by Category",
		"pie",
		labels,
		[("Income", [r.amount for r in income_rows])],
	)
	settings = frappe.get_cached_doc("Church Settings")
	currency = settings.currency or None
	summary = [
		{"value": total_income, "label": _("Total Income"), "datatype": "Currency", "currency": currency},
		{"value": total_expense, "label": _("Total Expense"), "datatype": "Currency", "currency": currency},
		{
			"value": net,
			"label": _("Net (Income - Expense)"),
			"datatype": "Currency",
			"currency": currency,
			"indicator": "Green" if net >= 0 else "Red",
		},
	]
	return COLUMNS, rows, None, chart, summary
