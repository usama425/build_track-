frappe.listview_settings["Interim Payment Certificate"] = {
	add_fields: ["status", "docstatus"],
	get_indicator(doc) {
		return build_track.indicator(doc.status);
	},
};
