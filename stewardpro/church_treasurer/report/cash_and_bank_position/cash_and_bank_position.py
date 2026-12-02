from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, Sum
from frappe.query_builder.functions import CustomFunction as _CustomFn
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
	col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
	if options:
		col["options"] = options
	return col


COLUMNS = [
	_column("period", "Period"),
	_column("collections", "Collections Received", "Currency", width=160),
	_column("remitted", "Remitted to Conference", "Currency", width=160),
	_column("expenses", "Local Expenses", "Currency", width=150),
	_column("balance", "Estimated Balance", "Currency", width=150),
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
	CB = frappe.qb.DocType("Collection Batch")
	Rem = frappe.qb.DocType("Remittance")
	ExpReq = frappe.qb.DocType("Expense Request")

	monthly_collections = {
		r.key: flt(r.amount)
		for r in (
			frappe.qb.from_(CB)
			.select(
				_DateFmt(CB.collection_date, "%%Y-%%m").as_("key"),
				Sum(CB.total_tithe + CB.total_conference_offering + CB.total_local_offering).as_("amount"),
			)
			.where(CB.docstatus == 1)
			.where(CB.collection_date >= context.from_date)
			.where(CB.collection_date <= context.to_date)
			.groupby(_DateFmt(CB.collection_date, "%%Y-%%m"))
			.run(as_dict=True)
		)
	}
	monthly_remitted = {
		r.key: flt(r.amount)
		for r in (
			frappe.qb.from_(Rem)
			.select(
				_DateFmt(Rem.remittance_date, "%%Y-%%m").as_("key"),
				Sum(Rem.total_remittance).as_("amount"),
			)
			.where(Rem.docstatus == 1)
			.where(Rem.remittance_date >= context.from_date)
			.where(Rem.remittance_date <= context.to_date)
			.groupby(_DateFmt(Rem.remittance_date, "%%Y-%%m"))
			.run(as_dict=True)
		)
	}
	monthly_expenses = {
		r.key: flt(r.amount)
		for r in (
			frappe.qb.from_(ExpReq)
			.select(
				_DateFmt(ExpReq.request_date, "%%Y-%%m").as_("key"),
				Sum(ExpReq.total_amount).as_("amount"),
			)
			.where(ExpReq.docstatus == 1)
			.where(ExpReq.status.isin(["Approved", "Completed"]))
			.where(ExpReq.request_date >= context.from_date)
			.where(ExpReq.request_date <= context.to_date)
			.groupby(_DateFmt(ExpReq.request_date, "%%Y-%%m"))
			.run(as_dict=True)
		)
	}

	months = _month_labels(context)
	rows = []
	running_balance = 0.0
	for m in months:
		coll = monthly_collections.get(m, 0)
		rem = monthly_remitted.get(m, 0)
		exp = monthly_expenses.get(m, 0)
		running_balance += coll - rem - exp
		rows.append(
			frappe._dict(
				period=m,
				collections=coll,
				remitted=rem,
				expenses=exp,
				balance=round(running_balance, 2),
			)
		)

	chart = _chart(
		"Collections vs Remittances",
		"bar",
		months,
		[
			("Collections", [r.collections for r in rows]),
			("Remitted", [r.remitted for r in rows]),
		],
	)
	return COLUMNS, rows, None, chart, None
