frappe.provide("stewardpro.reports");
frappe.query_reports = frappe.query_reports || {};

stewardpro.reports.periods = [
	"Custom Range",
	"Weekly",
	"Monthly",
	"Bi-Monthly",
	"Quarterly",
	"Half-Yearly",
	"Annually",
];

// Extra filter fields beyond period/from_date/to_date for each report.
// Each entry is an array of filter descriptor objects.
stewardpro.reports.extra_filters = {
	"Budget vs Actual": [
		{ fieldname: "department", label: "Department", fieldtype: "Link", options: "Church Department" },
	],
	"Member Contribution Report": [
		{ fieldname: "member", label: "Member", fieldtype: "Link", options: "Church Member" },
	],
	"Department Expenses and Projects": [
		{ fieldname: "department", label: "Department", fieldtype: "Link", options: "Church Department" },
		{ fieldname: "project", label: "Project", fieldtype: "Data" },
	],
	"Collection Batch Summary": [
		{
			fieldname: "view",
			label: "View",
			fieldtype: "Select",
			options: ["All Batches Summary", "Unremitted Only"],
			default: "All Batches Summary",
		},
	],
	"Member Directory Roster": [
		{
			fieldname: "view",
			label: "View",
			fieldtype: "Select",
			options: ["Contact List", "By Department"],
			default: "Contact List",
		},
		{ fieldname: "department", label: "Department", fieldtype: "Link", options: "Church Department" },
	],
};

stewardpro.reports.week_start_day = "Sunday";

stewardpro.reports.get_range = function (period, anchor) {
	const to_date = moment(anchor || frappe.datetime.get_today());
	const start = to_date.clone();
	const day = { Monday: 1, Sunday: 0, Saturday: 6 }[stewardpro.reports.week_start_day] ?? 0;

	switch (period) {
		case "Weekly":
			start.subtract((start.day() - day + 7) % 7, "days");
			break;
		case "Monthly":
			start.startOf("month");
			break;
		case "Bi-Monthly":
			start.month(Math.floor(start.month() / 2) * 2).startOf("month");
			break;
		case "Quarterly":
			start.month(Math.floor(start.month() / 3) * 3).startOf("month");
			break;
		case "Half-Yearly":
			start.month(start.month() < 6 ? 0 : 6).startOf("month");
			break;
		case "Annually":
			start.startOf("year");
			break;
		default:
			start.date(1).startOf("day");
	}

	return {
		from_date: start.format("YYYY-MM-DD"),
		to_date: to_date.format("YYYY-MM-DD"),
	};
};

stewardpro.reports.apply_period = function (report, period) {
	if (period === "Custom Range") {
		report.refresh();
		return;
	}
	const range = stewardpro.reports.get_range(period, report.get_filter_value("to_date"));
	report.set_filter_value(range);
	report.refresh();
};

stewardpro.reports.set_custom_range = function (report) {
	report.set_filter_value("period", "Custom Range");
	report.refresh();
};

stewardpro.reports.make_settings = function (report_name) {
	const filters = [
		{
			fieldname: "period",
			label: __("Period"),
			fieldtype: "Select",
			options: stewardpro.reports.periods,
			default: "Monthly",
			on_change: (report) =>
				stewardpro.reports.apply_period(report, report.get_filter_value("period")),
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: "Today",
			on_change: stewardpro.reports.set_custom_range,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: "Today",
			on_change: (report) => {
				if (report.get_filter_value("period") === "Custom Range") {
					report.refresh();
				} else {
					const range = stewardpro.reports.get_range(
						report.get_filter_value("period"),
						report.get_filter_value("to_date")
					);
					report.set_filter_value({ from_date: range.from_date });
					report.refresh();
				}
			},
		},
	];

	(stewardpro.reports.extra_filters[report_name] || []).forEach((descriptor) => {
		filters.push({
			fieldname: descriptor.fieldname,
			label: __(descriptor.label || descriptor.fieldname),
			fieldtype: descriptor.fieldtype || "Data",
			options: descriptor.options,
			default: descriptor.default,
		});
	});

	return {
		filters,
		onload: async (report) => {
			try {
				const settings = await frappe.call({
					method: "stewardpro.stewardpro.reporting.get_report_settings",
					args: { report_name },
				});
				stewardpro.reports.week_start_day =
					settings.message?.week_start_day || "Sunday";
				const range = stewardpro.reports.get_range(
					report.get_filter_value("period") || "Monthly",
					report.get_filter_value("to_date")
				);
				report.set_filter_value(range);
				report.refresh();
			} catch (error) {
				console.error("Could not load StewardPro report period settings", error);
				frappe.msgprint(__("Could not load the church reporting settings."));
			}
		},
	};
};

// Church Secretary reports
[
	"Membership Summary",
	"Member Directory Roster",
	"Baptisms Transfers and Changes",
	"Inactive Members",
	"Giving Participation",
	"Collection Audit Trail",
	// Church Treasurer reports
	"Income and Expense Report",
	"Financial Health Summary",
	"Member Contribution Report",
	"Remittance Report",
	"Cash and Bank Position",
	"Collection Batch Summary",
	"Budget vs Actual",
	"Department Expenses and Projects",
].forEach((report_name) => {
	frappe.query_reports[report_name] = stewardpro.reports.make_settings(report_name);
});
