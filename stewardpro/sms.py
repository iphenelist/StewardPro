"""ROD SMS integration — https://www.rodsms.com/api/v1

API contract:
  POST /messages
  Authorization: Bearer rodsms_live_<key>
  Body: { sender_id, recipient (255XXXXXXXXX), message, sms_type }
  Response: { success, data: { id, submission_status, estimated_segments }, request_id }

Character limits:
  GSM-7  : 160 chars = 1 credit (153 chars/segment for multipart)
  Unicode: 70 chars  = 1 credit (67 chars/segment for multipart)
  Target : ≤ 160 chars per receipt so each member costs exactly 1 credit.
"""

import frappe
from frappe.utils import flt, format_date

_BASE_URL = "https://www.rodsms.com/api/v1"


def send_contribution_sms(batch_doc):
    """Send tithe receipt SMS to every member who has a tithe entry and a mobile number."""
    settings = frappe.get_cached_doc("Church Settings")
    if not (
        getattr(settings, "sms_enabled", 0)
        and getattr(settings, "sms_send_on_submit", 0)
        and getattr(settings, "sms_api_key", None)
    ):
        return

    church = getattr(settings, "church_name", None) or "Church"
    currency = getattr(settings, "currency", None) or "TZS"
    date_str = format_date(batch_doc.collection_date)

    for row in batch_doc.contributions:
        if not row.member or not flt(row.tithe_amount):
            continue
        mobile = frappe.db.get_value("Church Member", row.member, "mobile_no")
        if not mobile:
            continue

        message = _build_message(settings, church, currency, row, date_str)
        # Idempotency-Key per row: safe to retry without double-charging
        _post_sms(settings, mobile, message, f"batch-{batch_doc.name}-{row.idx}")


def _build_message(settings, church, currency, row, date_str):
    template = getattr(settings, "sms_template", None) or (
        "{church}: {member}, Tithe {currency} {tithe}, Offering {currency} {offering} "
        "on {date}. Total {currency} {total}. Thank you!"
    )
    try:
        msg = template.format(
            church=church,
            member=row.member,
            currency=currency,
            tithe=_fmt(row.tithe_amount),
            offering=_fmt(row.offering_amount),
            date=date_str,
            total=_fmt(row.amount),
        )
    except (KeyError, ValueError):
        msg = (
            f"{church}: {row.member}, Tithe {currency} {_fmt(row.tithe_amount)}, "
            f"Offering {currency} {_fmt(row.offering_amount)} on {date_str}. "
            f"Total {currency} {_fmt(row.amount)}. Thank you!"
        )
    return msg[:160]  # hard cap — 1 GSM-7 segment, 1 credit


def _fmt(amount):
    return frappe.format_value(flt(amount), {"fieldtype": "Currency"})


def _post_sms(settings, mobile, message, idempotency_key):
    try:
        import requests

        resp = requests.post(
            f"{_BASE_URL}/messages",
            headers={
                "Authorization": f"Bearer {settings.sms_api_key}",
                "Content-Type": "application/json",
                "Idempotency-Key": idempotency_key,
            },
            json={
                "sender_id": getattr(settings, "sms_sender_id", None) or "CHURCH",
                "recipient": mobile,
                "message": message,
                "sms_type": "transactional",
            },
            timeout=15,
        )
        data = resp.json()
        if not data.get("success"):
            err = data.get("error", {})
            frappe.log_error(
                f"code={err.get('code')} message={err.get('message')} to={mobile}",
                "ROD SMS",
            )
    except Exception:
        frappe.log_error(frappe.get_traceback(), f"ROD SMS failed — {mobile}")


@frappe.whitelist()
def send_test_sms(mobile):
    """Send a test SMS from Church Settings. Called by the JS test button."""
    settings = frappe.get_cached_doc("Church Settings")
    if not getattr(settings, "sms_api_key", None):
        frappe.throw("ROD SMS API Key is not set in Church Settings")
    church = getattr(settings, "church_name", None) or "Church"
    _post_sms(
        settings,
        mobile,
        f"Test message from {church} via ROD SMS. If you received this, SMS is working!",
        "test-sms",
    )
    return "Test SMS queued — check Frappe Error Log if it does not arrive."
