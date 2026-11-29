"""Add BuildTrack documents to ERPNext's Project, Customer and Supplier dashboards (override_doctype_dashboards)."""

from frappe import _


def project_dashboard(data):
	data.setdefault("transactions", []).append(
		{
			"label": _("BuildTrack"),
			"items": [
				"Construction Project",
				"Site Daily Report",
				"Interim Payment Certificate",
				"Subcontract",
			],
		}
	)
	return data


def customer_dashboard(data):
	data.setdefault("transactions", []).append(
		{"label": _("Construction"), "items": ["Construction Project", "Interim Payment Certificate"]}
	)
	return data


def supplier_dashboard(data):
	data.setdefault("transactions", []).append(
		{
			"label": _("Construction"),
			"items": ["Subcontract", "Subcontract Payment Certificate", "Equipment Hire"],
		}
	)
	return data
