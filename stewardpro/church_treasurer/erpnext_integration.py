"""
ERPNext accounting integration for StewardPro.

Three entry points, each called from a doctype controller:
  make_collection_je  - CollectionBatch.on_submit
  make_remittance_je  - Remittance.on_submit
  make_expense_je     - ExpenseRequest when status becomes Completed

Each function creates one Journal Entry and returns its name.
The cancel counterparts cancel and delete the linked JE.

All account mapping is read from Church Settings (Accounting tab).
If the company or any required account is not configured the function
logs a warning and returns None so that the doctype submit still
succeeds; the treasurer can post the JE manually later.
"""

import frappe
from frappe import _
from frappe.utils import flt, nowdate


def _get_settings():
	return frappe.get_cached_doc("Church Settings")


def _acct_config_complete(settings, *fields):
	"""Return True only if every named field is set on settings."""
	for f in fields:
		if not getattr(settings, f, None):
			return False
	return True


def _cancel_je(je_name):
	if not je_name:
		return
	try:
		je = frappe.get_doc("Journal Entry", je_name)
		if je.docstatus == 1:
			je.cancel()
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Cancel JE {je_name}")


# ---------------------------------------------------------------------------
# 1. Collection Batch -> Journal Entry
# ---------------------------------------------------------------------------
def make_collection_je(batch):
	"""
	On Collection Batch submit, recognise income and create the
	Due-to-Conference liability in a single Journal Entry.

	Debit  : Cash in Hand                      total_amount
	Credit : Tithe Income                       total_tithe
	Credit : Conference Offering Income         total_conference_offering
	Credit : Local Offering Income              total_local_offering
	Debit  : Tithe Income                       total_tithe          (reclassify as liability)
	Debit  : Conference Offering Income         total_conference_offering
	Credit : Due to Conference (Liability)      total_remittance
	"""
	s = _get_settings()
	required = (
		"company",
		"cash_account",
		"tithe_income_account",
		"local_offering_income_account",
		"conference_offering_income_account",
		"conference_payable_account",
	)
	if not _acct_config_complete(s, *required):
		frappe.log_error(
			"Church Settings Accounting tab is incomplete — Collection Batch JE not created",
			"ERPNext Integration",
		)
		return None

	precision = frappe.get_precision("Journal Entry Account", "debit_in_account_currency")
	total_tithe = flt(batch.total_tithe, precision)
	total_conf_off = flt(batch.total_conference_offering, precision)
	total_local = flt(batch.total_local_offering, precision)
	total_amount = flt(batch.total_amount, precision)
	total_remittance = flt(total_tithe + total_conf_off, precision)

	cost_center = s.default_cost_center or None

	# department-specific income account and cost center (fall back to church-wide defaults)
	local_income_account = s.local_offering_income_account
	local_cost_center = cost_center
	if batch.department:
		dept_income, dept_cc = frappe.db.get_value(
			"Church Department", batch.department, ["income_account", "cost_center"]
		) or (None, None)
		if dept_income:
			local_income_account = dept_income
		if dept_cc:
			local_cost_center = dept_cc

	accounts = []

	# Step 1 - recognise cash received
	accounts.append({
		"account": s.cash_account,
		"debit_in_account_currency": total_amount,
		"cost_center": cost_center,
	})
	if total_tithe:
		accounts.append({
			"account": s.tithe_income_account,
			"credit_in_account_currency": total_tithe,
			"cost_center": cost_center,
		})
	if total_conf_off:
		accounts.append({
			"account": s.conference_offering_income_account,
			"credit_in_account_currency": total_conf_off,
			"cost_center": cost_center,
		})
	if total_local:
		accounts.append({
			"account": local_income_account,
			"credit_in_account_currency": total_local,
			"cost_center": local_cost_center,
		})

	# Step 2 - reclassify tithe + conference offering as a liability
	if total_remittance:
		if total_tithe:
			accounts.append({
				"account": s.tithe_income_account,
				"debit_in_account_currency": total_tithe,
				"cost_center": cost_center,
			})
		if total_conf_off:
			accounts.append({
				"account": s.conference_offering_income_account,
				"debit_in_account_currency": total_conf_off,
				"cost_center": cost_center,
			})
		accounts.append({
			"account": s.conference_payable_account,
			"credit_in_account_currency": total_remittance,
			"cost_center": cost_center,
		})

	je = frappe.get_doc({
		"doctype": "Journal Entry",
		"voucher_type": "Journal Entry",
		"posting_date": batch.collection_date or nowdate(),
		"company": s.company,
		"accounts": accounts,
		"user_remark": _(
			"Collection Batch {0} — {1} on {2}"
		).format(batch.name, batch.service_type, batch.collection_date),
	})
	je.insert(ignore_permissions=True)
	je.submit()
	return je.name


