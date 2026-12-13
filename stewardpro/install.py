from pathlib import Path

import frappe
from frappe import _

ROLES = [
	"Church Secretary",
	"Church Treasurer",
	"Church Board",
	"Church Elder",
	"Church Auditor",
]

DEFAULT_DEPARTMENTS = [
	"Shule ya Sabato",
	"Huduma za Kibinafsi",
	"Injili na Umisionari",
	"Huduma za Vijana",
	"Vijana Wazima na Huduma za Chuo",
	"Klabu ya Waongozaji",
	"Klabu ya Watafutaji",
	"Huduma za Watoto",
	"Huduma za Wanawake",
	"Huduma za Wanaume",
	"Huduma za Familia",
	"Huduma za Afya",
	"Huduma za Uwakili",
	"Mawasiliano",
	"Uchapishaji",
	"Elimu",
	"Uhuru wa Dini na Mambo ya Umma",
	"Huduma za Jamii (Dorcas)",
	"Chama cha Wahudumu",
	"Mirathi na Amana",
	"Huduma za Muziki",
	"Huduma za Maombi",
	"Maendeleo ya Kanisa na Majengo",
	"Mashemasi",
	"Mashemasikke",
]

LEGACY_GIVING_DOCTYPES = ("Giving Type", "Offering Distribution Rule")


def after_install():
	ensure_setup_data()
	frappe.db.commit()


def after_migrate():
	ensure_setup_data()


def ensure_setup_data():
	ensure_roles()
	ensure_branding()
	ensure_remittance_print_format()
	ensure_expense_request_print_format()
	ensure_collection_batch_print_format()
	create_default_departments()
	remove_legacy_workspace_shortcuts()
	remove_merged_reports()
	ensure_reports()
	ensure_workspaces()
	ensure_expense_request_workflow()
	ensure_church_budget_workflow()
	migrate_legacy_contributions()
	remove_legacy_giving_doctypes()


def remove_merged_reports():
	for old_name in (
		"Income Report",
		"Expense Report",
		"Unremitted Liabilities",
		"Project Cost and Materials Usage",
		"Department Budget vs Actual",
		"Department Roster",
		"Member Giving Statement",
	):
		if frappe.db.exists("Report", old_name):
			frappe.db.delete("Has Role", {"parent": old_name, "parenttype": "Report"})
			frappe.db.delete("Report", old_name)


