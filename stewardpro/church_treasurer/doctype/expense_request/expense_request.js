function decide(frm, method, approved) {
	const finish = (comments = "") =>
		frm.call(method, { approved: approved ? 1 : 0, comments }).then(() => frm.reload_doc());

	if (approved) {
		frappe.confirm(__("Approve this Expense Request?"), () => finish());
		return;
	}

	frappe.prompt(
		{
			fieldname: "comments",
			fieldtype: "Small Text",
			label: __("Reason for rejection"),
			reqd: 1,
		},
		(values) => finish(values.comments)
	);
}

frappe.ui.form.on("Expense Request", {
	setup(frm) {
		if (frm.is_new() && !frm.doc.company) {
			frappe.db.get_single_value("Church Settings", "church_name").then((company) => {
				if (company && frm.is_new()) frm.set_value("company", company);
			});
		}
		frm.set_query("department", () => ({ filters: { is_active: 1 } }));
		frm.set_query("project", () => ({
			filters: { company: frm.doc.company, status: "Open" },
		}));
		frm.set_query("supplier", () => ({ filters: { disabled: 0 } }));
		frm.set_query("source_warehouse", "items", () => ({
			filters: { company: frm.doc.company, is_group: 0, disabled: 0 },
		}));
		frm.set_query("expense_account", "items", () => ({
			filters: { company: frm.doc.company, root_type: "Expense", is_group: 0, disabled: 0 },
		}));
	},
	refresh(frm) {
		if (frm.is_new()) return;

		if (
			frm.doc.status === "Draft" &&
			(frappe.user.has_role("Church Department Manager") || frappe.user.has_role("System Manager"))
		) {
			frm.add_custom_button(__("Submit for Approval"), () => {
				frm.save().then(() =>
					frm.call("submit_for_approval").then(() => frm.reload_doc())
				);
			});
		}

		if (
			frm.doc.status === "Pending Board Approval" &&
			(frappe.user.has_role("Church Board") || frappe.user.has_role("System Manager"))
		) {
			frm.add_custom_button(__("Approve"), () => decide(frm, "board_decision", true));
			frm.add_custom_button(__("Reject"), () => decide(frm, "board_decision", false));
		}

		if (
			frm.doc.status === "Pending Treasurer Approval" &&
			(frappe.user.has_role("Church Treasurer") || frappe.user.has_role("System Manager"))
		) {
			frm.add_custom_button(__("Approve"), () => decide(frm, "treasurer_decision", true));
			frm.add_custom_button(__("Reject"), () => decide(frm, "treasurer_decision", false));
		}

		if (
			frm.doc.status === "Approved" &&
			(frappe.user.has_role("Church Treasurer") || frappe.user.has_role("System Manager"))
		) {
			frm.add_custom_button(__("Create ERPNext Transactions"), () =>
				frappe.confirm(
					__("Create the required Stock Entry and/or Purchase Invoice and Payment Entry?"),
					() => frm.call("create_erpnext_transactions").then(() => frm.reload_doc())
				)
			);
		}

		[
			["Stock Entry", frm.doc.stock_entry],
			["Purchase Invoice", frm.doc.purchase_invoice],
			["Payment Entry", frm.doc.payment_entry],
		].forEach(([doctype, name]) => {
			if (name) {
				frm.add_custom_button(__(`View ${doctype}`), () => frappe.set_route("Form", doctype, name));
			}
		});
	},
	department(frm) {
		if (!frm.doc.department) {
			frm.set_value("cost_center", null);
			return;
		}
		frappe.db.get_value("Church Department", frm.doc.department, "cost_center").then(({ message }) => {
			if (!message) return;
			frm.set_value("cost_center", message.cost_center);
			(frm.doc.items || []).forEach((row) => {
				frappe.model.set_value(row.doctype, row.name, "cost_center", message.cost_center);
			});
		});
	},
	project(frm) {
		(frm.doc.items || []).forEach((row) => {
			frappe.model.set_value(row.doctype, row.name, "project", frm.doc.project);
		});
	},
});

frappe.ui.form.on("Expense Request Item", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db
			.get_value("Item", row.item_code, ["is_stock_item", "stock_uom", "item_name"])
			.then(({ message }) => {
				if (!message) return;
				frappe.model.set_value(cdt, cdn, {
					is_stock_item: message.is_stock_item,
					uom: message.stock_uom,
					description: message.item_name,
				});
			});
	},
	qty(frm, cdt, cdn) {
		update_amount(frm, cdt, cdn);
	},
	rate(frm, cdt, cdn) {
		update_amount(frm, cdt, cdn);
	},
});

function update_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
}
