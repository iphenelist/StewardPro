// Copyright (c) 2026, StewardPro and contributors
// For license information, please see license.txt

frappe.ui.form.on("Church Settings", {
	company(frm) {
		if (frm.doc.company) {
			frm.set_value("church_name", frm.doc.company);
		}
	},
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

		// Accounting tab — always visible so treasurer can click before saving
		frm.add_custom_button(__("Auto-Create Accounts"), () => {
			if (!frm.doc.company) {
				frappe.msgprint({
					message: __("Please set the <b>Company</b> field on the Accounting tab and save first."),
					indicator: "orange",
				});
				return;
			}
			frappe.confirm(
				__(
					"This will create all required income, liability and department " +
					"expense accounts in ERPNext under company <b>{0}</b> " +
					"and fill the Accounting tab fields automatically.<br><br>" +
					"Existing accounts and already-mapped fields will not be changed. Continue?",
					[frm.doc.company]
				),
				() => {
					frappe.show_alert({ message: __("Creating accounts…"), indicator: "blue" });
					frappe.call({
						method: "stewardpro.church_treasurer.doctype.church_settings.church_settings.auto_create_accounts",
						args: { company: frm.doc.company },
						callback(r) {
							if (!r.exc) {
								frm.reload_doc();
							}
						},
					});
				}
			);
		}, __("Accounting"));
	},
});
