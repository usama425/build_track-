# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Portfolio view: contract value, progress, billing, cost and forecast margin of every construction project."""

import frappe
from frappe import _
from frappe.utils import flt

FIELDS = [
	"name",
	"project_title",
	"customer_name",
	"status",
	"revised_contract_value",
	"certified_to_date",
	"physical_progress",
	"planned_progress",
	"actual_cost",
	"committed_cost",
	"forecast_cost",
	"forecast_margin",
	"forecast_margin_percent",
	"cpi",
	"spi",
	"retention_held",
	"outstanding_receivable",
	"revised_end_date",
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = {}
	for field in ("company", "customer", "status"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	if not filters.status and not filters.include_closed:
		conditions["status"] = ("not in", ("Closed", "Cancelled"))
	projects = frappe.get_list(
		"Construction Project", filters=conditions, fields=FIELDS, order_by="creation desc"
	)
	for p in projects:
		p.percent_certified = (
			round(flt(p.certified_to_date) / flt(p.revised_contract_value) * 100, 2)
			if flt(p.revised_contract_value)
			else 0
		)
		p.progress_gap = round(flt(p.physical_progress) - flt(p.planned_progress), 2)
	return columns(), projects, None, chart(projects), summary(projects)


def columns():
	currency = {"fieldtype": "Currency", "width": 130}
	return [
		{
			"fieldname": "name",
			"label": _("Project"),
			"fieldtype": "Link",
			"options": "Construction Project",
			"width": 130,
		},
		{"fieldname": "project_title", "label": _("Title"), "fieldtype": "Data", "width": 190},
		{"fieldname": "customer_name", "label": _("Client"), "fieldtype": "Data", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "revised_contract_value", "label": _("Contract Value"), **currency},
		{"fieldname": "certified_to_date", "label": _("Certified"), **currency},
		{"fieldname": "percent_certified", "label": _("% Certified"), "fieldtype": "Percent", "width": 95},
		{"fieldname": "physical_progress", "label": _("% Done"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "planned_progress", "label": _("% Planned"), "fieldtype": "Percent", "width": 90},
		{
			"fieldname": "progress_gap",
			"label": _("Ahead / Behind"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 105,
		},
		{"fieldname": "actual_cost", "label": _("Actual Cost"), **currency},
		{"fieldname": "committed_cost", "label": _("Committed"), **currency},
		{"fieldname": "forecast_cost", "label": _("Forecast Cost"), **currency},
		{"fieldname": "forecast_margin", "label": _("Forecast Margin"), **currency},
		{"fieldname": "forecast_margin_percent", "label": _("Margin %"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "cpi", "label": _("CPI"), "fieldtype": "Float", "precision": 2, "width": 65},
		{"fieldname": "spi", "label": _("SPI"), "fieldtype": "Float", "precision": 2, "width": 65},
		{"fieldname": "retention_held", "label": _("Retention Held"), **currency},
		{"fieldname": "outstanding_receivable", "label": _("Outstanding"), **currency},
		{"fieldname": "revised_end_date", "label": _("Completion"), "fieldtype": "Date", "width": 100},
	]


def chart(projects):
	top = sorted(projects, key=lambda p: flt(p.revised_contract_value), reverse=True)[:10]
	if not top:
		return None
	return {
		"data": {
			"labels": [p.project_title for p in top],
			"datasets": [
				{"name": _("Contract Value"), "values": [flt(p.revised_contract_value) for p in top]},
				{"name": _("Certified"), "values": [flt(p.certified_to_date) for p in top]},
				{"name": _("Actual Cost"), "values": [flt(p.actual_cost) for p in top]},
			],
		},
		"type": "bar",
		"colors": ["#94a3b8", "#16a34a", "#dc2626"],
		"fieldtype": "Currency",
	}


def summary(projects):
	value = sum(flt(p.revised_contract_value) for p in projects)
	margin = sum(flt(p.forecast_margin) for p in projects)
	return [
		{"label": _("Projects"), "value": len(projects), "datatype": "Int"},
		{"label": _("Contract Value"), "value": value, "datatype": "Currency"},
		{
			"label": _("Certified"),
			"value": sum(flt(p.certified_to_date) for p in projects),
			"datatype": "Currency",
		},
		{
			"label": _("Forecast Margin"),
			"value": margin,
			"datatype": "Currency",
			"indicator": "Green" if margin >= 0 else "Red",
		},
		{
			"label": _("Retention Held"),
			"value": sum(flt(p.retention_held) for p in projects),
			"datatype": "Currency",
		},
	]
