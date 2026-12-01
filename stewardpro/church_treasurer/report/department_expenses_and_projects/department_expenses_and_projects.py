from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder import Order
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
    _column("project", "Project", "Link", "Project"),
    _column("account", "Expense Account", "Link", "Account"),
    _column("item_code", "Item Code", "Link", "Item"),
    _column("quantity", "Quantity", "Float", width=110),
    _column("material_value", "Material Value", "Currency", width=150),
    _column("source", "Source"),
    _column("status", "Request Status"),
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
        project=filters.get("project"),
    )


def _expense_report_rows(context):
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
    rows = _run(context)
    accounts = {}
    for row in _expense_report_rows(context):
        label = row.account_name or row.account or "Unassigned"
        accounts[label] = accounts.get(label, 0) + flt(row.amount)
    chart = _chart(
        "Spend by Category", "bar",
        list(accounts),
        [("Expense", list(accounts.values()))],
    )
    return COLUMNS, rows, None, chart, None


def _run(context):
    rows = [
        frappe._dict(
            department=row.department,
            project=row.project,
            account=row.account,
            item_code=None,
            quantity=None,
            material_value=None,
            source="Posted Expense",
            status=None,
            amount=flt(row.amount),
        )
        for row in _expense_report_rows(context)
    ]

    ExpenseRequest = frappe.qb.DocType("Expense Request")
    eq = (
        frappe.qb.from_(ExpenseRequest)
        .select(
            ExpenseRequest.name, ExpenseRequest.department, ExpenseRequest.project,
            ExpenseRequest.total_amount, ExpenseRequest.status,
        )
        .where(ExpenseRequest.company == context.company)
        .where(ExpenseRequest.request_date >= context.from_date)
        .where(ExpenseRequest.request_date <= context.to_date)
        .where(ExpenseRequest.status.isin([
            "Pending Board Approval", "Pending Treasurer Approval", "Approved"
        ]))
        .orderby(ExpenseRequest.request_date)
        .orderby(ExpenseRequest.name)
    )
    if context.departments is not None:
        if not context.departments:
            return rows
        eq = eq.where(ExpenseRequest.department.isin(context.departments))
    elif context.department:
        eq = eq.where(ExpenseRequest.department == context.department)
    requests = eq.run(as_dict=True)
    rows.extend(
        frappe._dict(
            department=row.department, project=row.project, account=None,
            item_code=None, quantity=None, material_value=None,
            source="Open Request", status=row.status, amount=flt(row.total_amount),
        )
        for row in requests
    )

    StockEntryDetail = frappe.qb.DocType("Stock Entry Detail")
    StockEntry = frappe.qb.DocType("Stock Entry")
    ChurchDeptMat = frappe.qb.DocType("Church Department")
    mat_value_expr = Sum(StockEntryDetail.basic_amount)
    mq = (
        frappe.qb.from_(StockEntryDetail)
        .inner_join(StockEntry).on(StockEntry.name == StockEntryDetail.parent)
        .left_join(ChurchDeptMat).on(ChurchDeptMat.cost_center == StockEntryDetail.cost_center)
        .select(
            ChurchDeptMat.name.as_("department"),
            StockEntryDetail.project,
            StockEntryDetail.item_code,
            Sum(StockEntryDetail.qty).as_("quantity"),
            mat_value_expr.as_("material_value"),
        )
        .where(StockEntry.docstatus == 1)
        .where(StockEntry.company == context.company)
        .where(StockEntry.posting_date >= context.from_date)
        .where(StockEntry.posting_date <= context.to_date)
        .where(StockEntryDetail.project.isnotnull())
        .where(StockEntryDetail.project != "")
        .groupby(ChurchDeptMat.name, StockEntryDetail.project, StockEntryDetail.item_code)
        .orderby(mat_value_expr, order=Order.desc)
    )
    if context.departments is not None:
        if not context.departments:
            return rows
        mq = mq.where(ChurchDeptMat.name.isin(context.departments))
    elif context.department:
        mq = mq.where(ChurchDeptMat.name == context.department)
    materials = mq.run(as_dict=True)
    rows.extend(
        frappe._dict(
            department=row.department, project=row.project, account=None,
            item_code=row.item_code, quantity=flt(row.quantity),
            material_value=flt(row.material_value), source="Stock Issued",
            status=None, amount=None,
        )
        for row in materials
    )
    return rows
