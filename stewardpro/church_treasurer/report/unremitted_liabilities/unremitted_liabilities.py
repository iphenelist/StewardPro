from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("collection_date", "Collection Date", "Date"),
    _column("batch", "Collection Batch", "Link", "Collection Batch"),
    _column("tithe", "Tithe Held", "Currency", width=140),
    _column("conference_offering", "Conference Offering Held", "Currency", width=190),
    _column("age_days", "Age (Days)", "Int", width=110),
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


def _unremitted_batches(context):
    CB = frappe.qb.DocType("Collection Batch")
    return (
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
        .where(CB.collection_date >= context.from_date)
        .where(CB.collection_date <= context.to_date)
        .where((CB.remittance.isnull()) | (CB.remittance == ""))
        .where((CB.total_tithe != 0) | (CB.total_conference_offering != 0))
        .orderby(CB.collection_date)
        .orderby(CB.name)
        .run(as_dict=True)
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
    buckets = {"1-30 Days": 0, "31-60 Days": 0, "61-90 Days": 0, "90+ Days": 0}
    for row in rows:
        bucket = "1-30 Days" if row.age_days <= 30 else "31-60 Days" if row.age_days <= 60 else "61-90 Days" if row.age_days <= 90 else "90+ Days"
        buckets[bucket] += row.tithe + row.conference_offering
    chart = _chart(
        "Unremitted Liability Aging", "bar",
        list(buckets),
        [("Held", list(buckets.values()))],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    return [
        frappe._dict(
            collection_date=row.collection_date,
            batch=row.batch,
            tithe=flt(row.tithe),
            conference_offering=flt(row.conference_offering),
            age_days=(context.to_date - getdate(row.collection_date)).days,
        )
        for row in _unremitted_batches(context)
    ]
