from pathlib import Path

import frappe
from frappe import _

ROLES = [
    "Church Secretary",
    "Church Treasurer",
    "Church Board",
    "Church Department Manager",
    "Church Pastor",
    "Church Auditor",
    "Church Member User",
]

DEFAULT_DEPARTMENTS = [
    "Adventist Community Services",
    "Children's Ministries",
    "Communication",
    "Education",
    "Family Ministries",
    "Health Ministries",
    "Personal Ministries",
    "Public Affairs and Religious Liberty",
    "Publishing Ministries",
    "Sabbath School",
    "Stewardship Ministries",
    "Women's Ministries",
    "Youth Ministries",
]

DEFAULT_SERVICE_TYPES = [
    "Sabbath Service",
    "Sabbath School",
    "Prayer Meeting",
    "Special Program",
    "Other",
    "Campmeeting",
    "Church Building",
]

LEGACY_GIVING_DOCTYPES = ("Giving Type", "Offering Distribution Rule")


def after_install():
    ensure_setup_data()
    frappe.db.commit()


def after_migrate():
    ensure_setup_data()


def ensure_setup_data():
    ensure_roles()
    ensure_remittance_print_format()
    create_default_departments()
    create_default_service_types()
    sync_service_type_select_options()
    remove_legacy_workspace_shortcuts()
    remove_merged_reports()
    ensure_reports()
    ensure_workspaces()
    migrate_legacy_contributions()
    remove_legacy_giving_doctypes()


def remove_merged_reports():
    for old_name in ("Income Report", "Expense Report"):
        if frappe.db.exists("Report", old_name):
            frappe.db.delete("Has Role", {"parent": old_name, "parenttype": "Report"})
            frappe.db.delete("Report", old_name)


