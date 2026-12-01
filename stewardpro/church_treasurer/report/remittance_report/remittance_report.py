from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn, Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Pastor", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("month", "Month"),
    _column("due", "Collected for Remittance", "Currency", width=170),
    _column("paid", "Remitted", "Currency", width=150),
    _column("outstanding", "Outstanding", "Currency", width=150),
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
    company = settings.church_name
    if not company:
        frappe.throw(_("Select a Company in Church Settings to run financial reports"))
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=company,
        from_date=start,
        to_date=end,
    )


def _unremitted_batches(context, all_dates=False):
    CB = frappe.qb.DocType("Collection Batch")
    q = (
        frappe.qb.from_(CB)
        .select(
            CB.name.as_("batch"),
            CB.collection_date,
            CB.total_tithe.as_("tithe"),
            CB.total_conference_offering.as_("conference_offering"),
            (CB.total_tithe + CB.total_conference_offering).as_("amount"),
        )
        .where(CB.docstatus == 1)
        .where(CB.company == context.company)
        .where(CB.collection_date <= context.to_date)
        .where((CB.remittance.isnull()) | (CB.remittance == ""))
        .where((CB.total_tithe != 0) | (CB.total_conference_offering != 0))
        .orderby(CB.collection_date)
        .orderby(CB.name)
    )
    if not all_dates:
        q = q.where(CB.collection_date >= context.from_date)
    return q.run(as_dict=True)


def _remittance_due_date(collection_date, remittance_day):
    collection_date = getdate(collection_date)
    day = min(max(int(remittance_day or 10), 1), monthrange(collection_date.year, collection_date.month)[1])
    due_date = date(collection_date.year, collection_date.month, day)
    if due_date < collection_date:
        next_month = date(collection_date.year + (collection_date.month == 12), collection_date.month % 12 + 1, 1)
        day = min(max(int(remittance_day or 10), 1), monthrange(next_month.year, next_month.month)[1])
        due_date = date(next_month.year, next_month.month, day)
    return due_date


def _remittance_monthly(context):
    CB = frappe.qb.DocType("Collection Batch")
    cb_date_expr = _DateFmt(CB.collection_date, "%%Y-%%m")
    due_rows = (
        frappe.qb.from_(CB)
        .select(cb_date_expr.as_("month"), Sum(CB.total_tithe + CB.total_conference_offering).as_("due"))
        .where(CB.docstatus == 1)
        .where(CB.company == context.company)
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
        .where(Remittance.company == context.company)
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
        outstanding_by_month[month] = outstanding_by_month.get(month, 0) + flt(row.amount)
    return [
        frappe._dict(
            month=month,
            due=due_by_month.get(month, 0),
            paid=paid_by_month.get(month, 0),
            outstanding=outstanding_by_month.get(month, 0),
        )
        for month in sorted(set(due_by_month) | set(paid_by_month) | set(outstanding_by_month))
    ]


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
    rows = _remittance_monthly(context)
    chart = _chart(
        "Collected vs Remitted by Month", "bar",
        [row.month for row in rows],
        [
            ("Collected for Remittance", [row.due for row in rows]),
            ("Remitted", [row.paid for row in rows]),
        ],
    )
    return COLUMNS, rows, None, chart, None
