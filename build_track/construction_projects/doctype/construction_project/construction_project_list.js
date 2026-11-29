frappe.listview_settings["Construction Project"] = {
	add_fields: ["status", "physical_progress", "planned_progress"],
	get_indicator(doc) {
		return build_track.indicator(doc.status);
	},
	formatters: {
		physical_progress(value, df, doc) {
			return build_track.progress_bar(value, doc.planned_progress);
		},
	},
};