_REPORTS = {
	"Income and Expense Report": {
		"ref_doctype": "Collection Batch",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Elder", "Church Auditor"],
	},
	"Member Contribution Report": {
		"ref_doctype": "Collection Batch",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Auditor"],
	},
	"Remittance Report": {
		"ref_doctype": "Remittance",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Elder", "Church Auditor"],
	},
	"Financial Health Summary": {
		"ref_doctype": "Church Department",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Elder", "Church Board"],
	},
	"Collection Batch Summary": {
		"ref_doctype": "Collection Batch",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Auditor"],
	},
	"Budget vs Actual": {
		"ref_doctype": "Church Budget",
		"module": "Church Treasurer",
		"roles": ["System Manager", "Church Board", "Church Treasurer", "Church Auditor", "Church Elder"],
	},
	"Cash and Bank Position": {
		"ref_doctype": "Remittance",
		"module": "Church Treasurer",
		"roles": ["Church Treasurer", "Church Auditor"],
	},
	"Membership Summary": {
		"ref_doctype": "Church Member",
		"module": "Church Secretary",
		"roles": ["Church Secretary", "Church Elder", "Church Auditor"],
	},
	"Member Directory Roster": {
		"ref_doctype": "Church Member",
		"module": "Church Secretary",
		"roles": ["Church Secretary", "Church Elder", "Church Auditor"],
	},
	"Baptisms Transfers and Changes": {
		"ref_doctype": "Church Member",
		"module": "Church Secretary",
		"roles": ["Church Secretary", "Church Auditor"],
	},
	"Inactive Members": {
		"ref_doctype": "Church Member",
		"module": "Church Secretary",
		"roles": ["Church Secretary", "Church Auditor"],
	},
	"Department Expenses and Projects": {
		"ref_doctype": "Expense Request",
		"module": "Church Treasurer",
		"roles": ["Church Board", "Church Treasurer", "Church Auditor"],
	},
	"Giving Participation": {
		"ref_doctype": "Remittance",
		"module": "Church Secretary",
		"roles": ["Church Treasurer", "Church Elder", "Church Auditor"],
	},
	"Collection Audit Trail": {
		"ref_doctype": "Collection Batch",
		"module": "Church Secretary",
		"roles": ["Church Treasurer", "Church Auditor"],
	},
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
	html_path = Path(__file__).parent / "church_treasurer" / "print_formats" / "conference_remittance.html"
	if not html_path.exists():
		html_path = Path(__file__).parent / "stewardpro" / "print_formats" / "conference_remittance.html"
	_upsert_print_format("Conference Remittance", "Remittance", "Church Treasurer", html_path)


def _upsert_print_format(name, doc_type, module, html_path):
	if not frappe.db.exists("DocType", "Print Format"):
		return
	print_html = html_path.read_text(encoding="utf-8")
	values = {
		"doctype": "Print Format",
		"name": name,
		"print_format_for": "DocType",
		"doc_type": doc_type,
		"module": module,
		"standard": "No",
		"custom_format": 1,
		"print_format_type": "Jinja",
		"paper_size": "A4",
		"html": print_html,
		"disabled": 0,
	}
	if frappe.db.exists("Print Format", name):
		pf = frappe.get_doc("Print Format", name)
		if any(pf.get(f) != v for f, v in values.items() if f != "doctype"):
			pf.update(values)
			pf.save(ignore_permissions=True)
	else:
		frappe.get_doc(values).insert(ignore_permissions=True)


def ensure_expense_request_print_format():
	_upsert_print_format(
		"Expense Request",
		"Expense Request",
		"Church Treasurer",
		Path(__file__).parent / "stewardpro" / "print_formats" / "expense_request.html",
	)


def ensure_collection_batch_print_format():
	_upsert_print_format(
		"Collection Batch Receipt",
		"Collection Batch",
		"Church Treasurer",
		Path(__file__).parent / "stewardpro" / "print_formats" / "collection_batch_receipt.html",
	)



_REMOVED_ROLES = [
	"Church Department Manager",
	"Church Pastor",
	"Church Member User",
]


def ensure_branding():
	if not frappe.db.table_exists("Website Settings"):
		return

	frappe.db.set_value(
		"Website Settings",
		"Website Settings",
		{
			"favicon": "/assets/stewardpro/images/favicon.svg",
			"brand_html": '<img src="/assets/stewardpro/images/logo_lockup.svg" height="36" alt="StewardPro" style="max-width:220px">',
		},
		update_modified=False,
	)
	frappe.clear_cache(doctype="Website Settings")


def ensure_roles():
	# Remove roles that no longer belong to this app
	for role in _REMOVED_ROLES:
		if frappe.db.exists("Role", role):
			frappe.db.delete("Has Role", {"role": role})
			frappe.db.delete("Role", role)

	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)


# Maps old English names → current Swahili names so migrate renames them
_RENAMED_DEPARTMENTS = {
	"Adventist Community Services": "Huduma za Jamii (Dorcas)",
	"Children's Ministries": "Huduma za Watoto",
	"Communication": "Mawasiliano",
	"Education": "Elimu",
	"Family Ministries": "Huduma za Familia",
	"Health Ministries": "Huduma za Afya",
	"Personal Ministries": "Huduma za Kibinafsi",
	"Public Affairs and Religious Liberty": "Uhuru wa Dini na Mambo ya Umma",
	"Publishing Ministries": "Uchapishaji",
	"Sabbath School": "Shule ya Sabato",
	"Stewardship Ministries": "Huduma za Uwakili",
	"Women's Ministries": "Huduma za Wanawake",
	"Youth Ministries": "Huduma za Vijana",
}


