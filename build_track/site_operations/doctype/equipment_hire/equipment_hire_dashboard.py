from frappe import _


def get_data():
	return {
		"fieldname": "equipment_hire",
		"non_standard_fieldnames": {"Purchase Invoice": "bt_equipment_hire"},
		"transactions": [
			{"label": _("Usage"), "items": ["Site Daily Report"]},
			{"label": _("Billing"), "items": ["Purchase Invoice"]},
		],
	}
