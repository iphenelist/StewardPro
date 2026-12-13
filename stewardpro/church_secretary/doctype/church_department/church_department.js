// Copyright (c) 2026, StewardPro and contributors
// For license information, please see license.txt

frappe.ui.form.on("Church Department", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(__("Refresh Expenses"), () => {
			frm.call("refresh_expense_summary").then(() => {
				frm.reload_doc();
				frappe.show_alert({ message: __("Expense history updated"), indicator: "green" });
			});
		});

		frm.add_custom_button(__("Financial Health"), () => {
			show_financial_health(frm);
		});
		frm.change_custom_button_type(__("Financial Health"), null, "primary");
	},
});

function show_financial_health(frm) {
	frappe.call({
		method: "stewardpro.church_secretary.doctype.church_department.church_department.get_financial_health",
		args: { department: frm.doc.name },
		freeze: true,
		freeze_message: __("Loading financial data…"),
		callback(r) {
			if (!r.message) return;
			render_health_dialog(frm.doc.department_name, r.message);
		},
	});
}

function render_health_dialog(dept_name, data) {
	const budget = data.budget || 0;
	const expense = data.expense || 0;
	const income = data.income || 0;
	const remaining = budget - expense;
	const pct = budget ? Math.min(100, (expense / budget * 100)).toFixed(1) : 0;

	const color_expense = expense > budget ? "#e74c3c" : "#e67e22";
	const color_remaining = remaining >= 0 ? "#27ae60" : "#e74c3c";

	const bar_width = budget ? Math.min(100, (expense / budget * 100)) : 0;
	const bar_color = bar_width > 90 ? "#e74c3c" : bar_width > 70 ? "#e67e22" : "#27ae60";

	const dialog = new frappe.ui.Dialog({
		title: __("{0} — Financial Health {1}", [dept_name, new Date().getFullYear()]),
		size: "large",
	});

	const $body = dialog.$body;
	$body.css("padding", "16px");
	$body.html(`
		<div class="row text-center" style="margin-bottom:20px">
			<div class="col-sm-4">
				<div style="font-size:1.5em;font-weight:bold;color:#3498db">
					${fmt_currency(budget)}
				</div>
				<div class="text-muted small">${__("Approved Annual Budget")}</div>
			</div>
			<div class="col-sm-4">
				<div style="font-size:1.5em;font-weight:bold;color:${color_expense}">
					${fmt_currency(expense)}
				</div>
				<div class="text-muted small">${__("Expenses This Year")}</div>
			</div>
			<div class="col-sm-4">
				<div style="font-size:1.5em;font-weight:bold;color:${color_remaining}">
					${fmt_currency(remaining)}
				</div>
				<div class="text-muted small">${__("Budget Remaining")}</div>
			</div>
		</div>

		${income ? `
		<div class="row text-center" style="margin-bottom:16px">
			<div class="col-sm-4 col-sm-offset-4">
				<div style="font-size:1.2em;font-weight:bold;color:#8e44ad">
					${fmt_currency(income)}
				</div>
				<div class="text-muted small">${__("Dept. Offering Income YTD")}</div>
			</div>
		</div>
		` : ""}

		<div style="margin-bottom:12px">
			<div class="text-muted small" style="margin-bottom:4px">
				${__("Budget utilisation")} — ${pct}%
			</div>
			<div style="background:#eee;border-radius:4px;height:12px;overflow:hidden">
				<div style="width:${bar_width}%;background:${bar_color};height:100%;border-radius:4px;transition:width .4s"></div>
			</div>
		</div>

		<hr style="margin:16px 0">
		<div style="font-weight:bold;margin-bottom:8px">${__("Monthly Expenses")}</div>
		<div id="dept-health-chart" style="height:220px"></div>
	`);

	dialog.show();

	// Render chart after dialog is in DOM
	requestAnimationFrame(() => {
		const labels = data.monthly_labels || [];
		const values = data.monthly_expenses || [];
		if (!labels.length) return;

		try {
			new frappe.Chart($body.find("#dept-health-chart")[0], {
				type: "bar",
				data: { labels, datasets: [{ name: __("Expenses"), values }] },
				colors: [bar_color],
				height: 200,
				animate: true,
				barOptions: { spaceRatio: 0.3 },
			});
		} catch (e) {
			$body.find("#dept-health-chart").text(__("Chart not available"));
		}
	});
}

function fmt_currency(val) {
	return frappe.format(flt(val), { fieldtype: "Currency" });
}
