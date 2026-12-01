from calendar import monthrange
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, CustomFunction as _CustomFn, Sum
from frappe.utils import flt, getdate, nowdate

_DateFmt = _CustomFn("DATE_FORMAT", ["date_field", "fmt"])

_ROLES = ["Church Treasurer", "Church Pastor", "Church Board"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("indicator", "Indicator"),
    _column("value", "Value", "Float", width=160),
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
    company = settings.church_name
    if not company:
        frappe.throw(_("Select a Company in Church Settings to run financial reports"))
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=company,
        from_date=start,
        to_date=end,
        department=None,
        departments=None,
    )


def _account_balance(account, company, on_date, root_type=None):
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
    balance = flt(result[0][0] if result else 0)
    if root_type == "Liability":
        return -balance
    return balance


def _is_leap_year(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _department_budget_rows(context):
    departments = frappe.get_all(
        "Church Department",
        filters={"is_active": 1},
        fields=["name", "department_name", "annual_budget", "cost_center"],
        order_by="department_name asc",
    )
    if not departments:
        return []
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    ChurchDept = frappe.qb.DocType("Church Department")
    actuals = (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .inner_join(ChurchDept).on(ChurchDept.cost_center == GLEntry.cost_center)
        .select(ChurchDept.name.as_("department"), Sum(GLEntry.debit - GLEntry.credit).as_("actual"))
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(Account.root_type == "Expense")
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .groupby(ChurchDept.name)
        .run(as_dict=True)
    )
    actual_by_department = {row.department: flt(row.actual) for row in actuals}
    output = []
    for department in departments:
        annual = flt(department.annual_budget)
        prorated = 0.0
        for year in range(context.from_date.year, context.to_date.year + 1):
            overlap_start = max(context.from_date, date(year, 1, 1))
            overlap_end = min(context.to_date, date(year, 12, 31))
            if overlap_start <= overlap_end:
                days_in_year = 366 if _is_leap_year(year) else 365
                prorated += annual * ((overlap_end - overlap_start).days + 1) / days_in_year
        actual = actual_by_department.get(department.name, 0)
        budget = round(prorated, 2)
        output.append(frappe._dict(
            department=department.name,
            department_name=department.department_name,
            budget=budget,
            actual=actual,
            remaining=budget - actual,
            used_percent=(actual / budget * 100) if budget else 0,
        ))
    return output


def _unremitted_batches(context, all_dates=False):
    CB = frappe.qb.DocType("Collection Batch")
    q = (
        frappe.qb.from_(CB)
        .select(
            CB.name.as_("batch"),
            CB.collection_date,
            CB.total_tithe.as_("tithe"),
            CB.total_conference_offering.as_("conference_offering"),
            (CB.total_tithe + CB.total_conference_offering).as_("amount"),
        )
        .where(CB.docstatus == 1)
        .where(CB.company == context.company)
        .where(CB.collection_date <= context.to_date)
        .where((CB.remittance.isnull()) | (CB.remittance == ""))
        .where((CB.total_tithe != 0) | (CB.total_conference_offering != 0))
        .orderby(CB.collection_date)
        .orderby(CB.name)
    )
    if not all_dates:
        q = q.where(CB.collection_date >= context.from_date)
    return q.run(as_dict=True)


def _remittance_due_date(collection_date, remittance_day):
    collection_date = getdate(collection_date)
    day = min(max(int(remittance_day or 10), 1), monthrange(collection_date.year, collection_date.month)[1])
    due_date = date(collection_date.year, collection_date.month, day)
    if due_date < collection_date:
        next_month = date(collection_date.year + (collection_date.month == 12), collection_date.month % 12 + 1, 1)
        day = min(max(int(remittance_day or 10), 1), monthrange(next_month.year, next_month.month)[1])
        due_date = date(next_month.year, next_month.month, day)
    return due_date


def _gl_monthly(context, root_type):
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    date_expr = _DateFmt(GLEntry.posting_date, "%%Y-%%m")
    return (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .select(
            date_expr.as_("key"),
            Sum(GLEntry.credit - GLEntry.debit).as_("income"),
            Sum(GLEntry.debit - GLEntry.credit).as_("expense"),
        )
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .where(Account.root_type == root_type)
        .groupby(date_expr)
        .orderby(date_expr)
        .run(as_dict=True)
    )


def _cash_reserve_trend(context):
    cash_account = context.settings.default_cash_account
    tithe_account = context.settings.tithe_payable_account
    conference_account = context.settings.conference_offering_payable_account
    dates = []
    current = context.from_date.replace(day=1)
    end = context.to_date
    while current <= end:
        month_end = min(date(current.year, current.month, monthrange(current.year, current.month)[1]), end)
        cash = _account_balance(cash_account, context.company, month_end)
        tithe = _account_balance(tithe_account, context.company, month_end, "Liability")
        conference = _account_balance(conference_account, context.company, month_end, "Liability")
        dates.append((current.strftime("%Y-%m"), cash - max(0, tithe) - max(0, conference)))
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    return dates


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
    months = _month_labels(context)
    income = _gl_monthly(context, "Income")
    expense = _gl_monthly(context, "Expense")
    chart = _chart(
        "Income vs Expense", "bar", months,
        [
            _series_for_labels(income, "key", "income", months, "Income"),
            _series_for_labels(expense, "key", "expense", months, "Expense"),
        ],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    income_result = (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .select(Coalesce(Sum(GLEntry.credit - GLEntry.debit), 0).as_("amount"))
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(Account.root_type == "Income")
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .run()
    )
    income = flt(income_result[0][0] if income_result else 0)
    expense_result = (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .select(Coalesce(Sum(GLEntry.debit - GLEntry.credit), 0).as_("amount"))
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(Account.root_type == "Expense")
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .run()
    )
    expense = flt(expense_result[0][0] if expense_result else 0)
    cash_balance = _account_balance(context.settings.default_cash_account, context.company, context.to_date)
    tithe_held = _account_balance(context.settings.tithe_payable_account, context.company, context.to_date, "Liability")
    conference_held = _account_balance(context.settings.conference_offering_payable_account, context.company, context.to_date, "Liability")
    liabilities = max(0, tithe_held) + max(0, conference_held)
    local_balance = cash_balance - liabilities
    days = max(1, (context.to_date - context.from_date).days + 1)
    average_monthly_expense = flt(expense) / max(days / 30.4375, 1)
    months_covered = local_balance / average_monthly_expense if average_monthly_expense else 0
    budgets = _department_budget_rows(context)
    total_budget = sum(row.budget for row in budgets)
    total_expense_dept = sum(row.actual for row in budgets)
    overdue = sum(
        row.amount
        for row in _unremitted_batches(context, all_dates=True)
        if _remittance_due_date(row.collection_date, context.settings.remittance_day) < context.to_date
    )
    return [
        frappe._dict(indicator="Income", value=flt(income), details="Posted Income accounts"),
        frappe._dict(indicator="Expense", value=flt(expense), details="Posted Expense accounts"),
        frappe._dict(indicator="Surplus / (Deficit)", value=flt(income) - flt(expense), details="Income less expense"),
        frappe._dict(indicator="Local Fund Balance", value=local_balance, details="Cash less restricted Tithe and Conference Offering"),
        frappe._dict(indicator="Months of Expenses Covered", value=months_covered, details="Local funds divided by average monthly expense"),
        frappe._dict(indicator="Budget Variance", value=total_budget - total_expense_dept, details="Prorated department budget less actual expenses"),
        frappe._dict(indicator="Tithe Held", value=max(0, tithe_held), details="Current Tithe Payable balance"),
        frappe._dict(indicator="Conference Offering Held", value=max(0, conference_held), details="Current Conference Offering Payable balance"),
        frappe._dict(indicator="Overdue Remittances", value=overdue, details="Unremitted Tithe and Conference Offering past due"),
    ]
