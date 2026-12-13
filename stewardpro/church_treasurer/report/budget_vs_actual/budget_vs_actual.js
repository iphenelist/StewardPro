// Copyright (c) 2026, StewardPro and contributors
// For license information, please see license.txt

frappe.query_reports["Budget vs Actual"] = {
	filters: [
		{
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Int",
			default: new Date().getFullYear(),
			reqd: 1,
		},
		{
			fieldname: "period",
			label: __("Period"),
			fieldtype: "Select",
			options: ["Year-to-Date", "Annual"],
			default: "Year-to-Date",
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Church Department",
		},
	],
};
