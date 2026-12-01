import frappe
from frappe import _
from frappe.model.document import Document


class ChurchSettings(Document):
    def validate(self):
        if self.remittance_day and not (1 <= int(self.remittance_day) <= 28):
            frappe.throw(_("Remittance Day must be between 1 and 28"))
