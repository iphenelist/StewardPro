import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate, today


class ChurchMember(Document):
    def validate(self):
        self.full_name = " ".join(
            part.strip() for part in (self.first_name, self.middle_name, self.last_name) if part
        )
        self.validate_dates()
        self.validate_household()
        self.track_status_change()

    def track_status_change(self):
        before = self.get_doc_before_save()
        if not before:
            self.status_changed_on = self.status_changed_on or nowdate()
        elif before.member_status != self.member_status:
            self.status_changed_on = nowdate()

        if self.login_user:
            existing = frappe.db.get_value(
                "Church Member",
                {"login_user": self.login_user, "name": ["!=", self.name]},
                "name",
            )
            if existing:
                frappe.throw(
                    _("Login User {0} is already linked to Church Member {1}").format(
                        self.login_user, existing
                    )
                )

    def validate_dates(self):
        if self.date_of_birth and getdate(self.date_of_birth) > getdate(today()):
            frappe.throw(_("Date of Birth cannot be in the future"))
        if self.status_changed_on and getdate(self.status_changed_on) > getdate(today()):
            frappe.throw(_("Status Changed On cannot be in the future"))
        if self.baptism_date and self.date_of_birth:
            if getdate(self.baptism_date) < getdate(self.date_of_birth):
                frappe.throw(_("Baptism Date cannot be before Date of Birth"))
        if self.membership_date and self.baptism_date:
            if getdate(self.membership_date) < getdate(self.baptism_date):
                frappe.throw(_("Membership Date cannot be before Baptism Date"))

    def validate_household(self):
        if self.household_head and self.household_head == self.name:
            frappe.throw(_("A member cannot be their own household head reference"))
