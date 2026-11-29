// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Construction Project Summary"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "customer", label: __("Client"), fieldtype: "Link", options: "Customer" },
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: ["", "Planning", "In Progress", "On Hold", "Practical Completion", "Closed", "Cancelled"],
		},
		{ fieldname: "include_closed", label: __("Include Closed"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (["forecast_margin", "forecast_margin_percent", "progress_gap"].includes(column.fieldname) && data[column.fieldname] < 0) {
			value = `<span style="color: var(--red-600)">${value}</span>`;
		}
		if (["cpi", "spi"].includes(column.fieldname) && data[column.fieldname]) {
			const v = data[column.fieldname];
			const color = v >= 1 ? "green" : v >= 0.9 ? "orange" : "red";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
