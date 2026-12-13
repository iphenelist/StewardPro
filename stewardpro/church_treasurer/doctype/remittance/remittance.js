frappe.ui.form.on("Remittance", {
	refresh(frm) {
		frm.set_query("collection_batch", "batches", () => ({
			filters: { docstatus: 1 },
		}));

		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Get Unremitted Batches"), () => {
				frm.call("fetch_batches").then(() => frm.refresh());
			});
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
