frappe.ui.form.on("Collection Contribution", {
	tithe_amount(frm, cdt, cdn) {
		recalc_amount(cdt, cdn);
	},
	offering_amount(frm, cdt, cdn) {
		recalc_amount(cdt, cdn);
	},
});

function recalc_amount(cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", (row.tithe_amount || 0) + (row.offering_amount || 0));
}

frappe.ui.form.on("Collection Batch", {
	setup(frm) {
		frm.set_query("department", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
		// clear stale JE / remittance links carried over from the cancelled original
		if (frm.is_new() && frm.doc.amended_from) {
			if (frm.doc.journal_entry) frm.set_value("journal_entry", null);
			if (frm.doc.remittance) frm.set_value("remittance", null);
		}
		toggle_tithe_columns(frm);
	},
	service_type(frm) {
		toggle_tithe_columns(frm);
		frm.refresh_field("contributions");
	},
});

function toggle_tithe_columns(frm) {
	const is_sabbath = frm.doc.service_type === "Sabbath Service";
	frm.fields_dict.contributions.grid.toggle_display("tithe_amount", is_sabbath);
	frm.fields_dict.contributions.grid.toggle_display("offering_amount", is_sabbath);
	frm.fields_dict.contributions.grid.toggle_display("amount", !is_sabbath);
	frm.refresh_field("contributions");
}
