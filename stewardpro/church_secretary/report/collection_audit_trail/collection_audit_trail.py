from datetime import timedelta
import json

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("batch", "Collection Batch", "Link", "Collection Batch"),
    _column("collection_date", "Collection Date", "Date"),
    _column("counter_1", "Counter 1", "Link", "Church Member"),
    _column("counter_2", "Counter 2", "Link", "Church Member"),
    _column("created_by", "Created By", "Link", "User"),
    _column("submitted_by", "Submitted By", "Link", "User"),
    _column("cancelled_by", "Cancelled By", "Link", "User"),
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


def _submission_users(batch_names):
    if not batch_names:
        return {}, {}
    Version = frappe.qb.DocType("Version")
    rows = (
        frappe.qb.from_(Version)
        .select(Version.docname, Version.creation, Version.data, Version.owner)
        .where(Version.ref_doctype == "Collection Batch")
        .where(Version.docname.isin(batch_names))
        .orderby(Version.creation)
        .run(as_dict=True)
    )
    submitted = {}
    cancelled = {}
    for version in rows:
        try:
            data = json.loads(version.data or "{}")
        except (TypeError, ValueError):
            continue
        for change in data.get("changed") or []:
            if not isinstance(change, (list, tuple)) or len(change) < 3:
                continue
            if change[0] != "docstatus":
                continue
            if change[2] == 1:
                submitted[version.docname] = version.owner
            elif change[2] == 2:
                cancelled[version.docname] = version.owner
    return submitted, cancelled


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
    batches = _collection_rows(context)
    batch_names = [row.batch for row in batches]
    submitted, cancelled = _submission_users(batch_names)
    rows = []
    counters = {}
    cancellations = {}
    for row in batches:
        rows.append(frappe._dict(
            batch=row.batch,
            collection_date=row.collection_date,
            counter_1=row.counter_1,
            counter_2=row.counter_2,
            created_by=row.owner,
            submitted_by=submitted.get(row.batch),
            cancelled_by=cancelled.get(row.batch) or (row.modified_by if row.docstatus == 2 else None),
            status="Cancelled" if row.docstatus == 2 else "Submitted",
        ))
        for counter in (row.counter_1, row.counter_2):
            if counter:
                counters[counter] = counters.get(counter, 0) + 1
        if row.docstatus == 2:
            month = getdate(row.collection_date).strftime("%Y-%m")
            cancellations[month] = cancellations.get(month, 0) + 1
    chart = _chart(
        "Counted Batches by Counter", "bar",
        list(counters),
        [("Counted Batches", list(counters.values()))],
    )
    return COLUMNS, rows, None, chart, None
