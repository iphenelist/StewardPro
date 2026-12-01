frappe.ui.form.on("Remittance", {
	setup(frm) {
		frm.set_query("payment_account", () => {
			const filters = { is_group: 0, account_type: ["in", ["Bank", "Cash"]] };
			if (frm.doc.company) filters.company = frm.doc.company;
			return { filters };
		});
	},
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Get Unremitted Batches"), () => {
				frm.call("fetch_batches").then(() => frm.refresh());
			});
		}
		if (frm.doc.journal_entry) {
			frm.add_custom_button(__("View Journal Entry"), () =>
				frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry)
			);
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Print Conference Report"), () => {
				const params = new URLSearchParams({
					doctype: frm.doctype,
					name: frm.doc.name,
					format: "Conference Remittance",
					no_letterhead: "0",
				});
				window.open(frappe.urllib.get_full_url(`/printview?${params}`), "_blank");
			});
		}
	},
});
