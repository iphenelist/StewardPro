import frappe
from frappe import _
from frappe.utils import cint, flt


def split_offering(amount, precision=2, conference_percent=None):
    """Split Sabbath Service offerings to the conference and the remainder locally."""
    if conference_percent is None:
        settings = get_church_settings()
        conference_percent = settings.conference_offering_percent or 58
    pct = flt(conference_percent) / 100
    conference = flt(flt(amount) * pct, precision)
    local = flt(flt(amount) - conference, precision)
    return conference, local


def get_money_precision():
    return (
        cint(frappe.db.get_default("currency_precision"))
        or cint(frappe.db.get_single_value("System Settings", "currency_precision"))
        or 2
    )


def get_church_settings():
    return frappe.get_cached_doc("Church Settings")


