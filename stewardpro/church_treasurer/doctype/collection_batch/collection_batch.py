import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from stewardpro.utils import get_church_settings, get_money_precision, split_offering


class CollectionBatch(Document):
    def validate(self):
        self.calculate()

    def before_submit(self):
        self.validate_counters()
        self.validate_counted_cash()

    def on_submit(self):
        try:
            from stewardpro.sms import send_contribution_sms
            send_contribution_sms(self)
        except Exception:
            frappe.log_error(frappe.get_traceback(), "SMS on Collection Batch submit")

    def on_cancel(self):
        if self.remittance:
            frappe.throw(
                _("This batch is already in Remittance {0}. Cancel the remittance first.").format(
                    self.remittance
                )
            )

    # ----- helpers -----
    def calculate(self):
        precision = get_money_precision()
        tithe = conf_off = local = 0.0
        is_sabbath_service = self.service_type == "Sabbath Service"
        if not self.contributions:
            frappe.throw(_("Add at least one contribution line"))
        for row in self.contributions:
            if is_sabbath_service:
                if row.tithe_amount is None or row.offering_amount is None:
                    frappe.throw(
                        _("Row {0}: enter both Tithe and Offering amounts; use zero if none").format(row.idx)
                    )
                row_tithe = flt(row.tithe_amount, precision)
                offering = flt(row.offering_amount, precision)
                if row_tithe < 0 or offering < 0:
                    frappe.throw(_("Row {0}: Tithe and Offering amounts cannot be negative").format(row.idx))
                if row_tithe and not row.member:
                    frappe.throw(_("Row {0}: a member is required when Tithe is entered").format(row.idx))
                if not row_tithe and not offering:
                    frappe.throw(_("Row {0}: Tithe and Offering cannot both be zero").format(row.idx))
                row.amount = flt(row_tithe + offering, precision)
                offering_conference, loc = split_offering(offering, precision)
                conf = flt(row_tithe + offering_conference, precision)
                tithe += row_tithe
                conf_off += offering_conference
            else:
                amount = flt(row.amount, precision)
                if amount <= 0:
                    frappe.throw(_("Row {0}: amount must be greater than zero").format(row.idx))
                conf = 0
                loc = amount
                row.amount = amount

            row.conference_amount = conf
            row.local_amount = loc
            local += loc

        self.total_tithe = flt(tithe, precision)
        self.total_conference_offering = flt(conf_off, precision)
        self.total_local_offering = flt(local, precision)
        self.total_amount = flt(
            self.total_tithe + self.total_conference_offering + self.total_local_offering, precision
        )

    def validate_counters(self):
        settings = get_church_settings()
        if settings.require_two_counters:
            if not (self.counter_1 and self.counter_2):
                frappe.throw(_("Two counters are required before this batch can be submitted"))
            if self.counter_1 == self.counter_2:
                frappe.throw(_("Counter 1 and Counter 2 must be two different people"))

    def validate_counted_cash(self):
        precision = get_money_precision()
        if flt(self.counted_cash, precision) != flt(self.total_amount, precision):
            frappe.throw(
                _(
                    "Counted Cash Total ({0}) does not equal the contribution total ({1}). "
                    "Recount or correct the lines."
                ).format(
                    frappe.format_value(self.counted_cash, {"fieldtype": "Currency"}),
                    frappe.format_value(self.total_amount, {"fieldtype": "Currency"}),
                )
            )
