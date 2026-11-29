frappe.listview_settings["BOQ"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		return build_track.indicator(doc.status);
	},
};
