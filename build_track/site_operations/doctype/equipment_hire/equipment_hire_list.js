frappe.listview_settings["Equipment Hire"] = {
	add_fields: ["status", "expected_off_hire"],
	get_indicator(doc) {
		if (doc.status === "On Hire" && doc.expected_off_hire && doc.expected_off_hire < frappe.datetime.get_today()) {
			return [__("Overdue Off-Hire"), "red", "status,=,On Hire"];
		}
		return build_track.indicator(doc.status);
	},
};
