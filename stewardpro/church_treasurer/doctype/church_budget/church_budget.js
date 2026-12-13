// Copyright (c) 2026, StewardPro and contributors
// For license information, please see license.txt

frappe.ui.form.on("Church Budget", {
	refresh(frm) {
		if (!frm.is_new()) {
			if (frm.doc.status === "Pending Elder Review") {
				frm.add_custom_button(__("Record Elder Decision"), () => {
					frm.call("stamp_elder_approval").then(() => frm.reload_doc());
				}, __("Actions"));
			}
			if (frm.doc.status === "Pending Treasurer Approval") {
				frm.add_custom_button(__("Record Treasurer Decision"), () => {
					frm.call("stamp_board_approval").then(() => frm.reload_doc());
				}, __("Actions"));
			}
		}
	},
});

frappe.ui.form.on("Church Budget Item", {
	quantity(frm, cdt, cdn) { recalc_amount(cdt, cdn); },
	unit_cost(frm, cdt, cdn) { recalc_amount(cdt, cdn); },
});

function recalc_amount(cdt, cdn) {
	const row = locals[cdt][cdn];
	const amount = flt(row.quantity || 1) * flt(row.unit_cost || 0);
	frappe.model.set_value(cdt, cdn, "amount", amount);
}
