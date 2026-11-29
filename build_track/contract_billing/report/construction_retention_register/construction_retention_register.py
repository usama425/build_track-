# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Retention held by clients and held from subcontractors, certificate by certificate, with what was released."""

import frappe
from frappe import _
from frappe.utils import flt

SOURCES = {
	"Client": ("Interim Payment Certificate", "customer", "customer_name", "ipc_no"),
	"Subcontractor": ("Subcontract Payment Certificate", "supplier", "supplier_name", "certificate_no"),
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = []
	for kind, (doctype, party_field, party_name, number) in SOURCES.items():
		if filters.release_for and filters.release_for != kind:
			continue
		conditions = {"docstatus": 1, "retention_this_period": ("!=", 0)}
		if filters.construction_project:
			conditions["construction_project"] = filters.construction_project
		for c in frappe.get_list(
			doctype,
			filters=conditions,
			fields=[
				"name",
				"construction_project",
				party_field,
				party_name,
				number,
				"posting_date",
				"retention_this_period",
				"retention_journal_entry",
			],
			order_by="posting_date asc",
		):
			released = flt(
				frappe.db.sql(
					"""select sum(i.release_amount) from `tabRetention Release Item` i
					join `tabRetention Release` r on r.name = i.parent
					where r.docstatus = 1 and i.reference_doctype = %s and i.reference_name = %s""",
					(doctype, c.name),
				)[0][0]
			)
			accounted = (
				bool(c.retention_journal_entry)
				and frappe.db.get_value("Journal Entry", c.retention_journal_entry, "docstatus") == 1
			)
			balance = flt(c.retention_this_period) - released
			if filters.only_open and balance <= 0.005:
				continue
			data.append(
				{
					"held_by": _(kind),
					"construction_project": c.construction_project,
					"party": c.get(party_name) or c.get(party_field),
					"certificate_type": doctype,
					"certificate": c.name,
					"certificate_no": c.get(number),
					"posting_date": c.posting_date,
					"retention": flt(c.retention_this_period),
					"journal_entry": c.retention_journal_entry if accounted else None,
					"released": released,
					"balance": balance,
					"dlp_end_date": frappe.db.get_value(
						"Construction Project", c.construction_project, "dlp_end_date"
					),
				}
			)
	return columns(), data, None, None, summary(data)


def columns():
	currency = {"fieldtype": "Currency", "width": 125}
	return [
		{"fieldname": "held_by", "label": _("Held From"), "fieldtype": "Data", "width": 105},
		{
			"fieldname": "construction_project",
			"label": _("Project"),
			"fieldtype": "Link",
			"options": "Construction Project",
			"width": 125,
		},
		{"fieldname": "party", "label": _("Client / Subcontractor"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "certificate_type",
			"label": _("Type"),
			"fieldtype": "Link",
			"options": "DocType",
			"hidden": 1,
		},
		{
			"fieldname": "certificate",
			"label": _("Certificate"),
			"fieldtype": "Dynamic Link",
			"options": "certificate_type",
			"width": 145,
		},
		{"fieldname": "certificate_no", "label": _("No."), "fieldtype": "Int", "width": 50},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "retention", "label": _("Retention"), **currency},
		{
			"fieldname": "journal_entry",
			"label": _("Booked In"),
			"fieldtype": "Link",
			"options": "Journal Entry",
			"width": 140,
		},
		{"fieldname": "released", "label": _("Released"), **currency},
		{"fieldname": "balance", "label": _("Balance"), **currency},
		{
			"fieldname": "dlp_end_date",
			"label": _("Defects Liability Ends"),
			"fieldtype": "Date",
			"width": 130,
		},
	]


def summary(data):
	client = sum(flt(r["balance"]) for r in data if r["certificate_type"] == "Interim Payment Certificate")
	subcontractor = sum(
		flt(r["balance"]) for r in data if r["certificate_type"] == "Subcontract Payment Certificate"
	)
	unbooked = sum(flt(r["balance"]) for r in data if not r["journal_entry"])
	return [
		{"label": _("Held by Clients"), "value": client, "datatype": "Currency", "indicator": "Blue"},
		{
			"label": _("Held from Subcontractors"),
			"value": subcontractor,
			"datatype": "Currency",
			"indicator": "Orange",
		},
		{
			"label": _("Not Yet Booked"),
			"value": unbooked,
			"datatype": "Currency",
			"indicator": "Red" if unbooked > 0 else "Green",
		},
	]
