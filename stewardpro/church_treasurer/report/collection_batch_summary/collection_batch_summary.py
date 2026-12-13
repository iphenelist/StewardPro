from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Auditor"]

_VIEW_SUMMARY = "All Batches Summary"
_VIEW_UNREMITTED = "Unremitted Only"

SUMMARY_COLUMNS = [
	{"fieldname": "week", "label": "Week Starting", "fieldtype": "Date", "width": 140},
	{"fieldname": "batch_count", "label": "Batches", "fieldtype": "Int", "width": 90},
	{"fieldname": "counters", "label": "Counters", "fieldtype": "Data", "width": 140},
	{"fieldname": "tithe", "label": "Tithe", "fieldtype": "Currency", "width": 130},
	{"fieldname": "offering", "label": "Offering", "fieldtype": "Currency", "width": 130},
	{"fieldname": "total", "label": "Total Collected", "fieldtype": "Currency", "width": 150},
]

UNREMITTED_COLUMNS = [
	{"fieldname": "collection_date", "label": "Collection Date", "fieldtype": "Date", "width": 140},
	{
		"fieldname": "batch",
		"label": "Collection Batch",
		"fieldtype": "Link",
		"options": "Collection Batch",
		"width": 200,
	},
	{"fieldname": "tithe", "label": "Tithe Held", "fieldtype": "Currency", "width": 140},
	{
		"fieldname": "conference_offering",
		"label": "Conference Offering Held",
		"fieldtype": "Currency",
		"width": 190,
	},
	{"fieldname": "age_days", "label": "Age (Days)", "fieldtype": "Int", "width": 110},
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
	company = settings.company
	if not company:
		frappe.throw(_("Select a Company in Church Settings to run financial reports"))
	return frappe._dict(
		filters=filters,
		settings=settings,
		company=company,
		from_date=start,
		to_date=end,
		view=filters.get("view") or _VIEW_SUMMARY,
		department=filters.get("department"),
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
	if context.view == _VIEW_UNREMITTED:
		rows = _run_unremitted(context)
		buckets = {"1-30 Days": 0, "31-60 Days": 0, "61-90 Days": 0, "90+ Days": 0}
		for row in rows:
			bucket = (
				"1-30 Days"
				if row.age_days <= 30
				else "31-60 Days"
				if row.age_days <= 60
				else "61-90 Days"
				if row.age_days <= 90
				else "90+ Days"
			)
			buckets[bucket] += row.tithe + row.conference_offering
		chart = _chart(
			"Unremitted Liability Aging",
			"bar",
			list(buckets),
			[("Held", list(buckets.values()))],
		)
		return UNREMITTED_COLUMNS, rows, None, chart, None
	rows = _run_summary(context)
	chart = _chart(
		"Weekly Collection Totals",
		"line",
		[getdate(row.week).strftime("%Y-%m-%d") for row in rows],
		[("Total", [row.total for row in rows])],
	)
	return SUMMARY_COLUMNS, rows, None, chart, None


def _week_start(value, week_start_day):
	weekday = {"Monday": 0, "Sunday": 6, "Saturday": 5}.get(week_start_day, 6)
	value = getdate(value)
	return value - timedelta(days=(value.weekday() - weekday) % 7)


def _run_summary(context):
	CB = frappe.qb.DocType("Collection Batch")
	batch_rows = (
		frappe.qb.from_(CB)
		.select(
			CB.name.as_("batch"),
			CB.collection_date,
			CB.total_tithe,
			CB.total_conference_offering,
			CB.total_local_offering,
			CB.total_amount,
			CB.counter_1,
			CB.counter_2,
			CB.docstatus,
		)
		.where(CB.docstatus.isin([1, 2]))
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.orderby(CB.collection_date)
		.orderby(CB.name)
	)
	if context.department:
		batch_rows = batch_rows.where(CB.department == context.department)
	batch_rows = batch_rows.run(as_dict=True)
	weekly = {}
	for row in batch_rows:
		if row.docstatus != 1:
			continue
		start = _week_start(row.collection_date, context.settings.week_start_day or "Sunday")
		totals = weekly.setdefault(
			start, frappe._dict(batch_count=0, counters=set(), tithe=0, offering=0, total=0)
		)
		totals.batch_count += 1
		totals.counters.update(c for c in (row.counter_1, row.counter_2) if c)
		totals.tithe += flt(row.total_tithe)
		totals.offering += flt(row.total_conference_offering) + flt(row.total_local_offering)
		totals.total += flt(row.total_amount)
	return [
		frappe._dict(
			week=start,
			batch_count=weekly[start].batch_count,
			counters=", ".join(sorted(weekly[start].counters)),
			tithe=weekly[start].tithe,
			offering=weekly[start].offering,
			total=weekly[start].total,
		)
		for start in sorted(weekly)
	]


def _run_unremitted(context):
	CB = frappe.qb.DocType("Collection Batch")
	q = (
		frappe.qb.from_(CB)
		.select(
			CB.name.as_("batch"),
			CB.collection_date,
			CB.total_tithe.as_("tithe"),
			CB.total_conference_offering.as_("conference_offering"),
		)
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.where((CB.remittance.isnull()) | (CB.remittance == ""))
		.where((CB.total_tithe != 0) | (CB.total_conference_offering != 0))
		.orderby(CB.collection_date)
		.orderby(CB.name)
	)
	if context.department:
		q = q.where(CB.department == context.department)
	rows = q.run(as_dict=True)
	return [
		frappe._dict(
			collection_date=row.collection_date,
			batch=row.batch,
			tithe=flt(row.tithe),
			conference_offering=flt(row.conference_offering),
			age_days=(context.to_date - getdate(row.collection_date)).days,
		)
		for row in rows
	]
