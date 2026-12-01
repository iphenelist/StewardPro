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
    _column("department", "Department", "Link", "Church Department"),
    _column("member", "Member", "Link", "Church Member"),
    _column("member_name", "Member Name"),
    _column("role", "Department Role"),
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
    restricted_departments = None
    if filters.get("department"):
        restricted_departments = [filters.department]
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=settings.church_name,
        from_date=start,
        to_date=end,
        department=filters.get("department"),
        departments=restricted_departments,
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
    counts = {}
    for row in rows:
        counts[row.department] = counts.get(row.department, 0) + 1
    chart = _chart(
        "Members per Department", "bar",
        list(counts),
        [("Members", list(counts.values()))],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    ChurchDeptMember = frappe.qb.DocType("Church Department Member")
    ChurchDept = frappe.qb.DocType("Church Department")
    ChurchMember = frappe.qb.DocType("Church Member")
    q = (
        frappe.qb.from_(ChurchDeptMember)
        .inner_join(ChurchDept).on(ChurchDept.name == ChurchDeptMember.parent)
        .inner_join(ChurchMember).on(ChurchMember.name == ChurchDeptMember.member)
        .select(
            ChurchDept.name.as_("department"),
            ChurchMember.name.as_("member"),
            ChurchMember.full_name.as_("member_name"),
            ChurchDeptMember.role,
        )
        .where(ChurchDeptMember.parenttype == "Church Department")
        .orderby(ChurchDept.department_name)
        .orderby(ChurchMember.full_name)
    )
    if context.departments is not None:
        if not context.departments:
            return []
        q = q.where(ChurchDept.name.isin(context.departments))
    elif context.department:
        q = q.where(ChurchDept.name == context.department)
    return q.run(as_dict=True)
