from calendar import monthrange
from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Elder", "Church Auditor"]

_VIEW_DETAIL = "Detail by Remittance"
_VIEW_SUMMARY = "Monthly Summary"

DETAIL_COLUMNS = [
	{
		"fieldname": "remittance",
		"label": "Remittance",
		"fieldtype": "Link",
		"options": "Remittance",
		"width": 180,
	},
	{"fieldname": "remittance_date", "label": "Remittance Date", "fieldtype": "Date", "width": 130},
	{
		"fieldname": "payment_account",
		"label": "Paid From (Church Account)",
		"fieldtype": "Link",
		"options": "Account",
		"width": 200,
	},
	{
		"fieldname": "conference_bank_account",
		"label": "Paid To (Conference Account)",
		"fieldtype": "Link",
		"options": "Bank Account",
		"width": 200,
	},
	{
		"fieldname": "collection_batch",
		"label": "Collection Batch",
		"fieldtype": "Link",
		"options": "Collection Batch",
		"width": 190,
	},
	{"fieldname": "collection_date", "label": "Collection Date", "fieldtype": "Date", "width": 130},
	{"fieldname": "service_type", "label": "Service Type", "fieldtype": "Data", "width": 130},
	{
		"fieldname": "department",
		"label": "Department",
		"fieldtype": "Link",
		"options": "Church Department",
		"width": 160,
	},
	{"fieldname": "tithe", "label": "Tithe", "fieldtype": "Currency", "width": 130},
	{
		"fieldname": "conference_offering",
		"label": "Conference Offering",
		"fieldtype": "Currency",
		"width": 160,
	},
	{"fieldname": "total", "label": "Total", "fieldtype": "Currency", "width": 130},
]