def create_default_departments():
	# Rename existing English-named departments to Swahili
	for old_name, new_name in _RENAMED_DEPARTMENTS.items():
		if frappe.db.exists("Church Department", old_name) and not frappe.db.exists(
			"Church Department", new_name
		):
			frappe.db.set_value(
				"Church Department", old_name, "department_name", new_name, update_modified=False
			)
			frappe.rename_doc("Church Department", old_name, new_name, force=True)

	# Create any missing departments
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
		.left_join(GivingType)
		.on(GivingType.name == Contribution.giving_type)
		.left_join(Batch)
		.on(Batch.name == Contribution.parent)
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
		frappe.db.set_value("Collection Contribution", row.name, fieldname, row.amount, update_modified=False)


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
	{"type": "Link", "label": "Church Settings", "link_type": "DocType", "link_to": "Church Settings"},
	{
		"type": "Link",
		"label": "Membership Summary",
		"link_type": "Report",
		"link_to": "Membership Summary",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Member Directory Roster",
		"link_type": "Report",
		"link_to": "Member Directory Roster",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Baptisms, Transfers and Changes",
		"link_type": "Report",
		"link_to": "Baptisms Transfers and Changes",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Inactive Members",
		"link_type": "Report",
		"link_to": "Inactive Members",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Giving Participation",
		"link_type": "Report",
		"link_to": "Giving Participation",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Collection Audit Trail",
		"link_type": "Report",
		"link_to": "Collection Audit Trail",
		"is_query_report": 0,
	},
]

_TREASURER_LINKS = [
	{"type": "Link", "label": "Collection Batch", "link_type": "DocType", "link_to": "Collection Batch"},
	{"type": "Link", "label": "Remittance", "link_type": "DocType", "link_to": "Remittance"},
	{"type": "Link", "label": "Church Budget", "link_type": "DocType", "link_to": "Church Budget"},
	{"type": "Link", "label": "Expense Request", "link_type": "DocType", "link_to": "Expense Request"},
	{"type": "Link", "label": "Church Settings", "link_type": "DocType", "link_to": "Church Settings"},
	{
		"type": "Link",
		"label": "Income and Expense Report",
		"link_type": "Report",
		"link_to": "Income and Expense Report",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Financial Health Summary",
		"link_type": "Report",
		"link_to": "Financial Health Summary",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Member Contribution Report",
		"link_type": "Report",
		"link_to": "Member Contribution Report",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Remittance Report",
		"link_type": "Report",
		"link_to": "Remittance Report",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Cash and Bank Position",
		"link_type": "Report",
		"link_to": "Cash and Bank Position",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Collection Batch Summary",
		"link_type": "Report",
		"link_to": "Collection Batch Summary",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Budget vs Actual",
		"link_type": "Report",
		"link_to": "Budget vs Actual",
		"is_query_report": 0,
	},
	{
		"type": "Link",
		"label": "Department Expenses and Projects",
		"link_type": "Report",
		"link_to": "Department Expenses and Projects",
		"is_query_report": 0,
	},
]

_SECRETARY_SHORTCUTS = [
	{"type": "DocType", "link_to": "Church Member", "label": "Church Member", "color": "Blue"},
	{"type": "DocType", "link_to": "Church Department", "label": "Church Department", "color": "Green"},
	{"type": "DocType", "link_to": "Church Settings", "label": "Church Settings", "color": "Grey"},
	{"type": "Report", "link_to": "Membership Summary", "label": "Membership Summary"},
	{"type": "Report", "link_to": "Member Directory Roster", "label": "Member Directory Roster"},
	{
		"type": "Report",
		"link_to": "Baptisms Transfers and Changes",
		"label": "Baptisms, Transfers and Changes",
	},
	{"type": "Report", "link_to": "Inactive Members", "label": "Inactive Members"},
	{"type": "Report", "link_to": "Giving Participation", "label": "Giving Participation"},
	{"type": "Report", "link_to": "Collection Audit Trail", "label": "Collection Audit Trail"},
]

