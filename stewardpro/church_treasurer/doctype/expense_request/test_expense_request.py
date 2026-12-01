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

    def test_budget_overrun_requires_exception_path(self):
        request = frappe.new_doc("Expense Request")
        request.annual_budget = 100
        request.budget_spent = 80
        request.pending_commitments = 10
        request.total_amount = 11

        self.assertTrue(request.get_is_over_budget())

        request.total_amount = 10
        self.assertFalse(request.get_is_over_budget())

    def test_conference_remittance_print_format_is_installed(self):
        print_format = frappe.get_doc("Print Format", "Conference Remittance")

        self.assertEqual(print_format.doc_type, "Remittance")
        validate_template(print_format.html)
