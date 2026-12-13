import frappe
from frappe import _

_ROLES = ["Church Secretary"]

_VIEW_CONTACT = "Contact List"
_VIEW_DEPT = "By Department"

CONTACT_COLUMNS = [
	{"fieldname": "member", "label": "Member", "fieldtype": "Link", "options": "Church Member", "width": 140},
	{"fieldname": "full_name", "label": "Name", "fieldtype": "Data", "width": 180},
	{"fieldname": "member_status", "label": "Status", "fieldtype": "Data", "width": 110},
	{"fieldname": "mobile_no", "label": "Mobile", "fieldtype": "Data", "width": 130},
	{"fieldname": "email", "label": "Email", "fieldtype": "Data", "width": 180},
	{"fieldname": "departments", "label": "Departments", "fieldtype": "Data", "width": 180},
]

DEPT_COLUMNS = [
	{
		"fieldname": "department",
		"label": "Department",
		"fieldtype": "Link",
		"options": "Church Department",
		"width": 160,
	},
	{"fieldname": "member", "label": "Member", "fieldtype": "Link", "options": "Church Member", "width": 140},
	{"fieldname": "member_name", "label": "Member Name", "fieldtype": "Data", "width": 180},
	{"fieldname": "role", "label": "Department Role", "fieldtype": "Data", "width": 140},
]


def _authorize():
	role_set = set(frappe.get_roles())
	if "System Manager" not in role_set and not role_set.intersection(_ROLES):
		frappe.throw(_("You do not have permission to access this report"), frappe.PermissionError)


def _get_context(filters):
	filters = frappe._dict(filters or {})
	_authorize()
	settings = frappe.get_cached_doc("Church Settings")
	return frappe._dict(
		filters=filters,
		settings=settings,
		view=filters.get("view") or _VIEW_CONTACT,
		department=filters.get("department"),
	)


def execute(filters=None):
	context = _get_context(filters)
	if context.view == _VIEW_DEPT:
		rows = _run_by_department(context)
		counts = {}
		for row in rows:
			counts[row.department] = counts.get(row.department, 0) + 1
		chart = {
			"title": "Members per Department",
			"type": "bar",
			"data": {
				"labels": list(counts),
				"datasets": [{"name": "Members", "values": list(counts.values())}],
			},
		}
		return DEPT_COLUMNS, rows, None, chart, None
	rows = _run_contact_list(context)
	return CONTACT_COLUMNS, rows, None, None, None


def _run_contact_list(context):
	ChurchMember = frappe.qb.DocType("Church Member")
	ChurchDeptMember = frappe.qb.DocType("Church Department Member")
	ChurchDept = frappe.qb.DocType("Church Department")
	rows = (
		frappe.qb.from_(ChurchMember)
		.left_join(ChurchDeptMember)
		.on(
			(ChurchDeptMember.member == ChurchMember.name)
			& (ChurchDeptMember.parenttype == "Church Department")
		)
		.left_join(ChurchDept)
		.on(ChurchDept.name == ChurchDeptMember.parent)
		.select(
			ChurchMember.name.as_("member"),
			ChurchMember.full_name,
			ChurchMember.member_status,
			ChurchMember.mobile_no,
			ChurchMember.email,
			ChurchDept.department_name,
		)
		.orderby(ChurchMember.full_name)
		.run(as_dict=True)
	)
	seen = {}
	for row in rows:
		key = row.member
		if key not in seen:
			seen[key] = frappe._dict(
				member=row.member,
				full_name=row.full_name,
				member_status=row.member_status,
				mobile_no=row.mobile_no,
				email=row.email,
				_depts=set(),
			)
		if row.department_name:
			seen[key]._depts.add(row.department_name)
	return [
		frappe._dict(
			member=e.member,
			full_name=e.full_name,
			member_status=e.member_status,
			mobile_no=e.mobile_no,
			email=e.email,
			departments=", ".join(sorted(e._depts)),
		)
		for e in seen.values()
	]


def _run_by_department(context):
	ChurchDeptMember = frappe.qb.DocType("Church Department Member")
	ChurchDept = frappe.qb.DocType("Church Department")
	ChurchMember = frappe.qb.DocType("Church Member")
	q = (
		frappe.qb.from_(ChurchDeptMember)
		.inner_join(ChurchDept)
		.on(ChurchDept.name == ChurchDeptMember.parent)
		.inner_join(ChurchMember)
		.on(ChurchMember.name == ChurchDeptMember.member)
		.select(
			ChurchDept.name.as_("department"),
			ChurchMember.name.as_("member"),
			ChurchMember.full_name.as_("member_name"),
			ChurchDeptMember.role,
		)
		.where(ChurchDeptMember.parenttype == "Church Department")
		.orderby(ChurchDept.department_name)
		.orderby(ChurchMember.full_name)
	)
	if context.department:
		q = q.where(ChurchDept.name == context.department)
	return q.run(as_dict=True)
