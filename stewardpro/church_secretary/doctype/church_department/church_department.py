import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count

MANAGER_ROLE = "Church Board"


def _ensure_income_account(department):
	"""Auto-create an income account under the department income group if not already set."""
	if department.income_account:
		return
	settings = frappe.get_cached_doc("Church Settings")
	group = getattr(settings, "department_income_group", None)
	company = getattr(settings, "company", None)
	if not (group and company):
		return
	account_name = f"{department.department_name} Income"
	# account may already exist from a previous save
	abbr = frappe.db.get_value("Company", company, "abbr") or ""
	full_name = f"{account_name} - {abbr}" if abbr else account_name
	if not frappe.db.exists("Account", full_name):
		frappe.get_doc({
			"doctype": "Account",
			"account_name": account_name,
			"parent_account": group,
			"is_group": 0,
			"company": company,
		}).insert(ignore_permissions=True)
	frappe.db.set_value("Church Department", department.name, "income_account", full_name)


def _revoke_manager_role_if_unneeded(user):
	if not user:
		return
	CD = frappe.qb.DocType("Church Department")
	count = (
		frappe.qb.from_(CD)
		.select(Count("*"))
		.where((CD.manager_user == user) & (CD.is_active == 1))
		.run()[0][0]
	)
	if not count:
		frappe.get_doc("User", user).remove_roles(MANAGER_ROLE)


class ChurchDepartment(Document):
	def validate(self):
		seen = set()
		for row in self.members:
			if row.member in seen:
				frappe.throw(_("Row {0}: member {1} is listed twice").format(row.idx, row.member))
			seen.add(row.member)

	def after_insert(self):
		_ensure_income_account(self)

	def on_update(self):
		_ensure_income_account(self)
		before = self.get_doc_before_save()
		old_user = before.manager_user if before else None
		if old_user and old_user != self.manager_user:
			self.remove_manager_permission(old_user)
			_revoke_manager_role_if_unneeded(old_user)
		if self.manager_user:
			self.add_manager_permission(self.manager_user)

	def on_trash(self):
		if self.manager_user:
			self.remove_manager_permission(self.manager_user)
			_revoke_manager_role_if_unneeded(self.manager_user)

	def add_manager_permission(self, user):
		if MANAGER_ROLE not in frappe.get_roles(user):
			frappe.get_doc("User", user).add_roles(MANAGER_ROLE)
		if not frappe.db.exists(
			"User Permission", {"user": user, "allow": "Church Department", "for_value": self.name}
		):
			frappe.get_doc(
				{
					"doctype": "User Permission",
					"user": user,
					"allow": "Church Department",
					"for_value": self.name,
					"apply_to_all_doctypes": 1,
				}
			).insert(ignore_permissions=True)

	def remove_manager_permission(self, user):
		for name in frappe.get_all(
			"User Permission", filters={"user": user, "allow": "Church Department", "for_value": self.name}
		):
			frappe.delete_doc("User Permission", name.name, ignore_permissions=True)
