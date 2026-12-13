# Copyright (c) 2026, StewardPro and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase
from frappe.utils.jinja import validate_template


class TestExpenseRequest(UnitTestCase):
	def test_calculates_itemized_estimate(self):
		request = frappe.new_doc("Expense Request")
		request.append("items", {"qty": 2, "rate": 12})
		request.append("items", {"qty": 3, "rate": 4})

		request.calculate_total()

		self.assertEqual(request.items[0].amount, 24)
		self.assertEqual(request.items[1].amount, 12)
		self.assertEqual(request.total_amount, 36)

	def test_new_doc_starts_as_draft(self):
		request = frappe.new_doc("Expense Request")
		request.before_insert()

		self.assertEqual(request.status, "Draft")
		self.assertEqual(request.requester, frappe.session.user)

	def test_content_edit_blocked_once_submitted_for_approval(self):
		request = frappe.new_doc("Expense Request")
		request.status = "Pending Elder Approval"
		request.append("items", {"qty": 1, "rate": 100, "amount": 100})
		request.total_amount = 100

		class _Before:
			status = "Pending Elder Approval"
			items = request.items

		request.get_doc_before_save = lambda: _Before()
		request.flags.allow_workflow_save = False
		request.flags.in_apply_workflow = False

		with self.assertRaises(frappe.exceptions.ValidationError):
			request.validate_edit_state()

	def test_workflow_status_transition_is_allowed(self):
		request = frappe.new_doc("Expense Request")
		request.status = "Pending Elder Approval"
		request.append("items", {"qty": 1, "rate": 100, "amount": 100})

		class _Before:
			status = "Draft"
			items = request.items

		request.get_doc_before_save = lambda: _Before()

		# Should not raise — only status changed
		request.validate_edit_state()

	def test_items_changed_detects_amount_difference(self):
		request = frappe.new_doc("Expense Request")
		request.append("items", {"qty": 1, "rate": 100, "amount": 100})
		before = frappe._dict(items=[frappe._dict(amount=200)])

		self.assertTrue(request._items_changed(before))

	def test_items_changed_returns_false_when_identical(self):
		request = frappe.new_doc("Expense Request")
		request.append("items", {"qty": 1, "rate": 100, "amount": 100})
		before = frappe._dict(items=[frappe._dict(amount=100)])

		self.assertFalse(request._items_changed(before))

	def test_conference_remittance_print_format_is_installed(self):
		print_format = frappe.get_doc("Print Format", "Conference Remittance")

		self.assertEqual(print_format.doc_type, "Remittance")
		validate_template(print_format.html)