_TREASURER_SHORTCUTS = [
	{"type": "DocType", "link_to": "Collection Batch", "label": "Collection Batch", "color": "Blue"},
	{"type": "DocType", "link_to": "Remittance", "label": "Remittance", "color": "Green"},
	{"type": "DocType", "link_to": "Church Budget", "label": "Church Budget", "color": "Purple"},
	{"type": "DocType", "link_to": "Expense Request", "label": "Expense Request", "color": "Orange"},
	{"type": "DocType", "link_to": "Church Settings", "label": "Church Settings", "color": "Grey"},
	{"type": "Report", "link_to": "Income and Expense Report", "label": "Income and Expense Report"},
	{"type": "Report", "link_to": "Financial Health Summary", "label": "Financial Health Summary"},
	{"type": "Report", "link_to": "Member Contribution Report", "label": "Member Contribution Report"},
	{"type": "Report", "link_to": "Remittance Report", "label": "Remittance Report"},
	{"type": "Report", "link_to": "Cash and Bank Position", "label": "Cash and Bank Position"},
	{"type": "Report", "link_to": "Collection Batch Summary", "label": "Collection Batch Summary"},
	{"type": "Report", "link_to": "Budget vs Actual", "label": "Budget vs Actual"},
	{
		"type": "Report",
		"link_to": "Department Expenses and Projects",
		"label": "Department Expenses and Projects",
	},
]

# ── Secretary workspace dashboard content ────────────────────────────────────

_SECRETARY_CONTENT = [
	{"id": "sp-sec-n01", "type": "number_card", "data": {"number_card_name": "Total Members", "col": 3}},
	{"id": "sp-sec-n02", "type": "number_card", "data": {"number_card_name": "Active Members", "col": 3}},
	{"id": "sp-sec-n03", "type": "number_card", "data": {"number_card_name": "Non-Active Members", "col": 3}},
	{"id": "sp-sec-n04", "type": "number_card", "data": {"number_card_name": "Active Departments", "col": 3}},
	{"id": "sp-sec-c01", "type": "chart", "data": {"chart_name": "Member Status Distribution", "col": 6}},
	{"id": "sp-sec-c02", "type": "chart", "data": {"chart_name": "Members by Gender", "col": 6}},
	{"id": "sp-sec-c03", "type": "chart", "data": {"chart_name": "New Members Trend", "col": 6}},
	{"id": "sp-sec-c04", "type": "chart", "data": {"chart_name": "Members by Occupation", "col": 6}},
	{"id": "sp-sec-s01", "type": "shortcut", "data": {"shortcut_name": "Church Member", "col": 3}},
	{"id": "sp-sec-s02", "type": "shortcut", "data": {"shortcut_name": "Church Department", "col": 3}},
	{"id": "sp-sec-s04", "type": "shortcut", "data": {"shortcut_name": "Church Settings", "col": 3}},
	{"id": "sp-sec-s05", "type": "shortcut", "data": {"shortcut_name": "Membership Summary", "col": 3}},
	{"id": "sp-sec-s06", "type": "shortcut", "data": {"shortcut_name": "Member Directory Roster", "col": 3}},
	{"id": "sp-sec-s07", "type": "shortcut", "data": {"shortcut_name": "Giving Participation", "col": 3}},
	{"id": "sp-sec-s08", "type": "shortcut", "data": {"shortcut_name": "Collection Audit Trail", "col": 3}},
]

# ── Treasurer workspace dashboard content ────────────────────────────────────

