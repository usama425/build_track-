# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Cumulative planned progress against work done, work certified and cost, period by period."""

import frappe
from frappe import _

from build_track.utils.progress import chart_series, s_curve_data


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.construction_project:
		frappe.throw(_("Select a Construction Project."))
	frappe.has_permission("Construction Project", "read", filters.construction_project, throw=True)
	curve = s_curve_data(filters.construction_project, filters.periodicity or "Monthly")
	data = [{"period": label, **row} for label, row in zip(curve["labels"], curve["rows"], strict=True)]
	chart = {
		"data": {
			"labels": curve["labels"],
			"datasets": [
				{"name": _("Planned %"), "values": chart_series(curve["rows"], "planned")},
				{"name": _("Work Done %"), "values": chart_series(curve["rows"], "earned")},
				{"name": _("Certified %"), "values": chart_series(curve["rows"], "certified")},
				{"name": _("Cost % of Budget"), "values": chart_series(curve["rows"], "cost")},
			],
		},
		"type": "line",
		"colors": ["#94a3b8", "#2563eb", "#16a34a", "#dc2626"],
		"lineOptions": {"regionFill": 0, "hideDots": 0},
		"axisOptions": {"xIsSeries": 1},
	}
	summary = [
		{"label": _("Planned by Today"), "value": curve["planned_progress"], "datatype": "Percent"},
		{
			"label": _("Work Done"),
			"value": curve["physical_progress"],
			"datatype": "Percent",
			"indicator": "Green" if curve["physical_progress"] >= curve["planned_progress"] else "Red",
		},
		{"label": _("Contract Value"), "value": curve["revised_contract_value"], "datatype": "Currency"},
		{"label": _("Budget"), "value": curve["budget_cost"], "datatype": "Currency"},
	]
	return columns(), data, None, chart, summary


def columns():
	pct = {"fieldtype": "Percent", "width": 105}
	currency = {"fieldtype": "Currency", "width": 135}
	return [
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Data", "width": 90},
		{"fieldname": "period_start", "label": _("From"), "fieldtype": "Date", "width": 100},
		{"fieldname": "period_end", "label": _("To"), "fieldtype": "Date", "width": 100},
		{"fieldname": "planned", "label": _("Planned %"), **pct},
		{"fieldname": "earned", "label": _("Work Done %"), **pct},
		{"fieldname": "certified", "label": _("Certified %"), **pct},
		{"fieldname": "cost", "label": _("Cost % of Budget"), **pct},
		{"fieldname": "planned_value", "label": _("Planned Value"), **currency},
		{"fieldname": "earned_value", "label": _("Work Done Value"), **currency},
		{"fieldname": "certified_value", "label": _("Certified Value"), **currency},
		{"fieldname": "actual_cost", "label": _("Actual Cost"), **currency},
	]
