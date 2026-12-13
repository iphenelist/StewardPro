import frappe
from frappe import _
from frappe.model.document import Document


class ChurchSettings(Document):
	def validate(self):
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

	conf_payable_acct, _n = _get_or_create("Due to Conference", church_liability_group, "Liability")
	exp_payable_acct, _n = _get_or_create("Church Expense Payable", church_liability_group, "Liability")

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

	abbr = frappe.db.get_value("Company", company, "abbr") or ""

	# Department Income group account
	dept_income_group, _n = _get_or_create("Department Income", church_income_group, "Income", is_group=1)
	if not frappe.db.get_value("Church Settings", "Church Settings", "department_income_group"):
		frappe.db.set_value("Church Settings", "Church Settings", "department_income_group", dept_income_group)

	# Cost center setup helpers
	def _get_or_create_cc(cc_name, parent_cc, is_group=0):
		full = f"{cc_name} - {abbr}" if abbr else cc_name
		if frappe.db.exists("Cost Center", full):
			return full, False
		doc = frappe.get_doc({
			"doctype": "Cost Center",
			"cost_center_name": cc_name,
			"parent_cost_center": parent_cc,
			"is_group": is_group,
			"company": company,
		})
		doc.insert(ignore_permissions=True)
		created.append(doc.name)
		return doc.name, True

	# Departments cost center group (sibling of default cost center's parent)
	default_cc = frappe.db.get_value("Church Settings", "Church Settings", "default_cost_center")
	cc_parent = frappe.db.get_value("Cost Center", default_cc, "parent_cost_center") if default_cc else None
	dept_cc_group = frappe.db.get_value("Church Settings", "Church Settings", "department_cost_center_group")
	if cc_parent and not dept_cc_group:
		dept_cc_group, _n = _get_or_create_cc("Departments", cc_parent, is_group=1)
		frappe.db.set_value("Church Settings", "Church Settings", "department_cost_center_group", dept_cc_group)

	departments = frappe.get_all(
		"Church Department",
		filters={"is_active": 1},
		fields=["name", "department_name", "expense_account", "income_account", "cost_center"],
	)
	dept_accounts_created = []
	for dept in departments:
		# expense account
		if not dept.expense_account:
			acct, _n = _get_or_create(f"{dept.department_name} Expenses", church_expense_group, "Expense", "Expense Account")
			frappe.db.set_value("Church Department", dept.name, "expense_account", acct, update_modified=False)
			dept_accounts_created.append(f"{dept.department_name} expense → {acct}")

		# income account
		if not dept.income_account:
			acct, _n = _get_or_create(f"{dept.department_name} Income", dept_income_group, "Income", "Income Account")
			frappe.db.set_value("Church Department", dept.name, "income_account", acct, update_modified=False)
			dept_accounts_created.append(f"{dept.department_name} income → {acct}")

		# cost center
		if not dept.cost_center and dept_cc_group:
			cc, _n = _get_or_create_cc(dept.department_name, dept_cc_group)
			frappe.db.set_value("Church Department", dept.name, "cost_center", cc, update_modified=False)
			dept_accounts_created.append(f"{dept.department_name} cost center → {cc}")

	lines = []
	if created:
		lines.append(_("<b>Accounts / cost centers created ({0}):</b>").format(len(created)))
		lines += [f"&nbsp;&nbsp;• {a}" for a in created]
	else:
		lines.append(_("All accounts and cost centers already existed."))

	if dept_accounts_created:
		lines.append(_("<br><b>Department records updated:</b>"))
		lines += [f"&nbsp;&nbsp;• {d}" for d in dept_accounts_created]
	else:
		lines.append(_("<br>All department accounts and cost centers were already set."))

	frappe.msgprint("<br>".join(lines), title=_("Account Setup Complete"), indicator="green")
	return {"created": created, "departments": dept_accounts_created}
