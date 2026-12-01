from datetime import date, timedelta
import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

_ROLES = ["Church Secretary"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("event_date", "Date", "Date"),
    _column("member", "Member", "Link", "Church Member"),
    _column("member_name", "Member Name"),
    _column("event_type", "Event"),
    _column("details", "Details"),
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


def _member_name_map(member_names):
    if not member_names:
        return {}
    rows = frappe.get_all(
        "Church Member",
        filters={"name": ["in", list(member_names)]},
        fields=["name", "full_name"],
    )
    return {row.name: row.full_name for row in rows}


def _member_events(context):
    events = []
    baptisms = frappe.get_all(
        "Church Member",
        filters={"baptism_date": ["between", [context.from_date, context.to_date]]},
        fields=["name", "full_name", "baptism_date"],
        order_by="baptism_date, name",
    )
    for member in baptisms:
        events.append(frappe._dict(
            event_date=member.baptism_date,
            member=member.name,
            member_name=member.full_name,
            event_type="Baptism",
            details="Baptism date recorded",
        ))

    status_changes = frappe.get_all(
        "Church Member",
        filters={
            "member_status": "Transferred Out",
            "status_changed_on": ["between", [context.from_date, context.to_date]],
        },
        fields=["name", "full_name", "status_changed_on"],
        order_by="status_changed_on, name",
    )
    transfer_keys = set()
    for member in status_changes:
        transfer_keys.add((member.name, getdate(member.status_changed_on)))
        events.append(frappe._dict(
            event_date=member.status_changed_on,
            member=member.name,
            member_name=member.full_name,
            event_type="Transfer Out",
            details="Member status changed to Transferred Out",
        ))

    Version = frappe.qb.DocType("Version")
    versions = (
        frappe.qb.from_(Version)
        .select(Version.docname, Version.creation, Version.data)
        .where(Version.ref_doctype == "Church Member")
        .where(Version.creation >= context.from_date)
        .where(Version.creation < add_days(context.to_date, 1))
        .orderby(Version.creation)
        .run(as_dict=True)
    )
    member_names = {version.docname for version in versions}
    names = _member_name_map(member_names)
    for version in versions:
        try:
            changes = json.loads(version.data or "{}")
        except (TypeError, ValueError):
            continue
        changed_fields = changes.get("changed") or []
        fields_changed = [
            change[0] for change in changed_fields
            if isinstance(change, (list, tuple)) and change
        ]
        if not fields_changed:
            continue
        event_date = getdate(version.creation)
        status_change = next(
            (
                change for change in changed_fields
                if isinstance(change, (list, tuple))
                and len(change) >= 3
                and change[0] == "member_status"
                and change[2] == "Transferred Out"
            ),
            None,
        )
        if status_change:
            key = (version.docname, event_date)
            if key not in transfer_keys:
                events.append(frappe._dict(
                    event_date=event_date,
                    member=version.docname,
                    member_name=names.get(version.docname),
                    event_type="Transfer Out",
                    details="Member status changed to Transferred Out",
                ))
                transfer_keys.add(key)
        other_fields = [f for f in fields_changed if not (status_change and f == "member_status")]
        if other_fields:
            events.append(frappe._dict(
                event_date=event_date,
                member=version.docname,
                member_name=names.get(version.docname),
                event_type="Member Change",
                details=", ".join(sorted(set(other_fields))),
            ))

    return sorted(events, key=lambda row: (row.event_date, row.member, row.event_type))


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
    rows = _member_events(context)
    counts = {}
    for event in rows:
        month = getdate(event.event_date).strftime("%Y-%m")
        counts.setdefault(month, {})
        counts[month][event.event_type] = counts[month].get(event.event_type, 0) + 1
    labels = _month_labels(context)
    event_types = sorted({et for month in counts.values() for et in month})
    chart = _chart(
        "Member Events by Month", "bar", labels,
        [(et, [counts.get(label, {}).get(et, 0) for label in labels]) for et in event_types],
    )
    return COLUMNS, rows, None, chart, None
