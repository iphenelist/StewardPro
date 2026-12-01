from datetime import date, timedelta

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Department Manager", "Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("department", "Department", "Link", "Church Department"),
    _column("budget", "Budget for Period", "Currency", width=160),
    _column("actual", "Actual Expense", "Currency", width=150),
    _column("remaining", "Remaining", "Currency", width=140),
    _column("used_percent", "Budget Used (%)", "Float", width=140),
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
    roles = set(frappe.get_roles())
    restricted_departments = None
    if (
        "Church Department Manager" in roles
        and not roles.intersection({"Church Treasurer", "Church Auditor", "System Manager"})
    ):
        restricted_departments = frappe.get_all(
            "Church Department",
            filters={"manager_user": frappe.session.user, "is_active": 1},
            pluck="name",
        )
        requested = filters.get("department")
        if requested:
            if requested not in restricted_departments:
                frappe.throw(_("You may only report on your assigned department"), frappe.PermissionError)
            restricted_departments = [requested]
        if not restricted_departments:
            frappe.throw(_("No active department is assigned to your user"), frappe.PermissionError)
    elif filters.get("department"):
        restricted_departments = [filters.department]
    return frappe._dict(
        filters=filters,
        settings=settings,
        company=company,
        from_date=start,
        to_date=end,
        department=filters.get("department"),
        departments=restricted_departments,
    )


def _is_leap_year(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _run(context):
    dept_filters = {"is_active": 1}
    if context.departments is not None:
        dept_filters["name"] = ["in", context.departments]
    elif context.department:
        dept_filters["name"] = context.department
    departments = frappe.get_all(
        "Church Department",
        filters=dept_filters,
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
    labels = [row.department_name for row in rows]
    chart = _chart(
        "Budget Variance by Department", "bar",
        labels,
        [("Budget", [row.budget for row in rows]), ("Actual", [row.actual for row in rows])],
    )
    return COLUMNS, rows, None, chart, None
