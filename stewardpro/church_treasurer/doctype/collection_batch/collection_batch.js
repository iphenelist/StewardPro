frappe.ui.form.on("Collection Batch", {
	setup(frm) {
		frm.set_query("service_type", () => ({ filters: { is_active: 1 } }));
		frm.set_query("deposit_account", () => {
			const filters = { is_group: 0, account_type: ["in", ["Bank", "Cash"]] };
			if (frm.doc.company) filters.company = frm.doc.company;
			return { filters };
		});
	},
	service_type(frm) {
		frm.refresh_field("contributions");
	},
	refresh(frm) {
		if (frm.doc.journal_entry) {
			frm.add_custom_button(__("View Journal Entry"), () =>
				frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry)
			);
		}
	},
});
