// BuildTrack: link from ERPNext's Project back to its Construction Project.
frappe.ui.form.on("Project", {
	refresh(frm) {
		if (!frm.doc.bt_construction_project) return;
		frm.add_custom_button(__("Construction Project"), () =>
			frappe.set_route("Form", "Construction Project", frm.doc.bt_construction_project), __("BuildTrack")
		);
		frm.add_custom_button(__("Cockpit"), () =>
			frappe.set_route("construction-cockpit", { project: frm.doc.bt_construction_project }), __("BuildTrack")
		);
		frm.set_intro(__("Managed by BuildTrack: progress, dates and status are kept in step with {0}.", [frm.doc.bt_construction_project.bold()]), "blue");
	},
});
