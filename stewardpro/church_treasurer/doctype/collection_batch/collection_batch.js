frappe.ui.form.on("Collection Batch", {
	setup(frm) {
		frm.set_query("service_type", () => ({ filters: { is_active: 1 } }));
	},
	service_type(frm) {
		frm.refresh_field("contributions");
	},
});
