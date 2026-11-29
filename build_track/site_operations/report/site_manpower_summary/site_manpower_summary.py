# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Labour on site from the daily reports: headcount, man-hours, overtime and cost by trade, day, project or workforce."""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

GROUPS = {
	"Trade": "l.trade",
	"Date": "r.report_date",
	"Project": "r.construction_project",
	"Workforce": "l.workforce",
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	group_by = filters.group_by if filters.group_by in GROUPS else "Trade"
	start = getdate(filters.from_date or add_months(nowdate(), -1))
	end = getdate(filters.to_date or nowdate())
	projects = frappe.get_list("Construction Project", pluck="name")  # respects Site Engineer restrictions
	if filters.construction_project:
		projects = [p for p in projects if p == filters.construction_project]
	if not projects:
		return columns(group_by), [], None, None, []
	key = GROUPS[group_by]
	rows = frappe.db.sql(
		f"""select {key} as label, count(distinct r.name) as reports,
			sum(l.headcount) as headcount,
			sum(l.headcount * l.hours) as normal_hours, sum(l.headcount * l.overtime_hours) as overtime_hours,
			sum(l.man_hours) as man_hours, sum(l.labour_cost) as labour_cost
		from `tabSite Daily Labour` l join `tabSite Daily Report` r on r.name = l.parent
		where r.docstatus = 1 and r.report_date between %(start)s and %(end)s and r.construction_project in %(projects)s
		group by {key} order by {key}""",
		{"start": start, "end": end, "projects": tuple(projects)},
		as_dict=True,
	)
	days = (
		frappe.db.sql(
			"""select count(distinct r.report_date) from `tabSite Daily Report` r
		where r.docstatus = 1 and r.report_date between %(start)s and %(end)s and r.construction_project in %(projects)s""",
			{"start": start, "end": end, "projects": tuple(projects)},
		)[0][0]
		or 0
	)
	for r in rows:
		r.average_headcount = round(flt(r.headcount) / (r.reports if group_by == "Date" else (days or 1)), 1)
		r.overtime_share = round(flt(r.overtime_hours) / flt(r.man_hours) * 100, 1) if flt(r.man_hours) else 0
	if group_by == "Date":
		rows.sort(key=lambda r: r.label)
	else:
		rows.sort(key=lambda r: flt(r.man_hours), reverse=True)
	return columns(group_by), rows, None, chart(rows, group_by), summary(rows, days)


def columns(group_by):
	label_type = {
		"Date": ("Date", None),
		"Project": ("Link", "Construction Project"),
		"Trade": ("Link", "Labour Trade"),
	}
	fieldtype, options = label_type.get(group_by, ("Data", None))
	return [
		{
			"fieldname": "label",
			"label": _(group_by),
			"fieldtype": fieldtype,
			"options": options,
			"width": 170,
		},
		{"fieldname": "reports", "label": _("Reports"), "fieldtype": "Int", "width": 80},
		{"fieldname": "headcount", "label": _("Worker-days"), "fieldtype": "Int", "width": 100},
		{
			"fieldname": "average_headcount",
			"label": _("Average Headcount"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 130,
		},
		{
			"fieldname": "normal_hours",
			"label": _("Normal Hours"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 110,
		},
		{
			"fieldname": "overtime_hours",
			"label": _("Overtime Hours"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 115,
		},
		{"fieldname": "overtime_share", "label": _("Overtime %"), "fieldtype": "Percent", "width": 95},
		{
			"fieldname": "man_hours",
			"label": _("Man-hours"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 100,
		},
		{"fieldname": "labour_cost", "label": _("Labour Cost"), "fieldtype": "Currency", "width": 125},
	]


def chart(rows, group_by):
	if not rows:
		return None
	shown = rows if group_by == "Date" else rows[:12]
	return {
		"data": {
			"labels": [str(r.label) for r in shown],
			"datasets": [
				{
					"name": _("Headcount") if group_by == "Date" else _("Man-hours"),
					"values": [flt(r.headcount) if group_by == "Date" else flt(r.man_hours) for r in shown],
				}
			],
		},
		"type": "line" if group_by == "Date" else "bar",
		"colors": ["#b45309"],
	}


def summary(rows, days):
	man_hours = sum(flt(r.man_hours) for r in rows)
	return [
		{"label": _("Days Reported"), "value": days, "datatype": "Int"},
		{"label": _("Man-hours"), "value": man_hours, "datatype": "Float"},
		{
			"label": _("Overtime Hours"),
			"value": sum(flt(r.overtime_hours) for r in rows),
			"datatype": "Float",
		},
		{"label": _("Labour Cost"), "value": sum(flt(r.labour_cost) for r in rows), "datatype": "Currency"},
	]
