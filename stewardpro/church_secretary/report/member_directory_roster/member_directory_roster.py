from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

_ROLES = ["Church Secretary"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("member", "Member", "Link", "Church Member"),
    _column("full_name", "Name"),
    _column("member_status", "Status"),
    _column("mobile_no", "Mobile"),
    _column("email", "Email"),
    _column("departments", "Departments"),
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


def execute(filters=None):
    context = _get_context(filters)
    rows = _run(context)
    return COLUMNS, rows, None, None, None


def _run(context):
    ChurchMember = frappe.qb.DocType("Church Member")
    ChurchDeptMember = frappe.qb.DocType("Church Department Member")
    ChurchDept = frappe.qb.DocType("Church Department")
    rows = (
        frappe.qb.from_(ChurchMember)
        .left_join(ChurchDeptMember).on(
            (ChurchDeptMember.member == ChurchMember.name)
            & (ChurchDeptMember.parenttype == "Church Department")
        )
        .left_join(ChurchDept).on(ChurchDept.name == ChurchDeptMember.parent)
        .select(
            ChurchMember.name.as_("member"),
            ChurchMember.full_name,
            ChurchMember.member_status,
            ChurchMember.mobile_no,
            ChurchMember.email,
            ChurchDept.department_name,
        )
        .orderby(ChurchMember.full_name)
        .run(as_dict=True)
    )
    seen = {}
    for row in rows:
        key = row.member
        if key not in seen:
            seen[key] = frappe._dict(
                member=row.member, full_name=row.full_name,
                member_status=row.member_status, mobile_no=row.mobile_no,
                email=row.email, _depts=set(),
            )
        if row.department_name:
            seen[key]._depts.add(row.department_name)
    return [
        frappe._dict(
            member=e.member, full_name=e.full_name, member_status=e.member_status,
            mobile_no=e.mobile_no, email=e.email,
            departments=", ".join(sorted(e._depts)),
        )
        for e in seen.values()
    ]
