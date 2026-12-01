from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Max, Sum
from frappe.utils import flt, getdate, nowdate

_ROLES = ["Church Treasurer", "Church Auditor"]


def _column(fieldname, label, fieldtype="Data", options=None, width=140):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width}
    if options:
        col["options"] = options
    return col


COLUMNS = [
    _column("project", "Project", "Link", "Project"),
    _column("item_code", "Item Code", "Link", "Item"),
    _column("item_name", "Item Name"),
    _column("quantity", "Quantity", "Float", width=110),
    _column("material_value", "Material Value", "Currency", width=150),
    _column("posted_expense", "Posted Expense", "Currency", width=150),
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
        project=filters.get("project"),
    )


def _project_cost_rows(context):
    GLEntry = frappe.qb.DocType("GL Entry")
    Account = frappe.qb.DocType("Account")
    amount_expr = Sum(GLEntry.debit - GLEntry.credit)
    q = (
        frappe.qb.from_(GLEntry)
        .inner_join(Account).on(Account.name == GLEntry.account)
        .select(GLEntry.project, amount_expr.as_("amount"))
        .where(GLEntry.company == context.company)
        .where(GLEntry.is_cancelled == 0)
        .where(Account.root_type == "Expense")
        .where(GLEntry.project.isnotnull())
        .where(GLEntry.project != "")
        .where(GLEntry.posting_date >= context.from_date)
        .where(GLEntry.posting_date <= context.to_date)
        .groupby(GLEntry.project)
        .orderby(amount_expr, order=Order.desc)
    )
    if context.project:
        q = q.where(GLEntry.project == context.project)
    return q.run(as_dict=True)


def _project_material_rows(context):
    StockEntryDetail = frappe.qb.DocType("Stock Entry Detail")
    StockEntry = frappe.qb.DocType("Stock Entry")
    material_expr = Sum(StockEntryDetail.basic_amount)
    q = (
        frappe.qb.from_(StockEntryDetail)
        .inner_join(StockEntry).on(StockEntry.name == StockEntryDetail.parent)
        .select(
            StockEntryDetail.project,
            StockEntryDetail.item_code,
            Max(StockEntryDetail.item_name).as_("item_name"),
            Sum(StockEntryDetail.qty).as_("quantity"),
            material_expr.as_("material_value"),
        )
        .where(StockEntry.docstatus == 1)
        .where(StockEntry.company == context.company)
        .where(StockEntry.posting_date >= context.from_date)
        .where(StockEntry.posting_date <= context.to_date)
        .where(StockEntryDetail.project.isnotnull())
        .where(StockEntryDetail.project != "")
        .groupby(StockEntryDetail.project, StockEntryDetail.item_code)
        .orderby(material_expr, order=Order.desc)
    )
    if context.project:
        q = q.where(StockEntryDetail.project == context.project)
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
    costs = _project_cost_rows(context)
    materials = _project_material_rows(context)
    rows = []
    for row in costs:
        rows.append(frappe._dict(
            project=row.project, item_code=None, item_name="Posted expense total",
            quantity=None, material_value=None, posted_expense=flt(row.amount),
        ))
    for row in materials:
        rows.append(frappe._dict(
            project=row.project, item_code=row.item_code, item_name=row.item_name,
            quantity=flt(row.quantity), material_value=flt(row.material_value), posted_expense=None,
        ))
    chart = _chart(
        "Cost by Project", "bar",
        [row.project for row in costs],
        [("Posted Expense", [row.amount for row in costs])],
    )
    return COLUMNS, rows, None, chart, None
