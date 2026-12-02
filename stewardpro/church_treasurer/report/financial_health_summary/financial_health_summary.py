from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Pastor", "Church Board"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("indicator", "Indicator"),
	_column("value", "Value", "Float", width=160),
	_column("details", "Details"),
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
	)


def _is_leap_year(year):
	return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _total_collections(context):
	CB = frappe.qb.DocType("Collection Batch")
	result = (
		frappe.qb.from_(CB)
		.select(Coalesce(Sum(CB.total_tithe + CB.total_conference_offering + CB.total_local_offering), 0))
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.run()
	)
	return flt(result[0][0] if result else 0)


def _total_remitted(context):
	Rem = frappe.qb.DocType("Remittance")
	result = (
		frappe.qb.from_(Rem)
		.select(Coalesce(Sum(Rem.total_remittance), 0))
		.where(Rem.docstatus == 1)
		.where(Rem.remittance_date >= context.from_date)
		.where(Rem.remittance_date <= context.to_date)
		.run()
	)
	return flt(result[0][0] if result else 0)


def _total_expenses(context):
	ExpReq = frappe.qb.DocType("Expense Request")
	result = (
		frappe.qb.from_(ExpReq)
		.select(Coalesce(Sum(ExpReq.total_amount), 0))
		.where(ExpReq.docstatus == 1)
		.where(ExpReq.status.isin(["Approved", "Completed"]))
		.where(ExpReq.request_date >= context.from_date)
		.where(ExpReq.request_date <= context.to_date)
		.run()
	)
	return flt(result[0][0] if result else 0)


def _department_budget_rows(context):
	departments = frappe.get_all(
		"Church Department",
		filters={"is_active": 1},
		fields=["name", "annual_budget"],
		order_by="department_name asc",
	)
	if not departments:
		return []
	ExpReq = frappe.qb.DocType("Expense Request")
	actuals = (
		frappe.qb.from_(ExpReq)
		.select(ExpReq.department, Sum(ExpReq.total_amount).as_("actual"))
		.where(ExpReq.docstatus == 1)
		.where(ExpReq.status.isin(["Approved", "Completed"]))
		.where(ExpReq.request_date >= context.from_date)
		.where(ExpReq.request_date <= context.to_date)
		.groupby(ExpReq.department)
		.run(as_dict=True)
	)
	actual_by_department = {row.department: flt(row.actual) for row in actuals}
	output = []
	for department in departments:
		annual = flt(department.annual_budget)
		prorated = 0.0
		for year in range(context.from_date.year, context.to_date.year + 1):
			overlap_start = max(context.from_date, date(year, 1, 1))
			overlap_end = min(context.to_date, date(year, 12, 31))
			if overlap_start <= overlap_end:
				days_in_year = 366 if _is_leap_year(year) else 365
				prorated += annual * ((overlap_end - overlap_start).days + 1) / days_in_year
		actual = actual_by_department.get(department.name, 0)
		output.append(frappe._dict(budget=round(prorated, 2), actual=actual))
	return output


def _unremitted_batches(context, all_dates=False):
	CB = frappe.qb.DocType("Collection Batch")
	q = (
		frappe.qb.from_(CB)
		.select(
			CB.name.as_("batch"),
			CB.collection_date,
			(CB.total_tithe + CB.total_conference_offering).as_("amount"),
		)
		.where(CB.docstatus == 1)
		.where(CB.collection_date <= context.to_date)
		.where((CB.remittance.isnull()) | (CB.remittance == ""))
		.where((CB.total_tithe != 0) | (CB.total_conference_offering != 0))
		.orderby(CB.collection_date)
	)
	if not all_dates:
		q = q.where(CB.collection_date >= context.from_date)
	return q.run(as_dict=True)


def _remittance_due_date(collection_date, remittance_day):
	from calendar import monthrange as _mr

	collection_date = getdate(collection_date)
	day = min(max(int(remittance_day or 10), 1), _mr(collection_date.year, collection_date.month)[1])
	due_date = date(collection_date.year, collection_date.month, day)
	if due_date < collection_date:
		next_month = date(
			collection_date.year + (collection_date.month == 12), collection_date.month % 12 + 1, 1
		)
		day = min(max(int(remittance_day or 10), 1), _mr(next_month.year, next_month.month)[1])
		due_date = date(next_month.year, next_month.month, day)
	return due_date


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
	rows = _run(context)
	months = _month_labels(context)
	# Monthly collections and remittances for chart
	CB = frappe.qb.DocType("Collection Batch")
	_DateFmt = __import__("frappe.query_builder.functions", fromlist=["CustomFunction"]).CustomFunction(
		"DATE_FORMAT", ["date_field", "fmt"]
	)
	monthly_income = (
		frappe.qb.from_(CB)
		.select(
			_DateFmt(CB.collection_date, "%%Y-%%m").as_("key"),
			Sum(CB.total_tithe + CB.total_conference_offering + CB.total_local_offering).as_("amount"),
		)
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.groupby(_DateFmt(CB.collection_date, "%%Y-%%m"))
		.orderby(_DateFmt(CB.collection_date, "%%Y-%%m"))
		.run(as_dict=True)
	)
	income_by_month = {r.key: flt(r.amount) for r in monthly_income}
	chart = _chart(
		"Monthly Collections",
		"bar",
		months,
		[("Collections", [income_by_month.get(m, 0) for m in months])],
	)
	return COLUMNS, rows, None, chart, None


def _run(context):
	income = _total_collections(context)
	expense = _total_expenses(context)
	remitted = _total_remitted(context)
	surplus = income - expense
	days = max(1, (context.to_date - context.from_date).days + 1)
	average_monthly_expense = expense / max(days / 30.4375, 1)
	local_fund = income - remitted
	months_covered = local_fund / average_monthly_expense if average_monthly_expense else 0
	budgets = _department_budget_rows(context)
	total_budget = sum(row.budget for row in budgets)
	total_expense_dept = sum(row.actual for row in budgets)
	overdue = sum(
		flt(row.amount)
		for row in _unremitted_batches(context, all_dates=True)
		if _remittance_due_date(row.collection_date, context.settings.remittance_day) < context.to_date
	)
	return [
		frappe._dict(indicator="Total Collections", value=income, details="Submitted Collection Batches"),
		frappe._dict(indicator="Total Expenses", value=expense, details="Approved/Completed Expense Requests"),
		frappe._dict(
			indicator="Surplus / (Deficit)", value=surplus, details="Collections less expenses"
		),
		frappe._dict(
			indicator="Total Remitted to Conference",
			value=remitted,
			details="Submitted Remittances in period",
		),
		frappe._dict(
			indicator="Local Fund Balance",
			value=local_fund,
			details="Total collected less amount remitted",
		),
		frappe._dict(
			indicator="Months of Expenses Covered",
			value=months_covered,
			details="Local fund divided by average monthly expense",
		),
		frappe._dict(
			indicator="Budget Variance",
			value=total_budget - total_expense_dept,
			details="Prorated department budget less actual expenses",
		),
		frappe._dict(
			indicator="Overdue Remittances",
			value=overdue,
			details="Unremitted Tithe and Conference Offering past due date",
		),
	]
