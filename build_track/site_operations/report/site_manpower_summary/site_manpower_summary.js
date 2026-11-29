// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Site Manpower Summary"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project" },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Trade", "Date", "Project", "Workforce"], default: "Trade" },
	],
};
