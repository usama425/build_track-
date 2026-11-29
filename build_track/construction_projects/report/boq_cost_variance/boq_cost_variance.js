// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["BOQ Cost Variance"] = {
	filters: [
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project", reqd: 1 },
		{ fieldname: "bill_no", label: __("Bill"), fieldtype: "Data" },
		{ fieldname: "only_with_cost", label: __("Only Items with Costs"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (["cost_variance", "vac"].includes(column.fieldname) && data[column.fieldname] < 0) {
			value = `<span style="color: var(--red-600)">${value}</span>`;
		}
		if (column.fieldname === "cpi" && data.cpi) {
			const color = data.cpi >= 1 ? "green" : data.cpi >= 0.9 ? "orange" : "red";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		if (data.bold) value = `<b>${value}</b>`;
		return value;
	},
};
