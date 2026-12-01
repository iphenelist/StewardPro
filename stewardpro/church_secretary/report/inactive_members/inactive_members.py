from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Secretary"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("member", "Member", "Link", "Church Member"),
    _column("full_name", "Name"),
    _column("status_changed_on", "Inactive Since", "Date"),
    _column("days_inactive", "Days Inactive", "Int", width=130),
    _column("age_group", "Inactivity Period"),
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
        company=settings.church_name,
        from_date=start,
        to_date=end,
    )


def _inactive_age_group(days):
    if days is None:
        return "Date not recorded"
    if days < 30:
        return "Under 30 days"
    if days < 90:
        return "30-89 days"
    if days < 180:
        return "90-179 days"
    return "180+ days"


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
    buckets = {}
    for row in rows:
        buckets[row.age_group] = buckets.get(row.age_group, 0) + 1
    labels = ["Under 30 days", "30-89 days", "90-179 days", "180+ days", "Date not recorded"]
    chart = _chart(
        "Inactive Members by Duration", "bar",
        labels,
        [("Members", [buckets.get(label, 0) for label in labels])],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    members = frappe.get_all(
        "Church Member",
        filters={"member_status": "Inactive"},
        fields=["name", "full_name", "status_changed_on"],
        order_by="full_name",
    )
    output = []
    for member in members:
        days = (
            (context.to_date - getdate(member.status_changed_on)).days
            if member.status_changed_on
            else None
        )
        output.append(frappe._dict(
            member=member.name,
            full_name=member.full_name,
            status_changed_on=member.status_changed_on,
            days_inactive=days,
            age_group=_inactive_age_group(days),
        ))
    return output