SUMMARY_COLUMNS = [
	{"fieldname": "month", "label": "Month", "fieldtype": "Data", "width": 110},
	{"fieldname": "due", "label": "Collected for Remittance", "fieldtype": "Currency", "width": 180},
	{"fieldname": "paid", "label": "Remitted", "fieldtype": "Currency", "width": 150},
	{"fieldname": "outstanding", "label": "Outstanding", "fieldtype": "Currency", "width": 150},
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
		filters.get("period") or "Annually",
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
		view=filters.get("view") or _VIEW_DETAIL,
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


# ─── Detail view ────────────────────────────────────────────────────────────


def _run_detail(context):
	"""
	One row per collection batch per submitted remittance, filtered by remittance_date.
	Adds a subtotal row after each remittance group.
	Unremitted batches in the period appear at the bottom.
	"""
	Rem = frappe.qb.DocType("Remittance")
	RB = frappe.qb.DocType("Remittance Batch")
	CB = frappe.qb.DocType("Collection Batch")

	batch_rows = (
		frappe.qb.from_(RB)
		.inner_join(Rem)
		.on(Rem.name == RB.parent)
		.inner_join(CB)
		.on(CB.name == RB.collection_batch)
		.select(
			Rem.name.as_("remittance"),
			Rem.remittance_date,
			Rem.payment_account,
			Rem.conference_bank_account,
			RB.collection_batch,
			CB.collection_date,
			CB.service_type,
			CB.department,
			RB.tithe_amount.as_("tithe"),
			RB.conference_offering_amount.as_("conference_offering"),
		)
		.where(Rem.docstatus == 1)
		.where(Rem.remittance_date >= context.from_date)
		.where(Rem.remittance_date <= context.to_date)
		.where(RB.parenttype == "Remittance")
		.orderby(Rem.remittance_date)
		.orderby(Rem.name)
		.orderby(CB.collection_date)
		.orderby(RB.collection_batch)
		.run(as_dict=True)
	)

	rows = []
	total_tithe = total_offering = total_all = 0.0
	current_rem = None
	sub_tithe = sub_offering = 0.0

	def _flush_subtotal():
		if current_rem is None:
			return
		rows.append(
			frappe._dict(
				remittance=None,
				remittance_date=None,
				payment_account=None,
				conference_bank_account=None,
				collection_batch=_("Subtotal — {0}").format(current_rem),
				collection_date=None,
				service_type=None,
				department=None,
				tithe=sub_tithe,
				conference_offering=sub_offering,
				total=sub_tithe + sub_offering,
				_bold=True,
			)
		)

	for row in batch_rows:
		if row.remittance != current_rem:
			_flush_subtotal()
			current_rem = row.remittance
			sub_tithe = sub_offering = 0.0

		tithe = flt(row.tithe)
		offering = flt(row.conference_offering)
		total = tithe + offering
		sub_tithe += tithe
		sub_offering += offering
		total_tithe += tithe
		total_offering += offering
		total_all += total

		rows.append(
			frappe._dict(
				remittance=row.remittance,
				remittance_date=row.remittance_date,
				payment_account=row.payment_account,
				conference_bank_account=row.conference_bank_account,
				collection_batch=row.collection_batch,
				collection_date=row.collection_date,
				service_type=row.service_type,
				department=row.department,
				tithe=tithe,
				conference_offering=offering,
				total=total,
			)
		)

	_flush_subtotal()

	# Unremitted batches in the period
	unremitted = _unremitted_batches(context)
	if unremitted:
		rows.append(
			frappe._dict(
				remittance=_("⚠ Not Yet Remitted"),
				remittance_date=None,
				payment_account=None,
				conference_bank_account=None,
				collection_batch=None,
				collection_date=None,
				service_type=None,
				department=None,
				tithe=None,
				conference_offering=None,
				total=None,
				_bold=True,
			)
		)
		pend_tithe = pend_offering = 0.0
		for b in unremitted:
			t = flt(b.total_tithe)
			o = flt(b.total_conference_offering)
			pend_tithe += t
			pend_offering += o
			rows.append(
				frappe._dict(
					remittance=None,
					remittance_date=None,
					payment_account=None,
					conference_bank_account=None,
					collection_batch=b.name,
					collection_date=b.collection_date,
					service_type=b.service_type,
					department=b.department,
					tithe=t,
					conference_offering=o,
					total=t + o,
				)
			)
		rows.append(
			frappe._dict(
				remittance=None,
				remittance_date=None,
				payment_account=None,
				conference_bank_account=None,
				collection_batch=_("Pending Subtotal"),
				collection_date=None,
				service_type=None,
				department=None,
				tithe=pend_tithe,
				conference_offering=pend_offering,
				total=pend_tithe + pend_offering,
				_bold=True,
			)
		)

	settings = context.settings
	currency = getattr(settings, "currency", None)
	summary = [
		{
			"value": total_tithe,
			"label": _("Total Tithe Remitted"),
			"datatype": "Currency",
			"currency": currency,
		},
		{
			"value": total_offering,
			"label": _("Total Conference Offering Remitted"),
			"datatype": "Currency",
			"currency": currency,
		},
		{
			"value": total_all,
			"label": _("Grand Total Remitted"),
			"datatype": "Currency",
			"currency": currency,
			"indicator": "Green" if total_all > 0 else "Grey",
		},
	]
	return rows, summary


def _unremitted_batches(context):
	CB = frappe.qb.DocType("Collection Batch")
	return (
		frappe.qb.from_(CB)
		.select(
			CB.name,
			CB.collection_date,
			CB.service_type,
			CB.department,
			CB.total_tithe,
			CB.total_conference_offering,
		)
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.where((CB.remittance.isnull()) | (CB.remittance == ""))
		.where((CB.total_tithe > 0) | (CB.total_conference_offering > 0))
		.orderby(CB.collection_date)
		.orderby(CB.name)
		.run(as_dict=True)
	)


# ─── Monthly summary view (kept from original) ──────────────────────────────


def _run_monthly_summary(context):
	CB = frappe.qb.DocType("Collection Batch")
	cb_date_expr = _DateFmt(CB.collection_date, "%%Y-%%m")
	due_rows = (
		frappe.qb.from_(CB)
		.select(cb_date_expr.as_("month"), Sum(CB.total_tithe + CB.total_conference_offering).as_("due"))
		.where(CB.docstatus == 1)
		.where(CB.collection_date >= context.from_date)
		.where(CB.collection_date <= context.to_date)
		.groupby(cb_date_expr)
		.orderby(cb_date_expr)
		.run(as_dict=True)
	)
	Remittance = frappe.qb.DocType("Remittance")
	rem_date_expr = _DateFmt(Remittance.remittance_date, "%%Y-%%m")
	paid_rows = (
		frappe.qb.from_(Remittance)
		.select(rem_date_expr.as_("month"), Sum(Remittance.total_remittance).as_("paid"))
		.where(Remittance.docstatus == 1)
		.where(Remittance.remittance_date >= context.from_date)
		.where(Remittance.remittance_date <= context.to_date)
		.groupby(rem_date_expr)
		.orderby(rem_date_expr)
		.run(as_dict=True)
	)
	due_by_month = {row.month: flt(row.due) for row in due_rows}
	paid_by_month = {row.month: flt(row.paid) for row in paid_rows}
	outstanding_by_month = {}
	for row in _unremitted_batches(context):
		month = getdate(row.collection_date).strftime("%Y-%m")
		outstanding_by_month[month] = (
			outstanding_by_month.get(month, 0) + flt(row.total_tithe) + flt(row.total_conference_offering)
		)
	return [
		frappe._dict(
			month=month,
			due=due_by_month.get(month, 0),
			paid=paid_by_month.get(month, 0),
			outstanding=outstanding_by_month.get(month, 0),
		)
		for month in sorted(set(due_by_month) | set(paid_by_month) | set(outstanding_by_month))
	]


# ─── Entry point ────────────────────────────────────────────────────────────


def execute(filters=None):
	context = _get_context(filters)

	if context.view == _VIEW_SUMMARY:
		rows = _run_monthly_summary(context)
		chart = _chart(
			"Collected vs Remitted by Month",
			"bar",
			[row.month for row in rows],
			[
				("Collected for Remittance", [row.due for row in rows]),
				("Remitted", [row.paid for row in rows]),
			],
		)
		return SUMMARY_COLUMNS, rows, None, chart, None

	# Default: detail view
	rows, summary = _run_detail(context)

	# Chart: total remitted per remittance
	rem_totals = {}
	for row in rows:
		if row.remittance and row.collection_batch and not str(row.collection_batch).startswith("Subtotal"):
			rem_totals[row.remittance] = rem_totals.get(row.remittance, 0) + flt(row.total)

	chart = _chart(
		"Amount Remitted per Remittance",
		"bar",
		list(rem_totals.keys()),
		[("Total Remitted", list(rem_totals.values()))],
	)
	return DETAIL_COLUMNS, rows, None, chart, summary
