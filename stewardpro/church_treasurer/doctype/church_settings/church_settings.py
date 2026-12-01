import frappe
from frappe import _
from frappe.model.document import Document


class ChurchSettings(Document):
    def validate(self):
        if self.remittance_day and not (1 <= int(self.remittance_day) <= 28):
            frappe.throw(_("Remittance Day must be between 1 and 28"))
        if self.sms_template and len(self.sms_template) > 160:
            frappe.throw(
                _("SMS Template must not exceed 160 characters (currently {0})").format(len(self.sms_template))
            )
