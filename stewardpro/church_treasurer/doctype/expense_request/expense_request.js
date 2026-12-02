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
			frm.add_custom_button(__("Mark Completed"), () =>
				frappe.confirm(
					__("Mark this Expense Request as Completed?"),
					() => frm.call("mark_completed").then(() => frm.reload_doc())
				)
			);
		}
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
