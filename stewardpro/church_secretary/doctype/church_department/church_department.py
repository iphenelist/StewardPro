import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count

MANAGER_ROLE = "Church Department Manager"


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

    def on_update(self):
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
