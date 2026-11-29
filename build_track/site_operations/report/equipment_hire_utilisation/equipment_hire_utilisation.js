// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Equipment Hire Utilisation"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "construction_project", label: __("Construction Project"), fieldtype: "Link", options: "Construction Project" },
		{
			fieldname: "equipment_type",
			label: __("Equipment Type"),
			fieldtype: "Select",
			options: ["", "Excavator", "Backhoe Loader", "Bulldozer", "Wheel Loader", "Mobile Crane", "Tower Crane", "Concrete Mixer",
				"Concrete Pump", "Dump Truck", "Roller / Compactor", "Generator", "Forklift", "Scaffolding", "Other"],
		},
		{ fieldname: "ownership", label: __("Ownership"), fieldtype: "Select", options: ["", "Hired", "Own Fleet"] },
		{ fieldname: "supplier", label: __("Hire Company"), fieldtype: "Link", options: "Supplier" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "utilisation") {
			const color = data.utilisation >= 70 ? "green" : data.utilisation >= 40 ? "orange" : "red";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
