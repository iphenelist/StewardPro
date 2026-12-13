import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from stewardpro.utils import get_money_precision


class Remittance(Document):
	@frappe.whitelist()
	def fetch_batches(self):
		"""Fill the table with submitted Collection Batches that are not yet remitted."""
		to_date = self.to_date or self.remittance_date
		if self.from_date:
			date_filter = ["between", [self.from_date, to_date]]
		else:
			date_filter = ["<=", to_date]
		rows = frappe.get_all(
			"Collection Batch",
			filters={"docstatus": 1, "collection_date": date_filter},
			fields=["name", "collection_date", "total_tithe", "total_conference_offering", "remittance"],
			order_by="collection_date asc, name asc",
		)
		self.set("batches", [])
		for r in rows:
			if r.remittance:
				continue
			if not (flt(r.total_tithe) or flt(r.total_conference_offering)):
				continue
			self.append(
				"batches",
				{
					"collection_batch": r.name,
					"collection_date": r.collection_date,
					"tithe_amount": r.total_tithe,
					"conference_offering_amount": r.total_conference_offering,
				},
			)
		self.calculate()
		if not self.batches:
			frappe.msgprint(_("No unremitted collection batches found for this period"))

	def before_insert(self):
		if not self.conference_bank_account:
			self.conference_bank_account = frappe.db.get_single_value(
				"Church Settings", "conference_bank_account"
			)

	def validate(self):
		if not self.conference_bank_account:
			self.conference_bank_account = frappe.db.get_single_value(
				"Church Settings", "conference_bank_account"
			)
		self.refresh_rows()
		self.calculate()

	def before_submit(self):
		precision = get_money_precision()
		if flt(self.total_remittance, precision) <= 0:
			frappe.throw(_("Nothing to remit — add collection batches first"))

	def on_submit(self):
		for row in self.batches:
			frappe.db.set_value(
				"Collection Batch", row.collection_batch, "remittance", self.name, update_modified=False
			)
		try:
			from stewardpro.church_treasurer.erpnext_integration import make_remittance_je

			je_name = make_remittance_je(self)
			if je_name:
				frappe.db.set_value(
					"Remittance", self.name, "journal_entry", je_name, update_modified=False
				)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "ERPNext JE on Remittance submit")

	def on_cancel(self):
		for row in self.batches:
			if frappe.db.get_value("Collection Batch", row.collection_batch, "remittance") == self.name:
				frappe.db.set_value(
					"Collection Batch", row.collection_batch, "remittance", "", update_modified=False
				)
		try:
			from stewardpro.church_treasurer.erpnext_integration import cancel_remittance_je

			cancel_remittance_je(self)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "ERPNext JE cancel on Remittance")

	# ----- helpers -----
	def refresh_rows(self):
		"""Re-read amounts from the batches so nothing can be edited by hand."""
		seen = set()
		for row in self.batches:
			if row.collection_batch in seen:
				frappe.throw(_("Row {0}: batch {1} is listed twice").format(row.idx, row.collection_batch))
			seen.add(row.collection_batch)
			b = frappe.db.get_value(
				"Collection Batch",
				row.collection_batch,
				["docstatus", "collection_date", "total_tithe", "total_conference_offering", "remittance"],
				as_dict=True,
			)
			if not b or b.docstatus != 1:
				frappe.throw(
					_("Row {0}: {1} is not a submitted Collection Batch").format(
						row.idx, row.collection_batch
					)
				)
			if b.remittance and b.remittance != self.name:
				frappe.throw(
					_("Row {0}: {1} is already in Remittance {2}").format(
						row.idx, row.collection_batch, b.remittance
					)
				)
			row.collection_date = b.collection_date
			row.tithe_amount = b.total_tithe
			row.conference_offering_amount = b.total_conference_offering

	def calculate(self):
		precision = get_money_precision()
		self.total_tithe = flt(sum(flt(r.tithe_amount) for r in self.batches), precision)
		self.total_conference_offering = flt(
			sum(flt(r.conference_offering_amount) for r in self.batches), precision
		)
		self.total_remittance = flt(self.total_tithe + self.total_conference_offering, precision)
