// BuildTrack: on ERPNext purchase, stock and journal lines, the BOQ Item picker only offers items of the
// line's project (or the document's project) once a project is chosen.
frappe.provide("build_track");

(function () {
	const TABLES = {
		"Purchase Order": "items",
		"Purchase Receipt": "items",
		"Purchase Invoice": "items",
		"Material Request": "items",
		"Stock Entry": "items",
		"Journal Entry": "accounts",
	};
	build_track._tagging_registered = build_track._tagging_registered || {};
	Object.entries(TABLES).forEach(([doctype, table]) => {
		if (build_track._tagging_registered[doctype]) return;
		build_track._tagging_registered[doctype] = true;
		frappe.ui.form.on(doctype, {
			setup(frm) {
				if (!frm.fields_dict[table] || !frappe.meta.has_field(frm.fields_dict[table].df.options, "bt_boq_item")) return;
				frm.set_query("bt_boq_item", table, (doc, cdt, cdn) => {
					const row = locals[cdt][cdn];
					const project = row.project || doc.project;
					return project ? { filters: { project } } : {};
				});
			},
		});
	});
})();
