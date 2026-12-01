// Copyright (c) 2026, StewardPro and contributors
// For license information, please see license.txt

frappe.ui.form.on("Church Settings", {
	refresh(frm) {
		if (frm.doc.sms_enabled) {
			frm.add_custom_button(__("Send Test SMS"), () => {
				frappe.prompt(
					{
						fieldtype: "Data",
						fieldname: "mobile",
						label: __("Mobile Number (e.g. 255712345678)"),
						reqd: 1,
					},
					({ mobile }) => {
						frappe.call({
							method: "stewardpro.sms.send_test_sms",
							args: { mobile },
							callback(r) {
								if (!r.exc) {
									frappe.msgprint(r.message || __("Test SMS queued successfully."));
								}
							},
						});
					},
					__("Test SMS"),
					__("Send")
				);
			}, __("SMS"));
		}
	},
});
