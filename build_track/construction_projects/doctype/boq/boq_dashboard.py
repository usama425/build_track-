from frappe import _


def get_data():
	return {
		"fieldname": "boq",
		"transactions": [{"label": _("Items"), "items": ["BOQ Item"]}],
	}