def cancel_collection_je(batch):
	_cancel_je(batch.journal_entry)
	frappe.db.set_value("Collection Batch", batch.name, "journal_entry", None, update_modified=False)


# ---------------------------------------------------------------------------
# 2. Remittance -> Journal Entry
# ---------------------------------------------------------------------------
def make_remittance_je(remittance):
	"""
	On Remittance submit, clear the Due-to-Conference liability.

	Debit  : Due to Conference (Liability)      total_remittance
	Credit : Bank Account                        total_remittance
	"""
	s = _get_settings()
	credit_account = remittance.payment_account or s.bank_account
	if not _acct_config_complete(s, "company", "conference_payable_account") or not credit_account:
		frappe.log_error(
			"Church Settings Accounting tab is incomplete — Remittance JE not created",
			"ERPNext Integration",
		)
		return None

	precision = frappe.get_precision("Journal Entry Account", "debit_in_account_currency")
	total = flt(remittance.total_remittance, precision)
	if not total:
		return None

	cost_center = s.default_cost_center or None

	je = frappe.get_doc({
		"doctype": "Journal Entry",
		"voucher_type": "Journal Entry",
		"posting_date": remittance.remittance_date or nowdate(),
		"company": s.company,
		"cheque_no": remittance.reference_no or remittance.name,
		"cheque_date": remittance.remittance_date or nowdate(),
		"accounts": [
			{
				"account": s.conference_payable_account,
				"debit_in_account_currency": total,
				"cost_center": cost_center,
			},
			{
				"account": credit_account,
				"credit_in_account_currency": total,
				"cost_center": cost_center,
			},
		],
		"user_remark": _("Remittance {0} to Conference — {1}").format(
			remittance.name, remittance.remittance_date
		),
	})
	je.insert(ignore_permissions=True)
	je.submit()
	return je.name


def cancel_remittance_je(remittance):
	_cancel_je(remittance.journal_entry)
	frappe.db.set_value("Remittance", remittance.name, "journal_entry", None, update_modified=False)


# ---------------------------------------------------------------------------
# 3. Expense Request -> Completed -> Journal Entry
# ---------------------------------------------------------------------------
def make_expense_je(expense_request):
	"""
	When an Expense Request transitions to Completed, record the payment.

	Debit  : Department Expense Account         total_amount
	Credit : Cash in Hand (or expense payable)  total_amount
	"""
	s = _get_settings()
	required = ("company", "cash_account")
	if not _acct_config_complete(s, *required):
		frappe.log_error(
			"Church Settings Accounting tab is incomplete — Expense JE not created",
			"ERPNext Integration",
		)
		return None

	expense_account = frappe.db.get_value(
		"Church Department", expense_request.department, "expense_account"
	)
	if not expense_account:
		frappe.log_error(
			f"Church Department {expense_request.department} has no expense_account — JE not created",
			"ERPNext Integration",
		)
		return None

	precision = frappe.get_precision("Journal Entry Account", "debit_in_account_currency")
	total = flt(expense_request.total_amount, precision)
	if not total:
		return None

	cost_center = s.default_cost_center or None

	je = frappe.get_doc({
		"doctype": "Journal Entry",
		"voucher_type": "Journal Entry",
		"posting_date": nowdate(),
		"company": s.company,
		"accounts": [
			{
				"account": expense_account,
				"debit_in_account_currency": total,
				"cost_center": cost_center,
			},
			{
				"account": s.cash_account,
				"credit_in_account_currency": total,
				"cost_center": cost_center,
			},
		],
		"user_remark": _("Expense {0} — {1} — {2}").format(
			expense_request.name,
			expense_request.department,
			expense_request.reason or "",
		),
	})
	je.insert(ignore_permissions=True)
	je.submit()
	return je.name


def cancel_expense_je(expense_request):
	_cancel_je(expense_request.journal_entry)
	frappe.db.set_value(
		"Expense Request", expense_request.name, "journal_entry", None, update_modified=False
	)
