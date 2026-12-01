from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import CustomFunction as _CustomFn
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Pastor", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("period", "Period"),
    _column("tithe_givers", "Tithe Givers", "Int", width=120),
    _column("active_members", "Active Members", "Int", width=130),
    _column("participation_percent", "Participation (%)", "Float", width=140),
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
        "Tithe Participation Over Time", "line",
        [row.period for row in rows],
        [("Participation (%)", [row.participation_percent for row in rows])],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    Contribution = frappe.qb.DocType("Collection Contribution")
    Batch = frappe.qb.DocType("Collection Batch")
    date_expr = _DateFmt(Batch.collection_date, "%%Y-%%m")
    rows = (
        frappe.qb.from_(Contribution)
        .inner_join(Batch).on(
            (Batch.name == Contribution.parent) & (Contribution.parenttype == "Collection Batch")
        )
        .select(date_expr.as_("period"), Contribution.member)
        .where(Batch.docstatus == 1)
        .where(Batch.company == context.company)
        .where(Batch.collection_date >= context.from_date)
        .where(Batch.collection_date <= context.to_date)
        .where(Contribution.tithe_amount > 0)
        .where(Contribution.member.isnotnull())
        .where(Contribution.member != "")
        .run(as_dict=True)
    )
    period_members = {}
    for row in rows:
        period_members.setdefault(row.period, set()).add(row.member)
    active_members = frappe.db.count("Church Member", {"member_status": "Active"})
    return [
        frappe._dict(
            period=period,
            tithe_givers=len(members),
            active_members=active_members,
            participation_percent=(len(members) / active_members * 100) if active_members else 0,
        )
        for period, members in sorted(period_members.items())
    ]
