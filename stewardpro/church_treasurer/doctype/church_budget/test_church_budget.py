# Copyright (c) 2026, StewardPro and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase


class TestChurchBudget(UnitTestCase):
	def test_calculates_total_from_items(self):
		budget = frappe.new_doc("Church Budget")
		budget.append("items", {"quantity": 4, "unit_cost": 500})
		budget.append("items", {"quantity": 2, "unit_cost": 1500})

		budget._calculate_total()

		self.assertEqual(budget.items[0].amount, 2000)
		self.assertEqual(budget.items[1].amount, 3000)
		self.assertEqual(budget.total_amount, 5000)

	def test_new_doc_starts_as_draft(self):
		budget = frappe.new_doc("Church Budget")
		budget.before_insert()

		self.assertEqual(budget.status, "Draft")
		self.assertEqual(budget.submitted_by, frappe.session.user)

	def test_approved_budget_blocked_from_content_edit(self):
		budget = frappe.new_doc("Church Budget")
		budget.status = "Approved"
		budget.append("items", {"quantity": 1, "unit_cost": 100, "amount": 100})
		budget.total_amount = 100

		# Simulate a before-save state where status was already Approved
		class _Before:
			status = "Approved"
			items = budget.items

		budget.get_doc_before_save = lambda: _Before()

		with self.assertRaises(frappe.exceptions.ValidationError):
			budget._validate_edit_state()

	def test_workflow_status_change_is_allowed_without_item_change(self):
		budget = frappe.new_doc("Church Budget")
		budget.status = "Pending Elder Review"
		budget.append("items", {"quantity": 1, "unit_cost": 100, "amount": 100})

		class _Before:
			status = "Draft"
			items = budget.items

		budget.get_doc_before_save = lambda: _Before()

		# Should not raise — only status changed, items identical
		budget._validate_edit_state()
