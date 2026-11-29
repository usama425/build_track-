from frappe import _


def get_data():
	return {
		"fieldname": "boq_item",
		"non_standard_fieldnames": {
			"Purchase Order": "bt_boq_item",
			"Purchase Receipt": "bt_boq_item",
			"Purchase Invoice": "bt_boq_item",
			"Material Request": "bt_boq_item",
			"Stock Entry": "bt_boq_item",
		},
		"transactions": [
			{
				"label": _("Progress and Billing"),
				"items": ["Site Daily Report", "Interim Payment Certificate"],
			},
			{"label": _("Subcontracting"), "items": ["Subcontract", "Subcontract Payment Certificate"]},
			{
				"label": _("Procurement"),
				"items": [
					"Material Request",
					"Purchase Order",
					"Purchase Receipt",
					"Purchase Invoice",
					"Stock Entry",
				],
			},
		],
	}
