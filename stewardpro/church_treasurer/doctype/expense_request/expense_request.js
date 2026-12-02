frappe.ui.form.on("Expense Request", {
	setup(frm) {
		frm.set_query("department", () => {
			if (frappe.user.has_role("System Manager")) {
				return { filters: { is_active: 1 } };
			}
			return { filters: { is_active: 1, manager_user: frappe.session.user } };
		});
	},
});

frappe.ui.form.on("Expense Request Item", {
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
