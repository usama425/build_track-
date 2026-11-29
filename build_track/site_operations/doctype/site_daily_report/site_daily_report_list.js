frappe.listview_settings["Site Daily Report"] = {
	add_fields: ["docstatus", "weather", "incidents"],
	get_indicator(doc) {
		if (doc.docstatus === 0) return [__("Draft"), "gray", "docstatus,=,0"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (cint(doc.incidents) > 0) return [__("Incident"), "red", "incidents,>,0"];
		return [__("Submitted"), "green", "docstatus,=,1"];
	},
};
