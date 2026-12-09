import frappe
from frappe import _
from frappe.model.document import Document


class ChurchSettings(Document):
	def validate(self):
		if self.company:
			self.church_name = self.company
		if self.remittance_day and not (1 <= int(self.remittance_day) <= 28):
			frappe.throw(_("Remittance Day must be between 1 and 28"))
		if self.sms_template and len(self.sms_template) > 160:
			frappe.throw(
				_("SMS Template must not exceed 160 characters (currently {0})").format(
					len(self.sms_template)
				)
			)


@frappe.whitelist()
def auto_create_accounts(company):
	if not company:
		frappe.throw(_("Set the Company on the Accounting tab first"))

	created = []

	def _get_root(root_type):
		return frappe.db.get_value(
			"Account",
			{"root_type": root_type, "is_group": 1, "company": company},
			"name",
			order_by="lft asc",
		)

	def _get_or_create(account_name, parent, root_type, account_type="", is_group=0):
		existing = frappe.db.get_value(
			"Account", {"account_name": account_name, "company": company}, "name"
		)
		if existing:
			return existing, False
		doc = frappe.get_doc({
			"doctype": "Account",
			"account_name": account_name,
			"parent_account": parent,
			"root_type": root_type,
			"account_type": account_type,
			"company": company,
			"is_group": is_group,
		})
		doc.insert(ignore_permissions=True)
		created.append(doc.name)
		return doc.name, True

	income_root = _get_root("Income")
	liability_root = _get_root("Liability")
	expense_root = _get_root("Expense")

	if not income_root or not liability_root or not expense_root:
		frappe.throw(
			_("Could not find root accounts for company {0}. "
			  "Make sure the Chart of Accounts is set up.").format(company)
		)

	direct_income = frappe.db.get_value(
		"Account",
		{"account_name": ["like", "%Direct Income%"], "company": company, "is_group": 1},
		"name",
	) or income_root

	current_liabilities = frappe.db.get_value(
		"Account",
		{"account_name": ["like", "%Current Liabilities%"], "company": company, "is_group": 1},
		"name",
	) or liability_root

	direct_expenses = frappe.db.get_value(
		"Account",
		{"account_name": ["like", "%Indirect Expenses%"], "company": company, "is_group": 1},
		"name",
	) or frappe.db.get_value(
		"Account",
		{"account_name": ["like", "%Direct Expenses%"], "company": company, "is_group": 1},
		"name",
	) or expense_root

	church_income_group, _n = _get_or_create("Church Income", direct_income, "Income", is_group=1)
	church_liability_group, _n = _get_or_create("Church Liabilities", current_liabilities, "Liability", is_group=1)
	church_expense_group, _n = _get_or_create("Church Expenses", direct_expenses, "Expense", is_group=1)

	tithe_acct, _n = _get_or_create("Tithe Income", church_income_group, "Income", "Income Account")
	local_off_acct, _n = _get_or_create("Local Offering Income", church_income_group, "Income", "Income Account")
	conf_off_acct, _n = _get_or_create("Conference Offering Income", church_income_group, "Income", "Income Account")

	conf_payable_acct, _n = _get_or_create("Due to Conference", church_liability_group, "Liability", "Payable")
	exp_payable_acct, _n = _get_or_create("Church Expense Payable", church_liability_group, "Liability", "Payable")

	updates = {
		"tithe_income_account": tithe_acct,
		"local_offering_income_account": local_off_acct,
		"conference_offering_income_account": conf_off_acct,
		"conference_payable_account": conf_payable_acct,
		"expense_payable_account": exp_payable_acct,
	}
	for field, value in updates.items():
		if not frappe.db.get_value("Church Settings", "Church Settings", field):
			frappe.db.set_value("Church Settings", "Church Settings", field, value)

	departments = frappe.get_all(
		"Church Department",
		filters={"is_active": 1},
		fields=["name", "department_name", "expense_account"],
	)
	dept_accounts_created = []
	for dept in departments:
		if dept.expense_account:
			continue
		acct_name = f"{dept.department_name} Expenses"
		acct, _n = _get_or_create(acct_name, church_expense_group, "Expense", "Expense Account")
		frappe.db.set_value("Church Department", dept.name, "expense_account", acct, update_modified=False)
		dept_accounts_created.append(f"{dept.department_name} -> {acct}")

	lines = []
	if created:
		lines.append(_("<b>Accounts created ({0}):</b>").format(len(created)))
		lines += [f"&nbsp;&nbsp;• {a}" for a in created]
	else:
		lines.append(_("All income and liability accounts already existed."))

	if dept_accounts_created:
		lines.append(_("<br><b>Department expense accounts linked:</b>"))
		lines += [f"&nbsp;&nbsp;• {d}" for d in dept_accounts_created]
	else:
		lines.append(_("<br>All department expense accounts were already set."))

	frappe.msgprint("<br>".join(lines), title=_("Account Setup Complete"), indicator="green")
	return {"created": created, "departments": dept_accounts_created}
