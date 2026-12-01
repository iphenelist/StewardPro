from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn, Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("week", "Week Starting", "Date"),
    _column("batch_count", "Batches", "Int", width=90),
    _column("counters", "Counters"),
    _column("tithe", "Tithe", "Currency", width=130),
    _column("offering", "Offering", "Currency", width=130),
    _column("total", "Total Collected", "Currency", width=150),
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


def _collection_rows(context):
    CB = frappe.qb.DocType("Collection Batch")
    return (
        frappe.qb.from_(CB)
        .select(
            CB.name.as_("batch"), CB.collection_date, CB.service_type,
            CB.total_tithe, CB.total_conference_offering, CB.total_local_offering,
            CB.total_amount, CB.counter_1, CB.counter_2, CB.owner,
            CB.modified_by, CB.docstatus, CB.creation, CB.modified,
        )
        .where(CB.docstatus.isin([1, 2]))
        .where(CB.company == context.company)
        .where(CB.collection_date >= context.from_date)
        .where(CB.collection_date <= context.to_date)
        .orderby(CB.collection_date)
        .orderby(CB.name)
        .run(as_dict=True)
    )


def _monthly_collection_totals(context):
    CB = frappe.qb.DocType("Collection Batch")
    date_expr = _DateFmt(CB.collection_date, "%%Y-%%m")
    return (
        frappe.qb.from_(CB)
        .select(
            date_expr.as_("period"),
            Sum(CB.total_tithe).as_("tithe"),
            Sum(CB.total_conference_offering + CB.total_local_offering).as_("offering"),
            Sum(CB.total_amount).as_("total"),
        )
        .where(CB.docstatus == 1)
        .where(CB.company == context.company)
        .where(CB.collection_date >= context.from_date)
        .where(CB.collection_date <= context.to_date)
        .groupby(date_expr)
        .orderby(date_expr)
        .run(as_dict=True)
    )


def _week_start(value, week_start_day):
    weekday = {"Monday": 0, "Sunday": 6, "Saturday": 5}.get(week_start_day, 6)
    value = getdate(value)
    return value - timedelta(days=(value.weekday() - weekday) % 7)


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
    chart = _chart(
        "Weekly Collection Totals", "line",
        [getdate(row.week).strftime("%Y-%m-%d") for row in rows],
        [("Total", [row.total for row in rows])],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    weekly = {}
    for row in _collection_rows(context):
        if row.docstatus != 1:
            continue
        start = _week_start(row.collection_date, context.settings.week_start_day or "Sunday")
        totals = weekly.setdefault(start, frappe._dict(batch_count=0, counters=set(), tithe=0, offering=0, total=0))
        totals.batch_count += 1
        totals.counters.update(counter for counter in (row.counter_1, row.counter_2) if counter)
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
