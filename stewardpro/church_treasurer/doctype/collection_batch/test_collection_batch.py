# Copyright (c) 2026, StewardPro and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase


# On IntegrationTestCase, the doctype test records and all
# link-field test record dependencies are recursively loaded
# Use these module variables to add/remove to/from that list
EXTRA_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]
IGNORE_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]



class TestCollectionBatch(UnitTestCase):
	def test_sabbath_service_offering_is_split_58_42(self):
		batch = frappe.new_doc("Collection Batch")
		batch.service_type = "Sabbath Service"
		batch.append("contributions", {"tithe_amount": 0, "offering_amount": 100})

		batch.calculate()

		self.assertEqual(batch.total_conference_offering, 58)
		self.assertEqual(batch.total_local_offering, 42)

	def test_other_service_amount_is_local_only(self):
		batch = frappe.new_doc("Collection Batch")
		batch.service_type = "Prayer Meeting"
		batch.append("contributions", {"amount": 100})

		batch.calculate()

		self.assertEqual(batch.total_tithe, 0)
		self.assertEqual(batch.total_conference_offering, 0)
		self.assertEqual(batch.total_local_offering, 100)
