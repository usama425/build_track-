// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Construction Subcontract Liability"] = {
	filters: [
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project" },
		{ fieldname: "supplier", label: __("Subcontractor"), fieldtype: "Link", options: "Supplier" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Active", "Completed", "Closed"] },
	],
};
