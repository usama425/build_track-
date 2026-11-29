frappe.listview_settings["BOQ Item"] = {
	add_fields: ["status", "is_variation"],
	get_indicator(doc) {
		return build_track.indicator(doc.status);
	},
	formatters: {
		progress_percent(value) {
			return build_track.progress_bar(value);
		},
	},
};
