from frappe import _


def get_data():
	return {
		"fieldname": "subcontract",
		"transactions": [
			{"label": _("Certificates"), "items": ["Subcontract Payment Certificate", "Retention Release"]},
			{"label": _("Site"), "items": ["Site Daily Report"]},
		],
		"non_standard_fieldnames": {"Site Daily Report": "subcontract"},
	}
