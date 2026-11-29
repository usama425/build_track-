frappe.listview_settings["Subcontract"] = {
	add_fields: ["status", "percent_complete"],
	get_indicator(doc) {
		return build_track.indicator(doc.status);
	},
	formatters: {
		percent_complete(value) {
			return build_track.progress_bar(value);
		},
	},
};
