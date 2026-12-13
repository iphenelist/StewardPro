import frappe
from frappe import _
from frappe.utils import flt, nowdate


def create_weekly_remittance():
	"""
	Auto-create a Draft Remittance for all unremitted submitted Collection Batches.
	Scheduled for Sunday 00:00 (Saturday midnight).
	Treasurers review the draft, fill in the payment reference, and submit.
	"""
	CB = frappe.qb.DocType("Collection Batch")
	batches = (
		frappe.qb.from_(CB)
		.select(CB.name, CB.collection_date, CB.total_tithe, CB.total_conference_offering)
		.where(CB.docstatus == 1)
		.where((CB.remittance.isnull()) | (CB.remittance == ""))
		.where((CB.total_tithe > 0) | (CB.total_conference_offering > 0))
		.orderby(CB.collection_date)
		.orderby(CB.name)
		.run(as_dict=True)
	)

	if not batches:
		return

	today = nowdate()

	# Duplicate guard: skip if a draft was already created today
	existing = frappe.db.get_value(
		"Remittance",
		{"docstatus": 0, "creation": [">=", today]},
		"name",
	)
	if existing:
		frappe.logger().info(f"Auto-remittance: draft {existing} already exists for today, skipping")
		return

	settings = frappe.get_cached_doc("Church Settings")
	payment_account = getattr(settings, "bank_account", None) or getattr(settings, "cash_account", None)
	conference_bank_account = getattr(settings, "conference_bank_account", None)

	from_date = batches[0].collection_date
	to_date = batches[-1].collection_date

	rem = frappe.get_doc(
		{
			"doctype": "Remittance",
			"remittance_date": today,
			"from_date": from_date,
			"to_date": to_date,
			"payment_account": payment_account,
			"notes": _(
				"Auto-created by scheduler on {0}. Please verify amounts, fill in the bank reference number, then submit."
			).format(today),
			"conference_bank_account": conference_bank_account,
		}
	)

	for batch in batches:
		rem.append(
			"batches",
			{
				"collection_batch": batch.name,
				"collection_date": batch.collection_date,
				"tithe_amount": flt(batch.total_tithe),
				"conference_offering_amount": flt(batch.total_conference_offering),
			},
		)

	rem.insert(ignore_permissions=True)
	frappe.db.commit()

	_notify_treasurers(rem.name, len(rem.batches))


def _notify_treasurers(remittance_name, batch_count):
	"""Send a desk notification to all active Church Treasurer users."""
	User = frappe.qb.DocType("User")
	HasRole = frappe.qb.DocType("Has Role")
	treasurer_users = (
		frappe.qb.from_(User)
		.join(HasRole)
		.on(HasRole.parent == User.name)
		.select(User.name)
		.where(HasRole.role == "Church Treasurer")
		.where(User.enabled == 1)
		.where(User.name != "Guest")
		.distinct()
		.run(as_list=True)
	)
	if not treasurer_users:
		return

	message = _(
		"Weekly Remittance {0} has been auto-created for {1} collection batch(es). Please review and submit."
	).format(frappe.bold(remittance_name), batch_count)
	for (user,) in treasurer_users:
		frappe.publish_realtime(
			"eval_js",
			f"frappe.msgprint({{ message: {frappe.as_json(message)}, indicator: 'blue', title: 'Remittance Ready' }})",
			user=user,
		)
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"subject": _("Weekly Remittance Created — {0}").format(remittance_name),
				"email_content": message,
				"for_user": user,
				"document_type": "Remittance",
				"document_name": remittance_name,
				"type": "Alert",
			}
		).insert(ignore_permissions=True)