_TREASURER_CONTENT = [
	{"id": "sp-tre-n01", "type": "number_card", "data": {"number_card_name": "Submitted Batches", "col": 3}},
	{"id": "sp-tre-n02", "type": "number_card", "data": {"number_card_name": "Unremitted Batches", "col": 3}},
	{
		"id": "sp-tre-n03",
		"type": "number_card",
		"data": {"number_card_name": "Pending Expense Requests", "col": 3},
	},
	{
		"id": "sp-tre-n04",
		"type": "number_card",
		"data": {"number_card_name": "Approved Expense Requests", "col": 3},
	},
	{"id": "sp-tre-c01", "type": "chart", "data": {"chart_name": "Collection by Service Type", "col": 6}},
	{"id": "sp-tre-c02", "type": "chart", "data": {"chart_name": "Expenses by Department", "col": 6}},
	{"id": "sp-tre-c03", "type": "chart", "data": {"chart_name": "Monthly Collection Trend", "col": 6}},
	{"id": "sp-tre-c04", "type": "chart", "data": {"chart_name": "Expense Status Breakdown", "col": 6}},
	{"id": "sp-tre-s01", "type": "shortcut", "data": {"shortcut_name": "Collection Batch", "col": 3}},
	{"id": "sp-tre-s02", "type": "shortcut", "data": {"shortcut_name": "Expense Request", "col": 3}},
	{"id": "sp-tre-s03", "type": "shortcut", "data": {"shortcut_name": "Remittance", "col": 3}},
	{"id": "sp-tre-s04", "type": "shortcut", "data": {"shortcut_name": "Church Settings", "col": 3}},
	{"id": "sp-tre-s04b", "type": "shortcut", "data": {"shortcut_name": "Church Budget", "col": 3}},
	{
		"id": "sp-tre-s05",
		"type": "shortcut",
		"data": {"shortcut_name": "Member Contribution Report", "col": 3},
	},
	{"id": "sp-tre-s06", "type": "shortcut", "data": {"shortcut_name": "Collection Batch Summary", "col": 3}},
	{"id": "sp-tre-s07", "type": "shortcut", "data": {"shortcut_name": "Budget vs Actual", "col": 3}},
	{
		"id": "sp-tre-s08",
		"type": "shortcut",
		"data": {"shortcut_name": "Department Expenses and Projects", "col": 3},
	},
]


_SECRETARY_NUMBER_CARDS = [
	{"number_card_name": "Total Members", "label": "Total Members"},
	{"number_card_name": "Active Members", "label": "Active Members"},
	{"number_card_name": "Non-Active Members", "label": "Non-Active Members"},
	{"number_card_name": "Active Departments", "label": "Active Departments"},
]

_TREASURER_NUMBER_CARDS = [
	{"number_card_name": "Submitted Batches", "label": "Submitted Batches"},
	{"number_card_name": "Unremitted Batches", "label": "Unremitted Batches"},
	{"number_card_name": "Pending Expense Requests", "label": "Pending Expense Requests"},
	{"number_card_name": "Approved Expense Requests", "label": "Approved Expense Requests"},
]


