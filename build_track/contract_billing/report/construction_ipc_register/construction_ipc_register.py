# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Every interim payment certificate with its deductions, invoice and what is still outstanding."""

import frappe
from frappe import _
from frappe.utils import flt, getdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = {"docstatus": 1}
	for field in ("company", "construction_project", "customer", "status"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	if filters.from_date and filters.to_date:
		conditions["posting_date"] = ("between", [filters.from_date, filters.to_date])
	rows = frappe.get_list(
		"Interim Payment Certificate",
		filters=conditions,
		fields=[
			"name",
			"construction_project",
			"project_title",
			"customer_name",
			"ipc_no",
			"posting_date",
			"period_to",
			"gross_this_period",
			"retention_this_period",
			"advance_recovery_this_period",
			"amount_due",
			"gross_value_to_date",
			"percent_certified",
			"sales_invoice",
			"invoice_outstanding",
			"status",
		],
		order_by="posting_date desc, ipc_no desc",
	)
	return columns(), rows, None, chart(rows), summary(rows)


def columns():
	currency = {"fieldtype": "Currency", "width": 125}
	return [
		{
			"fieldname": "name",
			"label": _("Certificate"),
			"fieldtype": "Link",
			"options": "Interim Payment Certificate",
			"width": 140,
		},
		{
			"fieldname": "construction_project",
			"label": _("Project"),
			"fieldtype": "Link",
			"options": "Construction Project",
			"width": 120,
		},
		{"fieldname": "project_title", "label": _("Title"), "fieldtype": "Data", "width": 160},
		{"fieldname": "customer_name", "label": _("Client"), "fieldtype": "Data", "width": 140},
		{"fieldname": "ipc_no", "label": _("No."), "fieldtype": "Int", "width": 50},
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 95},
		{"fieldname": "period_to", "label": _("Valuation Date"), "fieldtype": "Date", "width": 105},
		{"fieldname": "gross_this_period", "label": _("Gross This Period"), **currency},
		{"fieldname": "retention_this_period", "label": _("Retention"), **currency},
		{"fieldname": "advance_recovery_this_period", "label": _("Advance Recovered"), **currency},
		{"fieldname": "amount_due", "label": _("Amount Due"), **currency},
		{"fieldname": "gross_value_to_date", "label": _("Gross to Date"), **currency},
		{"fieldname": "percent_certified", "label": _("% of Contract"), "fieldtype": "Percent", "width": 95},
		{
			"fieldname": "sales_invoice",
			"label": _("Sales Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"width": 140,
		},
		{"fieldname": "invoice_outstanding", "label": _("Outstanding"), **currency},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
	]


def chart(rows):
	months = {}
	for r in rows:
		key = getdate(r.posting_date).strftime("%Y-%m")
		months[key] = months.get(key, 0) + flt(r.gross_this_period)
	if not months:
		return None
	labels = sorted(months)[-18:]
	return {
		"data": {
			"labels": labels,
			"datasets": [{"name": _("Certified (Gross)"), "values": [months[m] for m in labels]}],
		},
		"type": "bar",
		"colors": ["#b45309"],
		"fieldtype": "Currency",
	}


def summary(rows):
	return [
		{
			"label": _("Certified (Gross)"),
			"value": sum(flt(r.gross_this_period) for r in rows),
			"datatype": "Currency",
		},
		{
			"label": _("Retention Deducted"),
			"value": sum(flt(r.retention_this_period) for r in rows),
			"datatype": "Currency",
		},
		{
			"label": _("Advance Recovered"),
			"value": sum(flt(r.advance_recovery_this_period) for r in rows),
			"datatype": "Currency",
		},
		{"label": _("Amount Due"), "value": sum(flt(r.amount_due) for r in rows), "datatype": "Currency"},
		{
			"label": _("Outstanding"),
			"value": sum(flt(r.invoice_outstanding) for r in rows),
			"datatype": "Currency",
			"indicator": "Red" if any(flt(r.invoice_outstanding) for r in rows) else "Green",
		},
	]
