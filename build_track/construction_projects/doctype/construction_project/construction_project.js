// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

const TERM_FIELDS = [
	"retention_percent",
	"retention_limit_percent",
	"advance_recovery_percent",
	"recovery_start_percent",
	"full_recovery_percent",
	"payment_terms_days",
	"defects_liability_months",
];

const STATUS_ACTIONS = {
	Planning: [["Start Works", "In Progress"], ["Put On Hold", "On Hold"], ["Cancel Project", "Cancelled"]],
	"In Progress": [["Practical Completion", "Practical Completion"], ["Put On Hold", "On Hold"], ["Cancel Project", "Cancelled"]],
	"On Hold": [["Resume Works", "In Progress"], ["Cancel Project", "Cancelled"]],
	"Practical Completion": [["Close Project", "Closed"], ["Reopen Works", "In Progress"]],
};

frappe.ui.form.on("Construction Project", {
	setup(frm) {
		frm.set_query("cost_center", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
		frm.set_query("customer", () => ({ filters: { disabled: 0 } }));
	},

	onload(frm) {
		if (!frm.is_new()) return;
		frappe.db.get_doc("BuildTrack Settings").then((s) => {
			if (!frm.doc.company && s.company) frm.set_value("company", s.company);
			TERM_FIELDS.forEach((f) => {
				if (frm.doc[f] == null && s[f] != null) frm.set_value(f, s[f]);
			});
		});
	},

	refresh(frm) {
		if (frm.is_new()) return;
		add_status_buttons(frm);
		add_create_buttons(frm);
		frm.add_custom_button(__("BOQ"), () =>
			frappe.db.get_value("BOQ", { construction_project: frm.doc.name }, "name").then((r) => r.message && frappe.set_route("Form", "BOQ", r.message.name)), __("View")
		);
		frm.add_custom_button(__("Cockpit"), () => frappe.set_route("construction-cockpit", { project: frm.doc.name }), __("View"));
		frm.add_custom_button(__("S-Curve"), () => frappe.set_route("query-report", "Construction S-Curve", { construction_project: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Cost Variance"), () => frappe.set_route("query-report", "BOQ Cost Variance", { construction_project: frm.doc.name }), __("View"));
		if (frm.doc.project) {
			frm.add_custom_button(__("ERPNext Project"), () => frappe.set_route("Form", "Project", frm.doc.project), __("View"));
		}
		frm.add_custom_button(__("Refresh Figures"), () =>
			frm.call("refresh_figures").then(() => {
				frappe.show_alert({ message: __("Costs and progress refreshed"), indicator: "green" });
				frm.reload_doc();
			})
		);
		render_progress(frm);
	},
});

function add_status_buttons(frm) {
	(STATUS_ACTIONS[frm.doc.status] || []).forEach(([label, status]) => {
		frm.add_custom_button(__(label), () => change_status(frm, status), __("Status"));
	});
}

function change_status(frm, status) {
	const run = (date) =>
		frm.call("set_status", { status, date }).then(() => {
			frappe.show_alert({ message: __("Project is now {0}", [__(status)]), indicator: "green" });
			frm.reload_doc();
		});
	if (status === "Practical Completion" || status === "Closed") {
		frappe.prompt(
			[{ fieldname: "date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.get_today() }],
			(v) => run(v.date),
			__(status === "Closed" ? "Close Project" : "Practical Completion"),
			__("Confirm")
		);
	} else if (status === "Cancelled") {
		frappe.confirm(__("Cancel this construction project? Open documents stay as they are."), () => run());
	} else {
		run();
	}
}

function add_create_buttons(frm) {
	if (["Closed", "Cancelled"].includes(frm.doc.status)) return;
	const make = (doctype, values = {}) => frappe.new_doc(doctype, { construction_project: frm.doc.name, ...values });
	frm.add_custom_button(__("Site Daily Report"), () => make("Site Daily Report"), __("Create"));
	frm.add_custom_button(__("Payment Certificate"), () => make("Interim Payment Certificate"), __("Create"));
	frm.add_custom_button(__("Variation Order"), () => make("Variation Order"), __("Create"));
	frm.add_custom_button(__("Subcontract"), () => make("Subcontract"), __("Create"));
	frm.add_custom_button(__("Equipment Hire"), () => make("Equipment Hire"), __("Create"));
	frm.add_custom_button(__("Retention Release"), () => make("Retention Release"), __("Create"));
	if (flt(frm.doc.advance_amount) > 0) {
		frm.add_custom_button(__("Advance Receipt"), () =>
			frappe.new_doc("Payment Entry", {
				payment_type: "Receive",
				party_type: "Customer",
				party: frm.doc.customer,
				company: frm.doc.company,
				project: frm.doc.project,
				paid_amount: frm.doc.advance_amount,
				remarks: __("Advance payment for {0}", [frm.doc.project_title]),
			}),
			__("Create")
		);
	}
}

function render_progress(frm) {
	const $wrapper = frm.get_field("progress_html").$wrapper;
	const d = frm.doc;
	const behind = flt(d.planned_progress) - flt(d.physical_progress);
	$wrapper.html(`
		<div class="bt-kpis">
			${build_track.kpi(__("Work Done"), build_track.percent(d.physical_progress), __("planned {0}", [build_track.percent(d.planned_progress)]), behind > 5 ? "bad" : "good")}
			${build_track.kpi(__("Certified"), build_track.money(d.certified_to_date), __("of {0}", [build_track.money(d.revised_contract_value)]))}
			${build_track.kpi(__("Actual Cost"), build_track.money(d.actual_cost), __("budget {0}", [build_track.money(d.budget_cost)]))}
			${build_track.kpi(__("Forecast Margin"), build_track.money(d.forecast_margin), build_track.percent(d.forecast_margin_percent), flt(d.forecast_margin) < 0 ? "bad" : "good")}
			${build_track.kpi(__("CPI / SPI"), `${flt(d.cpi, 2) || "-"} / ${flt(d.spi, 2) || "-"}`, __("1.00 = on budget / on time"), flt(d.cpi) && flt(d.cpi) < 1 ? "bad" : "")}
		</div>
		<div class="bt-panel">
			<div class="bt-panel__head">${__("S-Curve")}
				<select class="bt-periodicity form-control input-xs"><option value="Monthly">${__("Monthly")}</option><option value="Weekly">${__("Weekly")}</option></select>
			</div>
			<div class="bt-s-curve"></div>
		</div>
		<div class="bt-panel-row">
			<div class="bt-panel"><div class="bt-panel__head">${__("Budget vs Actual by Cost Type")}</div><div class="bt-cost-types"></div><div class="bt-unallocated small text-muted"></div></div>
			<div class="bt-panel"><div class="bt-panel__head">${__("Progress by Bill")}</div><div class="bt-bills"></div></div>
		</div>`);

	const load_curve = (periodicity) =>
		frm.call("get_s_curve", { periodicity }).then((r) => {
			build_track.when_visible(frm, $wrapper, () => build_track.render_s_curve($wrapper.find(".bt-s-curve")[0], r.message), "btcurve");
		});
	$wrapper.find(".bt-periodicity").on("change", (e) => load_curve($(e.target).val()));
	load_curve("Monthly");

	frm.call("get_cost_overview").then((r) => {
		const costs = r.message || {};
		build_track.when_visible(frm, $wrapper, () => build_track.render_cost_types($wrapper.find(".bt-cost-types")[0], costs), "btcosts");
		if (flt(costs.unallocated)) {
			$wrapper.find(".bt-unallocated").text(__("Plus {0} of project costs not charged to a BOQ item (overheads, equipment hire, wages).", [build_track.money(costs.unallocated)]));
		}
		const bills = (costs.bills || [])
			.map(
				(b) => `<div class="bt-bill">
					<div class="bt-bill__name">${build_track.escape(b.bill_no)} · ${build_track.escape(b.title)}<span>${build_track.money(b.amount)}</span></div>
					${build_track.progress_bar(b.progress_percent)}
				</div>`
			)
			.join("");
		$wrapper.find(".bt-bills").html(bills || `<div class="text-muted small">${__("No BOQ bills yet.")}</div>`);
	});
}
