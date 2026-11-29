// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Site Daily Report", {
	setup(frm) {
		frm.set_query("construction_project", () => ({ filters: { status: ["not in", ["Closed", "Cancelled"]] } }));
		frm.set_query("boq_item", "progress", () => ({ filters: { construction_project: frm.doc.construction_project } }));
		frm.set_query("boq_item", "photos", () => ({ filters: { construction_project: frm.doc.construction_project } }));
		frm.set_query("equipment_hire", "equipment", () => ({
			filters: { construction_project: frm.doc.construction_project, docstatus: 1, status: "On Hire" },
		}));
		frm.set_query("subcontract", "labour", () => ({
			filters: { construction_project: frm.doc.construction_project, docstatus: 1 },
		}));
		frm.set_query("trade", "labour", () => ({ filters: { is_active: 1 } }));
	},

	refresh(frm) {
		render_gallery(frm);
		if (frm.doc.docstatus === 0 && frm.doc.construction_project) {
			frm.add_custom_button(__("Copy Labour and Equipment from Last Report"), () => copy_previous(frm), __("Tools"));
			frm.add_custom_button(__("Add Attached Photos"), () => add_attached_photos(frm), __("Tools"));
		}
		if (frm.doc.construction_project && !frm.is_new()) {
			frm.add_custom_button(__("Construction Project"), () =>
				frappe.set_route("Form", "Construction Project", frm.doc.construction_project), __("View")
			);
		}
	},

	photos_add: render_gallery,
	photos_remove: render_gallery,
	labour_remove: labour_totals,
});

frappe.ui.form.on("Site Daily Labour", {
	headcount: labour_totals,
	hours: labour_totals,
	overtime_hours: labour_totals,
	hourly_rate: labour_totals,
	workforce(frm, cdt, cdn) {
		if (locals[cdt][cdn].workforce !== "Subcontractor") frappe.model.set_value(cdt, cdn, "subcontract", null);
	},
});

frappe.ui.form.on("Site Daily Progress", {
	qty_done(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(flt(row.qty_done) * flt(row.rate), 2));
	},
});

frappe.ui.form.on("Site Daily Photo", {
	photo: render_gallery,
	caption: render_gallery,
});

function labour_totals(frm) {
	let headcount = 0;
	let man_hours = 0;
	(frm.doc.labour || []).forEach((r) => {
		headcount += cint(r.headcount);
		r.man_hours = flt(cint(r.headcount) * (flt(r.hours) + flt(r.overtime_hours)), 2);
		man_hours += r.man_hours;
	});
	frm.refresh_field("labour");
	frm.set_value({ total_headcount: headcount, total_man_hours: flt(man_hours, 2) });
}

function copy_previous(frm) {
	frm.call("get_previous_resources").then((r) => {
		const data = r.message || {};
		if (!data.report) {
			frappe.msgprint(__("There is no earlier report for this project."));
			return;
		}
		frm.clear_table("labour");
		(data.labour || []).forEach((row) => frm.add_child("labour", row));
		frm.clear_table("equipment");
		(data.equipment || []).forEach((row) => frm.add_child("equipment", row));
		frm.refresh_fields(["labour", "equipment"]);
		labour_totals(frm);
		frappe.show_alert({ message: __("Copied from {0}. Update today's numbers.", [data.report]), indicator: "green" });
	});
}

function add_attached_photos(frm) {
	const existing = new Set((frm.doc.photos || []).map((p) => p.photo));
	const images = (frm.attachments ? frm.attachments.get_attachments() : []).filter(
		(f) => /\.(jpe?g|png|gif|webp|heic)$/i.test(f.file_url || "") && !existing.has(f.file_url)
	);
	if (!images.length) {
		frappe.msgprint(__("Attach photos with the paperclip in the sidebar first, then add them here."));
		return;
	}
	images.forEach((f) => frm.add_child("photos", { photo: f.file_url, caption: (f.file_name || "").replace(/\.[^.]+$/, "") }));
	frm.refresh_field("photos");
	render_gallery(frm);
	frm.dirty();
}

function render_gallery(frm) {
	const $wrapper = frm.get_field("photo_gallery").$wrapper;
	const photos = (frm.doc.photos || []).filter((p) => p.photo);
	if (!photos.length) {
		$wrapper.html(`<div class="text-muted small">${__("No photos yet. Add rows below, or attach images and use Tools > Add Attached Photos.")}</div>`);
		return;
	}
	$wrapper.html(
		`<div class="bt-gallery">${photos
			.map(
				(p) => `<a class="bt-gallery__item" href="${encodeURI(p.photo)}" target="_blank" rel="noopener">
					<img src="${encodeURI(p.photo)}" loading="lazy" alt="${build_track.escape(p.caption)}">
					<span>${build_track.escape(p.caption || "")}${p.share_with_client ? ` <i class="fa fa-eye" title="${__("Shown on the client portal")}"></i>` : ""}</span>
				</a>`
			)
			.join("")}</div>`
	);
}
