from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Member User"]
_TREASURER = "Church Treasurer"


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("collection_date", "Collection Date", "Date"),
    _column("batch", "Collection Batch"),
    _column("tithe", "Tithe", "Currency", width=130),
    _column("offering", "Offering", "Currency", width=130),
    _column("total", "Total", "Currency", width=130),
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
    if _TREASURER not in role_set and "System Manager" not in role_set:
        member = frappe.db.get_value(
            "Church Member", {"login_user": frappe.session.user}, ["name", "full_name"], as_dict=True
        )
        if not member:
            frappe.throw(
                _("Your user account is not linked to a Church Member record"),
                frappe.PermissionError,
            )
        return member
    return None


def _get_context(filters):
    filters = frappe._dict(filters or {})
    member = _authorize()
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
    selected_member = member.name if member else filters.get("member")
    if not selected_member:
        return frappe._dict(_no_data=True)
    if not frappe.db.exists("Church Member", selected_member):
        frappe.throw(_("Member {0} does not exist").format(selected_member))
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=company,
        from_date=start,
        to_date=end,
        member=selected_member,
    )


def _contribution_rows(context):
    Contribution = frappe.qb.DocType("Collection Contribution")
    Batch = frappe.qb.DocType("Collection Batch")
    ChurchMember = frappe.qb.DocType("Church Member")
    q = (
        frappe.qb.from_(Contribution)
        .inner_join(Batch).on(
            (Batch.name == Contribution.parent) & (Contribution.parenttype == "Collection Batch")
        )
        .left_join(ChurchMember).on(ChurchMember.name == Contribution.member)
        .select(
            Batch.name.as_("batch"),
            Batch.collection_date,
            Contribution.member,
            ChurchMember.full_name.as_("member_name"),
            Sum(Coalesce(Contribution.tithe_amount, 0)).as_("tithe"),
            Sum(Coalesce(Contribution.offering_amount, Contribution.amount, 0)).as_("offering"),
        )
        .where(Batch.docstatus == 1)
        .where(Batch.company == context.company)
        .where(Batch.collection_date >= context.from_date)
        .where(Batch.collection_date <= context.to_date)
        .where(Contribution.member == context.member)
        .groupby(Batch.name, Batch.collection_date, Contribution.member, ChurchMember.full_name)
        .orderby(Batch.collection_date)
        .orderby(Batch.name)
    )
    return q.run(as_dict=True)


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
    if context.get("_no_data"):
        return COLUMNS, [], None, None, None
    rows = [
        frappe._dict(
            collection_date=row.collection_date,
            batch=row.batch,
            tithe=flt(row.tithe),
            offering=flt(row.offering),
            total=flt(row.tithe) + flt(row.offering),
        )
        for row in _contribution_rows(context)
    ]
    months = {}
    for row in rows:
        month = getdate(row.collection_date).strftime("%Y-%m")
        values = months.setdefault(month, [0, 0])
        values[0] += flt(row.tithe)
        values[1] += flt(row.offering)
    labels = sorted(months)
    chart = _chart(
        "Member Giving by Month", "bar", labels,
        [
            ("Tithe", [months[label][0] for label in labels]),
            ("Offering", [months[label][1] for label in labels]),
        ],
    )
    return COLUMNS, rows, None, chart, None
