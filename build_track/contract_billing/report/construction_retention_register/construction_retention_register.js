// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Construction Retention Register"] = {
	filters: [
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project" },
		{ fieldname: "release_for", label: __("Held From"), fieldtype: "Select", options: ["", "Client", "Subcontractor"] },
		{ fieldname: "only_open", label: __("Only With a Balance"), fieldtype: "Check", default: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "journal_entry" && !data.journal_entry) {
			value = `<span class="text-muted">${__("Invoice not posted")}</span>`;
		}
		return value;
	},
};
