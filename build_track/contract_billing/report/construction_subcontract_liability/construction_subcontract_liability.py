# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""What each subcontract commits us to, what has been certified, held back, invoiced and is still unpaid."""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = {"docstatus": 1}
	for field in ("construction_project", "supplier", "status"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	if not filters.status:
		conditions["status"] = ("!=", "Cancelled")
	rows = frappe.get_list(
		"Subcontract",
		filters=conditions,
		fields=[
			"name",
			"supplier_name",
			"construction_project",
			"title",
			"status",
			"contract_value",
			"certified_to_date",
			"percent_complete",
			"retention_held",
			"advance_amount",
			"advance_recovered",
			"invoiced_to_date",
		],
		order_by="construction_project asc, supplier_name asc",
	)
	for r in rows:
		r.outstanding = flt(
			frappe.db.sql(
				"""select sum(pi.outstanding_amount) from `tabPurchase Invoice` pi
				join `tabSubcontract Payment Certificate` c on c.name = pi.bt_subcontract_payment_certificate
				where pi.docstatus = 1 and c.subcontract = %s""",
				r.name,
			)[0][0]
		)
		r.advance_balance = max(flt(r.advance_amount) - flt(r.advance_recovered), 0)
		r.remaining = max(flt(r.contract_value) - flt(r.certified_to_date), 0)
	return columns(), rows, None, None, summary(rows)


def columns():
	currency = {"fieldtype": "Currency", "width": 125}
	return [
		{
			"fieldname": "name",
			"label": _("Subcontract"),
			"fieldtype": "Link",
			"options": "Subcontract",
			"width": 135,
		},
		{"fieldname": "supplier_name", "label": _("Subcontractor"), "fieldtype": "Data", "width": 165},
		{
			"fieldname": "construction_project",
			"label": _("Project"),
			"fieldtype": "Link",
			"options": "Construction Project",
			"width": 125,
		},
		{"fieldname": "title", "label": _("Scope"), "fieldtype": "Data", "width": 170},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 85},
		{"fieldname": "contract_value", "label": _("Subcontract Value"), **currency},
		{"fieldname": "certified_to_date", "label": _("Certified"), **currency},
		{"fieldname": "percent_complete", "label": _("% Complete"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "remaining", "label": _("Still to Certify"), **currency},
		{"fieldname": "retention_held", "label": _("Retention Held"), **currency},
		{"fieldname": "advance_balance", "label": _("Advance Not Recovered"), **currency},
		{"fieldname": "invoiced_to_date", "label": _("Invoiced"), **currency},
		{"fieldname": "outstanding", "label": _("Unpaid Invoices"), **currency},
	]


def summary(rows):
	return [
		{"label": _("Committed"), "value": sum(flt(r.contract_value) for r in rows), "datatype": "Currency"},
		{
			"label": _("Still to Certify"),
			"value": sum(flt(r.remaining) for r in rows),
			"datatype": "Currency",
			"indicator": "Blue",
		},
		{
			"label": _("Retention Held"),
			"value": sum(flt(r.retention_held) for r in rows),
			"datatype": "Currency",
			"indicator": "Orange",
		},
		{
			"label": _("Unpaid Invoices"),
			"value": sum(flt(r.outstanding) for r in rows),
			"datatype": "Currency",
			"indicator": "Red",
		},
	]
