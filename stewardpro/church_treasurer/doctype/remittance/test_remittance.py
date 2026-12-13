# Copyright (c) 2026, StewardPro and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import flt


class TestRemittance(UnitTestCase):
	def _make_remittance(self, rows=None):
		rem = frappe.new_doc("Remittance")
		for row in rows or []:
			rem.append("batches", row)
		return rem

	def test_calculates_totals_from_batches(self):
		rem = self._make_remittance([
			{"tithe_amount": 10000, "conference_offering_amount": 5800},
			{"tithe_amount": 8000, "conference_offering_amount": 4640},
		])

		rem.calculate()

		self.assertEqual(rem.total_tithe, 18000)
		self.assertEqual(rem.total_conference_offering, 10440)
		self.assertEqual(rem.total_remittance, 28440)

	def test_empty_remittance_has_zero_total(self):
		rem = self._make_remittance()
		rem.calculate()

		self.assertEqual(flt(rem.total_remittance), 0)

	def test_duplicate_batch_raises(self):
		rem = self._make_remittance([
			{"collection_batch": "CB-001", "tithe_amount": 1000, "conference_offering_amount": 580},
			{"collection_batch": "CB-001", "tithe_amount": 1000, "conference_offering_amount": 580},
		])
		# Give rows an idx so the error message works
		for i, row in enumerate(rem.batches, start=1):
			row.idx = i

		with self.assertRaises(frappe.exceptions.ValidationError):
			rem.refresh_rows()

	def test_before_submit_blocks_zero_total(self):
		rem = self._make_remittance()
		rem.calculate()

		with self.assertRaises(frappe.exceptions.ValidationError):
			rem.before_submit()
