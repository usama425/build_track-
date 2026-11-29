// Shared desk helpers for BuildTrack (loaded on every desk page through app_include_js).
frappe.provide("build_track");

build_track.STATUS_COLORS = {
	Planning: "gray",
	"In Progress": "blue",
	"On Hold": "orange",
	"Practical Completion": "purple",
	Closed: "green",
	Cancelled: "red",
	Draft: "gray",
	Approved: "green",
	Certified: "blue",
	Invoiced: "orange",
	Paid: "green",
	Active: "blue",
	Completed: "green",
	"On Hire": "blue",
	"Off-Hired": "gray",
	"Not Started": "gray",
	Pending: "gray",
	Achieved: "green",
	Delayed: "red",
};

build_track.indicator = function (status, field = "status") {
	return [__(status), build_track.STATUS_COLORS[status] || "gray", `${field},=,${status}`];
};

build_track.pill = function (text) {
	const color = build_track.STATUS_COLORS[text] || "gray";
	return `<span class="indicator-pill ${color}">${frappe.utils.escape_html(__(text || ""))}</span>`;
};

build_track.money = function (value) {
	return format_currency(value || 0);
};

build_track.percent = function (value, digits = 1) {
	return `${flt(value || 0, digits)}%`;
};

build_track.escape = function (value) {
	return frappe.utils.escape_html(value == null ? "" : String(value));
};

// Progress bar: solid = done, light marker = planned
build_track.progress_bar = function (done, planned) {
	const d = Math.max(0, Math.min(100, flt(done)));
	const p = planned == null ? null : Math.max(0, Math.min(100, flt(planned)));
	const marker = p == null ? "" : `<span class="bt-bar__plan" style="left: ${p}%" title="${__("Planned")} ${flt(p, 1)}%"></span>`;
	const late = p != null && d + 5 < p ? " bt-bar--late" : "";
	return `<div class="bt-bar${late}"><span class="bt-bar__done" style="width: ${d}%"></span>${marker}</div>`;
};

// Frappe Charts plots missing values as zero: carry the last value forward for future periods
build_track.forward_fill = function (values) {
	let last = 0;
	return values.map((v) => (v == null ? last : (last = v)));
};

build_track.render_s_curve = function (wrapper, curve, { show_cost = true, height = 260 } = {}) {
	$(wrapper).empty();
	if (!curve || !curve.rows || curve.rows.length < 2) {
		$(wrapper).html(`<div class="text-muted small">${__("Add BOQ items with planned dates to see the S-curve.")}</div>`);
		return null;
	}
	const series = (key) => build_track.forward_fill(curve.rows.map((r) => r[key]));
	const datasets = [
		{ name: __("Planned %"), values: series("planned") },
		{ name: __("Work Done %"), values: series("earned") },
		{ name: __("Certified %"), values: series("certified") },
	];
	const colors = ["#94a3b8", "#2563eb", "#16a34a"];
	if (show_cost) {
		datasets.push({ name: __("Cost % of Budget"), values: series("cost") });
		colors.push("#dc2626");
	}
	return new frappe.Chart(wrapper, {
		type: "line",
		height,
		data: { labels: curve.labels, datasets },
		colors,
		lineOptions: { hideDots: 1, regionFill: 0 },
		axisOptions: { xIsSeries: 1, xAxisMode: "tick", yAxisMode: "span" },
		tooltipOptions: { formatTooltipY: (v) => `${flt(v, 1)}%` },
	});
};

build_track.render_cost_types = function (wrapper, costs, height = 220) {
	$(wrapper).empty();
	if (!costs || !costs.cost_types) return null;
	const rows = costs.cost_types.filter((r) => r.budget || r.actual);
	if (!rows.length) {
		$(wrapper).html(`<div class="text-muted small">${__("No budget or costs yet.")}</div>`);
		return null;
	}
	return new frappe.Chart(wrapper, {
		type: "bar",
		height,
		data: {
			labels: rows.map((r) => __(r.cost_type)),
			datasets: [
				{ name: __("Budget"), values: rows.map((r) => r.budget) },
				{ name: __("Actual"), values: rows.map((r) => r.actual) },
			],
		},
		colors: ["#94a3b8", "#dc2626"],
		barOptions: { spaceRatio: 0.4 },
		tooltipOptions: { formatTooltipY: (v) => format_currency(v) },
	});
};

build_track.kpi = function (label, value, note, tone) {
	return `<div class="bt-kpi ${tone ? "bt-kpi--" + tone : ""}">
		<div class="bt-kpi__label">${build_track.escape(label)}</div>
		<div class="bt-kpi__value">${value}</div>
		${note ? `<div class="bt-kpi__note">${note}</div>` : ""}
	</div>`;
};

// Render when the element becomes visible (charts measure their container; hidden form tabs have no width)
build_track.when_visible = function (frm, $el, render, key = "btchart") {
	const event = `shown.bs.tab.${key}`;
	frm.$wrapper.off(`shown.${key}`);
	if ($el.is(":visible")) {
		render();
		return;
	}
	frm.$wrapper.on(event, () => {
		if ($el.is(":visible")) {
			frm.$wrapper.off(`shown.${key}`);
			setTimeout(render, 50);
		}
	});
};

// Instant pop-up for BuildTrack notifications (published by build_track.utils.notify)
$(document).on("app_ready", function () {
	if (!frappe.realtime || build_track._listening) return;
	build_track._listening = true;
	frappe.realtime.on("buildtrack_alert", (data) => {
		const link =
			data.doctype && data.name
				? ` <a href="/desk/${frappe.router.slug(data.doctype)}/${encodeURIComponent(data.name)}">${__("Open")}</a>`
				: "";
		frappe.show_alert({ message: frappe.utils.escape_html(data.subject) + link, indicator: "orange" }, 10);
	});
});
