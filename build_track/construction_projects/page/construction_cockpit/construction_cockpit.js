// Construction Cockpit: one screen per project with progress against plan (S-curve), money (contract, certified,
// cost, forecast margin, earned value), cost by type, attention items, site activity and the latest photos.
frappe.pages["construction-cockpit"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Construction Cockpit"), single_column: true });
	wrapper.cockpit = new build_track.Cockpit(page);
};

frappe.pages["construction-cockpit"].on_page_show = function (wrapper) {
	const project = frappe.route_options && frappe.route_options.project;
	frappe.route_options = null;
	wrapper.cockpit && wrapper.cockpit.show(project);
};

frappe.provide("build_track");

build_track.Cockpit = class Cockpit {
	constructor(page) {
		this.page = page;
		this.project_field = page.add_field({
			fieldname: "project",
			label: __("Construction Project"),
			fieldtype: "Link",
			options: "Construction Project",
			get_query: () => ({ filters: { status: ["!=", "Cancelled"] } }),
			change: () => this.refresh(),
		});
		page.set_primary_action(__("Refresh Figures"), () => this.refresh(true), "refresh");
		page.add_inner_button(__("Open Project"), () => this.project() && frappe.set_route("Form", "Construction Project", this.project()));
		page.add_inner_button(__("New Site Report"), () =>
			this.project() && frappe.new_doc("Site Daily Report", { construction_project: this.project() })
		);
		this.$body = $(`<div class="bt-cockpit">
			<div class="bt-cockpit__empty text-muted">${__("Choose a construction project.")}</div>
			<div class="bt-cockpit__content hide">
				<div class="bt-cockpit__title"></div>
				<div class="bt-kpis"></div>
				<div class="bt-panel-row">
					<div class="bt-panel bt-panel--wide"><div class="bt-panel__head">${__("S-Curve (cumulative %)")}</div><div class="bt-cockpit__curve"></div></div>
					<div class="bt-panel"><div class="bt-panel__head">${__("Needs Attention")}</div><div class="bt-cockpit__alerts"></div></div>
				</div>
				<div class="bt-panel-row">
					<div class="bt-panel"><div class="bt-panel__head">${__("Budget vs Actual by Cost Type")}</div><div class="bt-cockpit__costs"></div></div>
					<div class="bt-panel"><div class="bt-panel__head">${__("Progress by Bill")}</div><div class="bt-cockpit__bills"></div></div>
				</div>
				<div class="bt-panel-row">
					<div class="bt-panel"><div class="bt-panel__head">${__("Recent Site Reports")}</div><div class="bt-cockpit__reports"></div></div>
					<div class="bt-panel"><div class="bt-panel__head">${__("Equipment on Hire")}</div><div class="bt-cockpit__equipment"></div></div>
				</div>
				<div class="bt-panel"><div class="bt-panel__head">${__("Latest Site Photos")}</div><div class="bt-cockpit__photos"></div></div>
			</div>
		</div>`).appendTo(page.main);
	}

	project() {
		return this.project_field.get_value();
	}

	show(project) {
		if (project && project !== this.project()) {
			this.project_field.set_value(project);
			return;
		}
		if (!this.project()) {
			frappe.db.get_list("Construction Project", { filters: { status: "In Progress" }, limit: 1, order_by: "modified desc" }).then((rows) => {
				if (rows.length) this.project_field.set_value(rows[0].name);
			});
			return;
		}
		this.refresh();
	}

	refresh(refresh_costs = false) {
		const project = this.project();
		this.$body.find(".bt-cockpit__empty").toggleClass("hide", !!project);
		this.$body.find(".bt-cockpit__content").toggleClass("hide", !project);
		if (!project) return;
		const load = () =>
			frappe.xcall("build_track.api.get_cockpit_data", { construction_project: project }).then((data) => this.render(data));
		if (refresh_costs) {
			frappe.dom.freeze(__("Refreshing costs and progress..."));
			frappe
				.xcall("build_track.api.refresh_project", { construction_project: project })
				.then(load)
				.finally(() => frappe.dom.unfreeze());
		} else {
			load();
		}
	}

	render(data) {
		const p = data.project;
		const e = build_track.escape;
		this.$body.find(".bt-cockpit__title").html(
			`<h4>${e(p.project_title)} ${build_track.pill(p.status)}</h4>
			<div class="text-muted small">${e(p.customer_name)} · ${__("Completion")} ${p.revised_end_date ? frappe.datetime.str_to_user(p.revised_end_date) : "-"}
			${p.last_refreshed ? " · " + __("Figures as of {0}", [frappe.datetime.str_to_user(p.last_refreshed)]) : ""}</div>`
		);
		const behind = flt(p.planned_progress) - flt(p.physical_progress);
		this.$body.find(".bt-kpis").html(
			[
				build_track.kpi(__("Work Done"), build_track.percent(p.physical_progress), build_track.progress_bar(p.physical_progress, p.planned_progress), behind > 5 ? "bad" : "good"),
				build_track.kpi(__("Contract Value"), build_track.money(p.revised_contract_value), __("variations {0}", [build_track.money(p.variations_value)])),
				build_track.kpi(__("Certified"), build_track.money(p.certified_to_date), __("received {0}", [build_track.money(p.payments_received)])),
				build_track.kpi(__("Actual Cost"), build_track.money(p.actual_cost), __("committed {0}", [build_track.money(p.committed_cost)])),
				build_track.kpi(__("Forecast Margin"), build_track.money(p.forecast_margin), build_track.percent(p.forecast_margin_percent), flt(p.forecast_margin) < 0 ? "bad" : "good"),
				build_track.kpi(__("CPI"), flt(p.cpi, 2) || "-", __("earned {0}", [build_track.money(p.earned_value)]), flt(p.cpi) && flt(p.cpi) < 1 ? "bad" : ""),
				build_track.kpi(__("SPI"), flt(p.spi, 2) || "-", __("1.00 = on schedule"), flt(p.spi) && flt(p.spi) < 0.95 ? "bad" : ""),
				build_track.kpi(__("Retention Held"), build_track.money(p.retention_held), __("outstanding {0}", [build_track.money(p.outstanding_receivable)])),
			].join("")
		);
		build_track.render_s_curve(this.$body.find(".bt-cockpit__curve")[0], data.s_curve, { height: 280 });
		build_track.render_cost_types(this.$body.find(".bt-cockpit__costs")[0], data.costs);

		const alerts = data.alerts || [];
		this.$body.find(".bt-cockpit__alerts").html(
			alerts.length
				? alerts.map((a) => `<div class="bt-alert"><span class="indicator ${a.level}"></span>${e(a.text)}</div>`).join("")
				: `<div class="text-muted small">${__("Nothing needs attention.")}</div>`
		);
		const bills = (data.costs && data.costs.bills) || [];
		this.$body.find(".bt-cockpit__bills").html(
			bills.length
				? bills.map((b) => `<div class="bt-bill"><div class="bt-bill__name">${e(b.bill_no)} · ${e(b.title)}<span>${build_track.money(b.amount)}</span></div>${build_track.progress_bar(b.progress_percent)}</div>`).join("")
				: `<div class="text-muted small">${__("No BOQ yet.")}</div>`
		);
		this.$body.find(".bt-cockpit__reports").html(
			(data.reports || []).length
				? `<table class="table table-sm"><thead><tr><th>${__("Date")}</th><th>${__("Weather")}</th><th class="text-right">${__("People")}</th><th class="text-right">${__("Work Done")}</th></tr></thead><tbody>${data.reports
						.map(
							(r) => `<tr><td><a href="/desk/site-daily-report/${encodeURIComponent(r.name)}">${frappe.datetime.str_to_user(r.report_date)}</a>${cint(r.incidents) ? ` <span class="indicator-pill red">${__("Incident")}</span>` : ""}</td>
								<td>${e(__(r.weather || ""))}</td><td class="text-right">${cint(r.total_headcount)}</td><td class="text-right">${build_track.money(r.value_of_work_done)}</td></tr>`
						)
						.join("")}</tbody></table>`
				: `<div class="text-muted small">${__("No submitted site reports yet.")}</div>`
		);
		this.$body.find(".bt-cockpit__equipment").html(
			(data.equipment || []).length
				? data.equipment
						.map(
							(q) => `<div class="bt-bill"><div class="bt-bill__name"><a href="/desk/equipment-hire/${encodeURIComponent(q.name)}">${e(q.equipment_name)}</a>
								<span>${e(q.supplier_name || __("Own fleet"))}</span></div>${build_track.progress_bar(q.utilisation_percent)}</div>`
						)
						.join("")
				: `<div class="text-muted small">${__("No equipment on hire.")}</div>`
		);
		this.$body.find(".bt-cockpit__photos").html(
			(data.photos || []).length
				? `<div class="bt-gallery">${data.photos
						.map(
							(ph) => `<a class="bt-gallery__item" href="/desk/site-daily-report/${encodeURIComponent(ph.report)}">
								<img src="${encodeURI(ph.photo)}" loading="lazy" alt="${e(ph.caption)}">
								<span>${frappe.datetime.str_to_user(ph.report_date)}${ph.caption ? " · " + e(ph.caption) : ""}</span></a>`
						)
						.join("")}</div>`
				: `<div class="text-muted small">${__("No photos yet.")}</div>`
		);
	}
};
