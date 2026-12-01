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

stewardpro.reports.filters = {
	"Department Budget vs Actual": ["department"],
	"Department Expenses and Projects": ["department"],
	"Department Roster": ["department"],
	"Member Giving Statement": ["member"],
	"Project Cost and Materials Usage": ["project"],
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

	(stewardpro.reports.filters[report_name] || []).forEach((fieldname) => {
		filters.push({
			fieldname,
			label: __(fieldname === "member" ? "Member ID" : fieldname),
			fieldtype: fieldname === "department" ? "Link" : "Data",
			options: fieldname === "department" ? "Church Department" : undefined,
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
		after_datatable_render: () => stewardpro.reports.render_charts(report_name),
	};
};

stewardpro.reports.render_charts = function (report_name) {
	const report = frappe.query_report;
	if (!report?.$report) return;

	const request = (report._stewardproChartRequest || 0) + 1;
	report._stewardproChartRequest = request;
	report._stewardproCharts?.forEach((chart) => chart.destroy());
	report._stewardproCharts = [];
	report.$report.find(".stewardpro-report-charts").remove();

	const host = $('<div class="stewardpro-report-charts"></div>');
	report.$report.prepend(host);
	frappe.call({
		method: "stewardpro.stewardpro.reporting.get_report_charts",
		args: { report_name, filters: report.get_filter_values() },
		callback: (response) => {
			if (report._stewardproChartRequest !== request) return;
			const charts = response.message || [];
			if (!charts.length) {
				host.remove();
				return;
			}

			charts.forEach((config, index) => {
				const card = $('<section class="stewardpro-report-chart-card"></section>');
				$("<h4></h4>").text(__(config.title)).appendTo(card);
				const target = $('<div class="stewardpro-report-chart"></div>').appendTo(card);
				host.append(card);
				report._stewardproCharts.push(
					frappe.ui.chart(target[0], {
						type: config.type,
						data: config.data,
						height: 250,
						colors: frappe.utils.get_chart_palette(),
					})
				);
			});
		},
		error: (error) => {
			if (report._stewardproChartRequest !== request) return;
			console.error(`Could not load charts for ${report_name}`, error);
			host.text(__("Unable to load report charts."));
		},
	});
};

[
	"Income Report",
	"Expense Report",
	"Member Contribution Report",
	"Remittance Report",
	"Financial Health Summary",
	"Collection Batch Summary",
	"Unremitted Liabilities",
	"Budget vs Actual",
	"Cash and Bank Position",
	"Project Cost and Materials Usage",
	"Membership Summary",
	"Member Directory Roster",
	"Department Roster",
	"Baptisms Transfers and Changes",
	"Inactive Members",
	"Department Budget vs Actual",
	"Department Expenses and Projects",
	"Member Giving Statement",
	"Giving Participation",
	"Collection Audit Trail",
].forEach((report_name) => {
	frappe.query_reports[report_name] = stewardpro.reports.make_settings(report_name);
});
