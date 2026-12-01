from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import CustomFunction as _CustomFn, Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Pastor", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("type", "Type", width=100),
    _column("account", "Account", "Link", "Account"),
    _column("account_name", "Account Name"),
    _column("department", "Department", "Link", "Church Department"),
    _column("project", "Project", "Link", "Project"),
    _column("amount", "Amount", "Currency", width=150),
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
    restricted_departments = None
    if filters.get("department"):
        restricted_departments = [filters.department]
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=company,
        from_date=start,
        to_date=end,
        department=filters.get("department"),
        departments=restricted_departments,
        project=filters.get("project"),
    )


def _gl_rows(context, root_type, group_by):
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    q = frappe.qb.from_(GLEntry).inner_join(Account).on(Account.name == GLEntry.account)
    if group_by == "account":
        key_expr = Account.name
        label_expr = Account.account_name
        group_fields = [Account.name, Account.account_name]
    elif group_by == "department":
        ChurchDept = frappe.qb.DocType("Church Department")
        q = q.left_join(ChurchDept).on(ChurchDept.cost_center == GLEntry.cost_center)
        key_expr = ChurchDept.name
        label_expr = ChurchDept.department_name
        group_fields = [ChurchDept.name, ChurchDept.department_name]
        if context.departments is not None:
            if not context.departments:
                return []
            q = q.where(ChurchDept.name.isin(context.departments))
    elif group_by == "month":
        date_expr = _DateFmt(GLEntry.posting_date, "%%Y-%%m")
        key_expr = date_expr
        label_expr = date_expr
        group_fields = [date_expr]
    return (
        q.select(
            key_expr.as_("key"),
            label_expr.as_("label"),
            Sum(GLEntry.credit - GLEntry.debit).as_("income"),
            Sum(GLEntry.debit - GLEntry.credit).as_("expense"),
        )
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .where(Account.root_type == root_type)
        .groupby(*group_fields)
        .orderby(key_expr)
        .run(as_dict=True)
    )


def _expense_rows(context):
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    ChurchDept = frappe.qb.DocType("Church Department")
    Project = frappe.qb.DocType("Project")
    amount_expr = Sum(GLEntry.debit - GLEntry.credit)
    q = (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .left_join(ChurchDept).on(ChurchDept.cost_center == GLEntry.cost_center)
        .left_join(Project).on(Project.name == GLEntry.project)
        .select(
            ChurchDept.name.as_("department"),
            ChurchDept.department_name,
            Account.name.as_("account"),
            Account.account_name,
            GLEntry.project,
            Project.project_name,
            amount_expr.as_("amount"),
        )
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(Account.root_type == "Expense")
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .groupby(
            ChurchDept.name, ChurchDept.department_name,
            Account.name, Account.account_name,
            GLEntry.project, Project.project_name,
        )
        .orderby(amount_expr, order=Order.desc)
    )
    if context.departments is not None:
        if not context.departments:
            return []
        q = q.where(ChurchDept.name.isin(context.departments))
    if context.project:
        q = q.where(GLEntry.project == context.project)
    return q.run(as_dict=True)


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


def _rows_by_key(rows, key_field, value_field):
    return {str(row.get(key_field) or "Not Recorded"): flt(row.get(value_field)) for row in rows}


def _series_for_labels(rows, label_field, value_field, labels, series_name):
    values = _rows_by_key(rows, label_field, value_field)
    return series_name, [values.get(str(label), 0) for label in labels]


def execute(filters=None):
    context = _get_context(filters)
    rows = _run(context)
    summary = _summary(rows, context.company)
    by_account = _gl_rows(context, "Income", "account")
    chart = _chart(
        "Income by Account", "pie",
        [row.label for row in by_account],
        [("Income", [flt(row.income) for row in by_account])],
    )
    return COLUMNS, rows, None, chart, summary


def _run(context):
    income_rows = _gl_rows(context, "Income", "account")
    expense_rows = _expense_rows(context)
    rows = []
    for row in income_rows:
        rows.append(frappe._dict(
            type="Income", account=row.key, account_name=row.label,
            department=None, project=None, amount=flt(row.income),
        ))
    for row in expense_rows:
        rows.append(frappe._dict(
            type="Expense", account=row.account, account_name=row.account_name,
            department=row.department, project=row.project, amount=flt(row.amount),
        ))
    return rows


def _summary(rows, company):
    total_income = flt(sum(flt(r.amount) for r in rows if r.get("type") == "Income"))
    total_expense = flt(sum(flt(r.amount) for r in rows if r.get("type") == "Expense"))
    net = flt(total_income - total_expense)
    currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    return [
        {"value": total_income, "label": _("Total Income"), "datatype": "Currency", "currency": currency},
        {"value": total_expense, "label": _("Total Expense"), "datatype": "Currency", "currency": currency},
        {
            "value": net, "label": _("Net (Income − Expense)"),
            "datatype": "Currency", "currency": currency,
            "indicator": "Green" if net >= 0 else "Red",
        },
    ]
