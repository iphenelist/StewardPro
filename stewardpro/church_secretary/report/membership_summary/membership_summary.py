from datetime import date, timedelta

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
    _column("dimension", "Breakdown"),
    _column("category", "Category"),
    _column("member_count", "Members", "Int", width=110),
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


def _age_group(birth_date, on_date):
    if not birth_date:
        return "Not Recorded"
    years = (on_date - getdate(birth_date)).days // 365
    if years < 18:
        return "Under 18"
    if years < 30:
        return "18-29"
    if years < 45:
        return "30-44"
    if years < 60:
        return "45-59"
    return "60+"


def _age_pyramid_data(context):
    members = frappe.get_all("Church Member", fields=["gender", "date_of_birth"])
    ages = ["Under 18", "18-29", "30-44", "45-59", "60+", "Not Recorded"]
    counts = {g: {age: 0 for age in ages} for g in ("Male", "Female", "Not Recorded")}
    for member in members:
        gender = member.gender if member.gender in ("Male", "Female") else "Not Recorded"
        age = _age_group(member.date_of_birth, context.to_date)
        counts[gender][age] += 1
    return ages, [
        ("Male", [counts["Male"][age] for age in ages]),
        ("Female", [counts["Female"][age] for age in ages]),
    ]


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
    status = [row for row in rows if row.dimension == "Status"]
    chart = _chart(
        "Membership by Status", "pie",
        [row.category for row in status],
        [("Members", [row.member_count for row in status])],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    members = frappe.get_all(
        "Church Member",
        fields=["member_status", "gender", "date_of_birth"],
        order_by="name",
    )
    counts = {}
    for member in members:
        counts[("Status", member.member_status or "Not Recorded")] = (
            counts.get(("Status", member.member_status or "Not Recorded"), 0) + 1
        )
        counts[("Gender", member.gender or "Not Recorded")] = (
            counts.get(("Gender", member.gender or "Not Recorded"), 0) + 1
        )
        age_group = _age_group(member.date_of_birth, context.to_date)
        counts[("Age Group", age_group)] = counts.get(("Age Group", age_group), 0) + 1
    return [
        frappe._dict(dimension=dimension, category=category, member_count=count)
        for (dimension, category), count in sorted(counts.items())
    ]
