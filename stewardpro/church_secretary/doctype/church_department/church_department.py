import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count

MANAGER_ROLE = "Church Board"


def setup_all_department_income_accounts():
	"""One-off: create income accounts for all existing departments that lack one."""
	for dept in frappe.get_all("Church Department", fields=["name", "department_name", "income_account"]):
		doc = frappe.get_doc("Church Department", dept.name)
		_ensure_income_account(doc)
	frappe.db.commit()
	print("Done — income accounts created for all departments.")


def _ensure_income_account(department):
	"""Auto-create the department income group and the department's own income account if missing."""
	settings = frappe.get_cached_doc("Church Settings")
	company = getattr(settings, "company", None)
	if not company:
		return
	abbr = frappe.db.get_value("Company", company, "abbr") or ""

	# Step 1 — ensure the department income group account exists
	group = getattr(settings, "department_income_group", None)
	if not group:
		# derive group name and create it under the same parent as local_offering_income_account
		group_leaf = f"Department Income - {abbr}" if abbr else "Department Income"
		if not frappe.db.exists("Account", group_leaf):
			local_acct = getattr(settings, "local_offering_income_account", None)
			parent_of_local = frappe.db.get_value("Account", local_acct, "parent_account") if local_acct else None
			if not parent_of_local:
				return  # can't determine parent — skip
			frappe.get_doc({
				"doctype": "Account",
				"account_name": "Department Income",
				"parent_account": parent_of_local,
				"is_group": 1,
				"company": company,
			}).insert(ignore_permissions=True)
		group = group_leaf
		frappe.db.set_value("Church Settings", "Church Settings", "department_income_group", group)

	# Step 2 — ensure this department's income account exists
	if department.income_account:
		return
	account_name = f"{department.department_name} Income"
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