def ensure_expense_request_workflow():
	if not frappe.db.table_exists("Workflow"):
		return

	# Ensure Workflow State master records exist
	for state_name, style in [
		("Draft", ""),
		("Pending Elder Approval", "Warning"),
		("Approved", "Success"),
		("Rejected", "Danger"),
	]:
		if not frappe.db.exists("Workflow State", state_name):
			frappe.get_doc(
				{"doctype": "Workflow State", "workflow_state_name": state_name, "style": style}
			).insert(ignore_permissions=True)

	# Ensure Workflow Action Master records exist
	for action_name in ("Submit for Approval", "Approve", "Reject", "Resubmit"):
		if not frappe.db.exists("Workflow Action Master", action_name):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action_name}).insert(
				ignore_permissions=True
			)

	wf_name = "Expense Request Approval"
	# Flow: Board creates → Elder approves → Approved (submitted, docstatus=1)
	wf_states = [
		{"state": "Draft", "doc_status": "0", "allow_edit": "Church Board", "is_optional_state": 0},
		{
			"state": "Pending Elder Approval",
			"doc_status": "0",
			"allow_edit": "Church Elder",
			"is_optional_state": 0,
		},
		{"state": "Approved", "doc_status": "1", "allow_edit": "System Manager", "is_optional_state": 0},
		{"state": "Rejected", "doc_status": "0", "allow_edit": "Church Board", "is_optional_state": 0},
	]
	wf_transitions = [
		{
			"state": "Draft",
			"action": "Submit for Approval",
			"next_state": "Pending Elder Approval",
			"allowed": "Church Board",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Elder Approval",
			"action": "Approve",
			"next_state": "Approved",
			"allowed": "Church Elder",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Elder Approval",
			"action": "Reject",
			"next_state": "Rejected",
			"allowed": "Church Elder",
			"allow_self_approval": 1,
		},
		{
			"state": "Rejected",
			"action": "Resubmit",
			"next_state": "Draft",
			"allowed": "Church Board",
			"allow_self_approval": 1,
		},
	]

	if frappe.db.exists("Workflow", wf_name):
		doc = frappe.get_doc("Workflow", wf_name)
		doc.states = []
		doc.transitions = []
	else:
		doc = frappe.new_doc("Workflow")
		doc.name = wf_name
		doc.workflow_name = wf_name
		doc.document_type = "Expense Request"
		doc.workflow_state_field = "status"
		doc.is_active = 1
		doc.send_email_alert = 0
		doc.module = "Church Treasurer"

	for s in wf_states:
		doc.append("states", s)
	for t in wf_transitions:
		doc.append("transitions", t)

	doc.save(ignore_permissions=True)
	frappe.clear_cache(doctype="Expense Request")


def ensure_church_budget_workflow():
	if not frappe.db.table_exists("Workflow"):
		return

	# Workflow States
	# Cycle: Board member creates → Elder reviews → Treasurer approves
	for state_name, style in [
		("Draft", ""),
		("Pending Elder Review", "Warning"),
		("Pending Treasurer Approval", "Warning"),
		("Approved", "Success"),
		("Rejected", "Danger"),
	]:
		if not frappe.db.exists("Workflow State", state_name):
			frappe.get_doc(
				{"doctype": "Workflow State", "workflow_state_name": state_name, "style": style}
			).insert(ignore_permissions=True)

	# Workflow Action Masters
	for action_name in ("Submit for Review", "Elder Approve", "Treasurer Approve", "Reject", "Revise"):
		if not frappe.db.exists("Workflow Action Master", action_name):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action_name}).insert(
				ignore_permissions=True
			)

	wf_name = "Church Budget Approval"
	wf_states = [
		{"state": "Draft", "doc_status": "0", "allow_edit": "Church Board", "is_optional_state": 0},
		{
			"state": "Pending Elder Review",
			"doc_status": "0",
			"allow_edit": "Church Elder",
			"is_optional_state": 0,
		},
		{
			"state": "Pending Treasurer Approval",
			"doc_status": "0",
			"allow_edit": "Church Treasurer",
			"is_optional_state": 0,
		},
		{"state": "Approved", "doc_status": "0", "allow_edit": "System Manager", "is_optional_state": 0},
		{"state": "Rejected", "doc_status": "0", "allow_edit": "Church Board", "is_optional_state": 0},
	]
	wf_transitions = [
		{
			"state": "Draft",
			"action": "Submit for Review",
			"next_state": "Pending Elder Review",
			"allowed": "Church Board",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Elder Review",
			"action": "Elder Approve",
			"next_state": "Pending Treasurer Approval",
			"allowed": "Church Elder",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Elder Review",
			"action": "Reject",
			"next_state": "Rejected",
			"allowed": "Church Elder",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Treasurer Approval",
			"action": "Treasurer Approve",
			"next_state": "Approved",
			"allowed": "Church Treasurer",
			"allow_self_approval": 1,
		},
		{
			"state": "Pending Treasurer Approval",
			"action": "Reject",
			"next_state": "Rejected",
			"allowed": "Church Treasurer",
			"allow_self_approval": 1,
		},
		{
			"state": "Rejected",
			"action": "Revise",
			"next_state": "Draft",
			"allowed": "Church Board",
			"allow_self_approval": 1,
		},
	]

	if frappe.db.exists("Workflow", wf_name):
		doc = frappe.get_doc("Workflow", wf_name)
		doc.states = []
		doc.transitions = []
	else:
		doc = frappe.new_doc("Workflow")
		doc.name = wf_name
		doc.workflow_name = wf_name
		doc.document_type = "Church Budget"
		doc.workflow_state_field = "status"
		doc.is_active = 1
		doc.send_email_alert = 0
		doc.module = "Church Treasurer"

	for s in wf_states:
		doc.append("states", s)
	for t in wf_transitions:
		doc.append("transitions", t)

	doc.save(ignore_permissions=True)
	frappe.clear_cache(doctype="Church Budget")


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
		content=_SECRETARY_CONTENT,
		number_cards=_SECRETARY_NUMBER_CARDS,
		roles=["Church Secretary", "Church Elder", "Church Auditor", "System Manager"],
	)
	_upsert_workspace(
		name="Church Treasurer",
		label="Church Treasurer",
		module="Church Treasurer",
		icon="accounting",
		shortcuts=_TREASURER_SHORTCUTS,
		links=_TREASURER_LINKS,
		content=_TREASURER_CONTENT,
		number_cards=_TREASURER_NUMBER_CARDS,
		roles=["Church Treasurer", "Church Board", "Church Auditor", "Church Elder", "System Manager"],
	)
	frappe.clear_cache(doctype="Workspace")