_REPORTS = {
    "Income and Expense Report": {"ref_doctype": "Collection Batch", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Pastor", "Church Auditor"]},
    "Member Contribution Report": {"ref_doctype": "Collection Batch", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Auditor"]},
    "Remittance Report": {"ref_doctype": "Remittance", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Pastor", "Church Auditor"]},
    "Financial Health Summary": {"ref_doctype": "Church Department", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Pastor", "Church Board"]},
    "Collection Batch Summary": {"ref_doctype": "Collection Batch", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Auditor"]},
    "Unremitted Liabilities": {"ref_doctype": "Collection Batch", "module": "Church Treasurer", "roles": ["Church Treasurer"]},
    "Budget vs Actual": {"ref_doctype": "Church Department", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Auditor"]},
    "Cash and Bank Position": {"ref_doctype": "Remittance", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Auditor"]},
    "Project Cost and Materials Usage": {"ref_doctype": "Expense Request", "module": "Church Treasurer", "roles": ["Church Treasurer", "Church Auditor"]},
    "Membership Summary": {"ref_doctype": "Church Member", "module": "Church Secretary", "roles": ["Church Secretary"]},
    "Member Directory Roster": {"ref_doctype": "Church Member", "module": "Church Secretary", "roles": ["Church Secretary"]},
    "Department Roster": {"ref_doctype": "Church Department", "module": "Church Secretary", "roles": ["Church Secretary"]},
    "Baptisms Transfers and Changes": {"ref_doctype": "Church Member", "module": "Church Secretary", "roles": ["Church Secretary"]},
    "Inactive Members": {"ref_doctype": "Church Member", "module": "Church Secretary", "roles": ["Church Secretary"]},
    "Department Budget vs Actual": {"ref_doctype": "Church Department", "module": "Church Treasurer", "roles": ["Church Department Manager", "Church Treasurer", "Church Auditor"]},
    "Department Expenses and Projects": {"ref_doctype": "Expense Request", "module": "Church Treasurer", "roles": ["Church Department Manager", "Church Treasurer", "Church Auditor"]},
    "Member Giving Statement": {"ref_doctype": "Church Member", "module": "Church Secretary", "roles": ["Church Treasurer", "Church Member User"]},
    "Giving Participation": {"ref_doctype": "Remittance", "module": "Church Secretary", "roles": ["Church Treasurer", "Church Pastor", "Church Auditor"]},
    "Collection Audit Trail": {"ref_doctype": "Collection Batch", "module": "Church Secretary", "roles": ["Church Treasurer", "Church Auditor"]},
}


def ensure_reports():
    for report_name, definition in _REPORTS.items():
        meta = {
            "ref_doctype": definition["ref_doctype"],
            "report_type": "Script Report",
            "is_standard": "Yes",
            "module": definition.get("module", "StewardPro"),
            "disabled": 0,
            "prepared_report": 0,
            "disable_prepared_report_automation": 1,
        }

        if frappe.db.exists("Report", report_name):
            frappe.db.set_value("Report", report_name, meta, update_modified=False)
        else:
            doc = frappe.new_doc("Report")
            doc.report_name = report_name
            doc.update(meta)
            doc.db_insert()

        # Sync allowed roles via direct DB operations for the same reason.
        frappe.db.delete("Has Role", {"parent": report_name, "parenttype": "Report"})
        for idx, role_name in enumerate(definition["roles"], start=1):
            role_doc = frappe.new_doc("Has Role")
            role_doc.update(
                {
                    "parent": report_name,
                    "parenttype": "Report",
                    "parentfield": "roles",
                    "role": role_name,
                    "idx": idx,
                }
            )
            role_doc.db_insert()


def ensure_remittance_print_format():
    if not frappe.db.exists("DocType", "Print Format"):
        return

    html_path = Path(__file__).parent / "church_treasurer" / "print_formats" / "conference_remittance.html"
    if not html_path.exists():
        html_path = Path(__file__).parent / "stewardpro" / "print_formats" / "conference_remittance.html"
    print_html = html_path.read_text(encoding="utf-8")
    values = {
        "doctype": "Print Format",
        "name": "Conference Remittance",
        "print_format_for": "DocType",
        "doc_type": "Remittance",
        "module": "Church Treasurer",
        "standard": "No",
        "custom_format": 1,
        "print_format_type": "Jinja",
        "paper_size": "A4",
        "html": print_html,
        "disabled": 0,
    }

    if frappe.db.exists("Print Format", "Conference Remittance"):
        print_format = frappe.get_doc("Print Format", "Conference Remittance")
        changed = any(print_format.get(field) != value for field, value in values.items() if field != "doctype")
        if changed:
            print_format.update(values)
            print_format.save(ignore_permissions=True)
    else:
        frappe.get_doc(values).insert(ignore_permissions=True)


def ensure_roles():
    for role in ROLES:
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
                ignore_permissions=True
            )


def create_default_departments():
    for name in DEFAULT_DEPARTMENTS:
        if frappe.db.exists("Church Department", name):
            continue
        frappe.get_doc(
            {
                "doctype": "Church Department",
                "department_name": name,
                "is_active": 1,
            }
        ).insert(ignore_permissions=True)


def create_default_service_types():
    for name in DEFAULT_SERVICE_TYPES:
        if frappe.db.exists("Service Type", name):
            continue
        frappe.get_doc(
            {
                "doctype": "Service Type",
                "service_type_name": name,
                "is_active": 1,
            }
        ).insert(ignore_permissions=True)


def sync_service_type_select_options():
    """Sync the service_type Select options in Collection Batch with active Service Type records."""
    from stewardpro.church_secretary.doctype.service_type.service_type import (
        sync_collection_batch_service_type_options,
    )
    if frappe.db.table_exists("Service Type") and frappe.db.table_exists("DocField"):
        sync_collection_batch_service_type_options()


def remove_legacy_workspace_shortcuts():
    if not frappe.db.table_exists("Workspace"):
        return

    # Remove the old monolithic StewardPro workspace if it still exists
    if frappe.db.exists("Workspace", "StewardPro"):
        frappe.db.delete("Workspace Shortcut", {"parent": "StewardPro", "parenttype": "Workspace"})
        if frappe.db.table_exists("Workspace Role"):
            frappe.db.delete("Workspace Role", {"parent": "StewardPro", "parenttype": "Workspace"})
        frappe.db.delete("Workspace", "StewardPro")
        frappe.clear_cache(doctype="Workspace")


def migrate_legacy_contributions():
    if not frappe.db.table_exists("Collection Contribution") or not frappe.db.has_column(
        "Collection Contribution", "giving_type"
    ):
        return
    if not frappe.db.table_exists("Giving Type"):
        return

    required_columns = ("tithe_amount", "offering_amount")
    if any(not frappe.db.has_column("Collection Contribution", column) for column in required_columns):
        frappe.throw(_("Cannot migrate old contributions: the new Tithe and Offering fields are missing"))

    Contribution = frappe.qb.DocType("Collection Contribution")
    GivingType = frappe.qb.DocType("Giving Type")
    Batch = frappe.qb.DocType("Collection Batch")
    rows = (
        frappe.qb.from_(Contribution)
        .left_join(GivingType).on(GivingType.name == Contribution.giving_type)
        .left_join(Batch).on(Batch.name == Contribution.parent)
        .select(
            Contribution.name,
            Contribution.parent,
            Contribution.amount,
            GivingType.category,
            Batch.service_type,
        )
        .where(Contribution.giving_type.isnotnull())
        .where(Contribution.giving_type != "")
        .run(as_dict=True)
    )
    for row in rows:
        if row.service_type != "Sabbath Service":
            continue
        fieldname = "tithe_amount" if row.category == "Tithe" else "offering_amount"
        frappe.db.set_value(
            "Collection Contribution", row.name, fieldname, row.amount, update_modified=False
        )


def remove_legacy_giving_doctypes():
    for doctype in LEGACY_GIVING_DOCTYPES:
        frappe.delete_doc(
            "DocType",
            doctype,
            ignore_missing=True,
            ignore_permissions=True,
            force=True,
            delete_permanently=True,
        )
        table_name = f"tab{doctype}"
        if frappe.db.table_exists(doctype):
            frappe.db.sql_ddl(f"DROP TABLE `{table_name}`")


_SECRETARY_LINKS = [
    {"type": "Link", "label": "Church Member", "link_type": "DocType", "link_to": "Church Member"},
    {"type": "Link", "label": "Church Department", "link_type": "DocType", "link_to": "Church Department"},
    {"type": "Link", "label": "Service Type", "link_type": "DocType", "link_to": "Service Type"},
    {"type": "Link", "label": "Church Settings", "link_type": "DocType", "link_to": "Church Settings"},
    {"type": "Link", "label": "Membership Summary", "link_type": "Report", "link_to": "Membership Summary", "is_query_report": 0},
    {"type": "Link", "label": "Member Directory Roster", "link_type": "Report", "link_to": "Member Directory Roster", "is_query_report": 0},
    {"type": "Link", "label": "Department Roster", "link_type": "Report", "link_to": "Department Roster", "is_query_report": 0},
    {"type": "Link", "label": "Baptisms, Transfers and Changes", "link_type": "Report", "link_to": "Baptisms Transfers and Changes", "is_query_report": 0},
    {"type": "Link", "label": "Inactive Members", "link_type": "Report", "link_to": "Inactive Members", "is_query_report": 0},
    {"type": "Link", "label": "Member Giving Statement", "link_type": "Report", "link_to": "Member Giving Statement", "is_query_report": 0},
    {"type": "Link", "label": "Giving Participation", "link_type": "Report", "link_to": "Giving Participation", "is_query_report": 0},
    {"type": "Link", "label": "Collection Audit Trail", "link_type": "Report", "link_to": "Collection Audit Trail", "is_query_report": 0},
]

_TREASURER_LINKS = [
    {"type": "Link", "label": "Collection Batch", "link_type": "DocType", "link_to": "Collection Batch"},
    {"type": "Link", "label": "Remittance", "link_type": "DocType", "link_to": "Remittance"},
    {"type": "Link", "label": "Expense Request", "link_type": "DocType", "link_to": "Expense Request"},
    {"type": "Link", "label": "Church Settings", "link_type": "DocType", "link_to": "Church Settings"},
    {"type": "Link", "label": "Income and Expense Report", "link_type": "Report", "link_to": "Income and Expense Report", "is_query_report": 0},
    {"type": "Link", "label": "Financial Health Summary", "link_type": "Report", "link_to": "Financial Health Summary", "is_query_report": 0},
    {"type": "Link", "label": "Member Contribution Report", "link_type": "Report", "link_to": "Member Contribution Report", "is_query_report": 0},
    {"type": "Link", "label": "Remittance Report", "link_type": "Report", "link_to": "Remittance Report", "is_query_report": 0},
    {"type": "Link", "label": "Cash and Bank Position", "link_type": "Report", "link_to": "Cash and Bank Position", "is_query_report": 0},
    {"type": "Link", "label": "Collection Batch Summary", "link_type": "Report", "link_to": "Collection Batch Summary", "is_query_report": 0},
    {"type": "Link", "label": "Unremitted Liabilities", "link_type": "Report", "link_to": "Unremitted Liabilities", "is_query_report": 0},
    {"type": "Link", "label": "Budget vs Actual", "link_type": "Report", "link_to": "Budget vs Actual", "is_query_report": 0},
    {"type": "Link", "label": "Department Budget vs Actual", "link_type": "Report", "link_to": "Department Budget vs Actual", "is_query_report": 0},
    {"type": "Link", "label": "Department Expenses and Projects", "link_type": "Report", "link_to": "Department Expenses and Projects", "is_query_report": 0},
    {"type": "Link", "label": "Project Cost and Materials Usage", "link_type": "Report", "link_to": "Project Cost and Materials Usage", "is_query_report": 0},
]

_SECRETARY_SHORTCUTS = [
    {"type": "DocType", "link_to": "Church Member", "label": "Church Member"},
    {"type": "DocType", "link_to": "Church Department", "label": "Church Department"},
    {"type": "DocType", "link_to": "Service Type", "label": "Service Type"},
    {"type": "DocType", "link_to": "Church Settings", "label": "Church Settings"},
    {"type": "Report", "link_to": "Membership Summary", "label": "Membership Summary"},
    {"type": "Report", "link_to": "Member Directory Roster", "label": "Member Directory Roster"},
    {"type": "Report", "link_to": "Department Roster", "label": "Department Roster"},
    {"type": "Report", "link_to": "Baptisms Transfers and Changes", "label": "Baptisms, Transfers and Changes"},
    {"type": "Report", "link_to": "Inactive Members", "label": "Inactive Members"},
    {"type": "Report", "link_to": "Member Giving Statement", "label": "Member Giving Statement"},
    {"type": "Report", "link_to": "Giving Participation", "label": "Giving Participation"},
    {"type": "Report", "link_to": "Collection Audit Trail", "label": "Collection Audit Trail"},
]

_TREASURER_SHORTCUTS = [
    {"type": "DocType", "link_to": "Collection Batch", "label": "Collection Batch"},
    {"type": "DocType", "link_to": "Remittance", "label": "Remittance"},
    {"type": "DocType", "link_to": "Expense Request", "label": "Expense Request"},
    {"type": "DocType", "link_to": "Church Settings", "label": "Church Settings"},
    {"type": "Report", "link_to": "Income and Expense Report", "label": "Income and Expense Report"},
    {"type": "Report", "link_to": "Financial Health Summary", "label": "Financial Health Summary"},
    {"type": "Report", "link_to": "Member Contribution Report", "label": "Member Contribution Report"},
    {"type": "Report", "link_to": "Remittance Report", "label": "Remittance Report"},
    {"type": "Report", "link_to": "Cash and Bank Position", "label": "Cash and Bank Position"},
    {"type": "Report", "link_to": "Collection Batch Summary", "label": "Collection Batch Summary"},
    {"type": "Report", "link_to": "Unremitted Liabilities", "label": "Unremitted Liabilities"},
    {"type": "Report", "link_to": "Budget vs Actual", "label": "Budget vs Actual"},
    {"type": "Report", "link_to": "Department Budget vs Actual", "label": "Department Budget vs Actual"},
    {"type": "Report", "link_to": "Department Expenses and Projects", "label": "Department Expenses and Projects"},
    {"type": "Report", "link_to": "Project Cost and Materials Usage", "label": "Project Cost and Materials Usage"},
]


def ensure_workspaces():
    if not frappe.db.table_exists("Workspace"):
        return

    _upsert_workspace(
        name="Church Secretary",
        label="Church Secretary",
        module="Church Secretary",
        icon="users",
        shortcuts=_SECRETARY_SHORTCUTS,
        links=_SECRETARY_LINKS,
    )
    _upsert_workspace(
        name="Church Treasurer",
        label="Church Treasurer",
        module="Church Treasurer",
        icon="accounting",
        shortcuts=_TREASURER_SHORTCUTS,
        links=_TREASURER_LINKS,
    )
    frappe.clear_cache(doctype="Workspace")


def _upsert_workspace(name, label, module, icon, shortcuts, links=None):
    ws_fields = {
        "label": label,
        "module": module,
        "icon": icon,
        "public": 1,
        "standard": 1,
    }
    if not frappe.db.exists("Workspace", name):
        doc = frappe.new_doc("Workspace")
        doc.name = name
        doc.update(ws_fields)
        doc.db_insert()
    else:
        frappe.db.set_value("Workspace", name, ws_fields, update_modified=False)

    # Sync shortcuts (homepage quick-access cards)
    if frappe.db.table_exists("Workspace Shortcut"):
        frappe.db.delete("Workspace Shortcut", {"parent": name, "parenttype": "Workspace"})
        for idx, sc in enumerate(shortcuts, start=1):
            row = frappe.new_doc("Workspace Shortcut")
            row.update({
                "parent": name,
                "parenttype": "Workspace",
                "parentfield": "shortcuts",
                "idx": idx,
                "type": sc["type"],
                "link_to": sc["link_to"],
                "label": sc.get("label", sc["link_to"]),
            })
            row.db_insert()

    # Sync links (sidebar items)
    if links and frappe.db.table_exists("Workspace Link"):
        frappe.db.delete("Workspace Link", {"parent": name, "parenttype": "Workspace"})
        for idx, lk in enumerate(links, start=1):
            row = frappe.new_doc("Workspace Link")
            row.update({
                "parent": name,
                "parenttype": "Workspace",
                "parentfield": "links",
                "idx": idx,
                "type": lk.get("type", "Link"),
                "label": lk.get("label", ""),
                "link_type": lk.get("link_type", "DocType"),
                "link_to": lk.get("link_to", ""),
                "is_query_report": lk.get("is_query_report", 0),
                "hidden": 0,
            })
            row.db_insert()




