frappe.ui.form.on("Collection Batch", {
	setup(frm) {
		frm.set_query("department", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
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
