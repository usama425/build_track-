// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Construction S-Curve"] = {
	filters: [
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project", reqd: 1 },
		{ fieldname: "periodicity", label: __("Periodicity"), fieldtype: "Select", options: ["Monthly", "Weekly"], default: "Monthly" },
	],
};
