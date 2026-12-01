from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("account", "Account", "Link", "Account"),
    _column("account_name", "Account Name"),
    _column("account_type", "Type"),
    _column("balance", "Balance", "Currency", width=150),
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


def _account_balance(account, company, on_date):
    if not account:
        return 0
    GLEntry = frappe.qb.DocType("GL Entry")
    result = (
        frappe.qb.from_(GLEntry)
        .select(Coalesce(Sum(GLEntry.debit - GLEntry.credit), 0).as_("balance"))
        .where(GLEntry.account == account)
        .where(GLEntry.company == company)
        .where(GLEntry.is_cancelled == 0)
        .where(GLEntry.posting_date <= on_date)
        .run()
    )
    return flt(result[0][0] if result else 0)


def _cash_accounts(context):
    accounts = frappe.get_all(
        "Account",
        filters={
            "company": context.company,
            "is_group": 0,
            "disabled": 0,
            "account_type": ["in", ["Cash", "Bank"]],
        },
        fields=["name", "account_name", "account_type"],
        order_by="account_type, account_name",
    )
    for account in accounts:
        account.balance = _account_balance(account.name, context.company, context.to_date)
    return accounts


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
    accounts = _cash_accounts(context)
    rows = [
        frappe._dict(
            account=row.name,
            account_name=row.account_name,
            account_type=row.account_type,
            balance=flt(row.balance),
        )
        for row in accounts
    ]
    labels = _month_labels(context)
    trend = []
    for label in labels:
        year, month = (int(p) for p in label.split("-"))
        month_end = min(date(year, month, monthrange(year, month)[1]), context.to_date)
        trend.append(sum(_account_balance(a.name, context.company, month_end) for a in accounts))
    chart = _chart("Cash and Bank Balance Trend", "line", labels, [("Balance", trend)])
    return COLUMNS, rows, None, chart, None
