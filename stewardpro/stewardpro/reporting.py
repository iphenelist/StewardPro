import frappe


@frappe.whitelist()
def get_report_settings(report_name):
	try:
		settings = frappe.get_cached_doc("Church Settings")
		return frappe._dict(week_start_day=settings.week_start_day or "Sunday")
	except Exception:
		return frappe._dict(week_start_day="Sunday")


@frappe.whitelist()
def get_report_charts(report_name, filters=None):
	return []
