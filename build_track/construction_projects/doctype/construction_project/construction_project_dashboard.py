from frappe import _


def get_data():
	return {
		"fieldname": "construction_project",
		"transactions": [
			{"label": _("Scope"), "items": ["BOQ", "BOQ Item", "Variation Order"]},
			{"label": _("Site"), "items": ["Site Daily Report", "Equipment Hire"]},
			{"label": _("Billing"), "items": ["Interim Payment Certificate", "Retention Release"]},
			{"label": _("Subcontractors"), "items": ["Subcontract", "Subcontract Payment Certificate"]},
		],
	}