def _upsert_workspace(
	name, label, module, icon, shortcuts, links=None, content=None, number_cards=None, roles=None
):
	import json as _json

	ws_fields = {
		"label": label,
		"title": label,
		"module": module,
		"icon": icon,
		"public": 1,
		"standard": 1,
	}
	if content is not None:
		ws_fields["content"] = _json.dumps(content, separators=(",", ":"))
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
			row.update(
				{
					"parent": name,
					"parenttype": "Workspace",
					"parentfield": "shortcuts",
					"idx": idx,
					"type": sc["type"],
					"link_to": sc["link_to"],
					"label": sc.get("label", sc["link_to"]),
					"color": sc.get("color", ""),
				}
			)
			row.db_insert()

	# Sync links (sidebar items)
	if links and frappe.db.table_exists("Workspace Link"):
		frappe.db.delete("Workspace Link", {"parent": name, "parenttype": "Workspace"})
		for idx, lk in enumerate(links, start=1):
			row = frappe.new_doc("Workspace Link")
			row.update(
				{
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
				}
			)
			row.db_insert()

	# Sync number cards (KPI tiles on workspace home)
	if number_cards and frappe.db.table_exists("Workspace Number Card"):
		frappe.db.delete("Workspace Number Card", {"parent": name, "parenttype": "Workspace"})
		for idx, nc in enumerate(number_cards, start=1):
			row = frappe.new_doc("Workspace Number Card")
			row.update(
				{
					"parent": name,
					"parenttype": "Workspace",
					"parentfield": "number_cards",
					"idx": idx,
					"number_card_name": nc["number_card_name"],
					"label": nc.get("label", nc["number_card_name"]),
				}
			)
			row.db_insert()

	# Sync workspace roles (controls who sees this workspace in the sidebar)
	if roles:
		frappe.db.delete("Has Role", {"parent": name, "parenttype": "Workspace"})
		for role in roles:
			row = frappe.new_doc("Has Role")
			row.update(
				{
					"parent": name,
					"parenttype": "Workspace",
					"parentfield": "roles",
					"role": role,
				}
			)
			row.db_insert()
