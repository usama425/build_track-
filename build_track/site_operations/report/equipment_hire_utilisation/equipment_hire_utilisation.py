# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""How hard each machine on hire is working: worked, idle and breakdown hours, utilisation and cost per hour."""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

from build_track.utils import calculations as calc
from build_track.utils.settings import get_settings


def execute(filters=None):
	filters = frappe._dict(filters or {})
	start = getdate(filters.from_date or add_months(nowdate(), -1))
	end = getdate(filters.to_date or nowdate())
	if end < start:
		frappe.throw(_("To Date cannot be before From Date."))
	conditions = {"docstatus": 1, "hire_start": ("<=", end)}
	for field in ("construction_project", "equipment_type", "ownership", "supplier"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	standard = flt(get_settings().standard_hours_per_day) or 8
	data = []
	for h in frappe.get_list(
		"Equipment Hire",
		filters=conditions,
		fields=[
			"name",
			"equipment_name",
			"equipment_type",
			"ownership",
			"supplier_name",
			"construction_project",
			"hire_start",
			"off_hire_date",
			"rate_basis",
			"rate",
			"minimum_hours_per_day",
		],
		order_by="construction_project asc, equipment_name asc",
	):
		span = calc.overlap(getdate(h.hire_start), getdate(h.off_hire_date or end), start, end)
		if not span:
			continue
		logs = frappe.db.sql(
			"""select r.report_date, sum(e.hours_worked), sum(e.idle_hours), sum(e.breakdown_hours), sum(e.fuel_litres)
			from `tabSite Daily Equipment` e join `tabSite Daily Report` r on r.name = e.parent
			where r.docstatus = 1 and e.equipment_hire = %s and r.report_date between %s and %s
			group by r.report_date""",
			(h.name, span[0], span[1]),
		)
		worked = sum(flt(r[1]) for r in logs)
		idle = sum(flt(r[2]) for r in logs)
		breakdown = sum(flt(r[3]) for r in logs)
		days = calc.days_between(*span)
		units = calc.hire_units(
			h.rate_basis, span[0], span[1], [r[1:4] for r in logs], h.minimum_hours_per_day
		)
		cost = calc.money(units * flt(h.rate))
		data.append(
			{
				**h,
				"supplier_name": h.supplier_name or _("Own fleet"),
				"days_on_hire": days,
				"days_used": sum(1 for r in logs if flt(r[1]) > 0),
				"hours_worked": worked,
				"idle_hours": idle,
				"breakdown_hours": breakdown,
				"fuel_litres": sum(flt(r[4]) for r in logs),
				"utilisation": calc.utilisation(worked, days, standard),
				"hire_cost": cost,
				"cost_per_hour": calc.money(cost / worked) if worked else None,
			}
		)
	return columns(), data, None, chart(data), summary(data)


def columns():
	return [
		{
			"fieldname": "name",
			"label": _("Equipment Hire"),
			"fieldtype": "Link",
			"options": "Equipment Hire",
			"width": 135,
		},
		{"fieldname": "equipment_name", "label": _("Equipment"), "fieldtype": "Data", "width": 160},
		{"fieldname": "equipment_type", "label": _("Type"), "fieldtype": "Data", "width": 110},
		{"fieldname": "supplier_name", "label": _("Hired From"), "fieldtype": "Data", "width": 140},
		{
			"fieldname": "construction_project",
			"label": _("Project"),
			"fieldtype": "Link",
			"options": "Construction Project",
			"width": 120,
		},
		{"fieldname": "days_on_hire", "label": _("Days on Hire"), "fieldtype": "Int", "width": 95},
		{"fieldname": "days_used", "label": _("Days Used"), "fieldtype": "Int", "width": 85},
		{
			"fieldname": "hours_worked",
			"label": _("Worked (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 90,
		},
		{
			"fieldname": "idle_hours",
			"label": _("Idle (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 80,
		},
		{
			"fieldname": "breakdown_hours",
			"label": _("Breakdown (h)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 100,
		},
		{
			"fieldname": "fuel_litres",
			"label": _("Fuel (L)"),
			"fieldtype": "Float",
			"precision": 0,
			"width": 80,
		},
		{"fieldname": "utilisation", "label": _("Utilisation"), "fieldtype": "Percent", "width": 95},
		{"fieldname": "hire_cost", "label": _("Hire Cost"), "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "cost_per_hour",
			"label": _("Cost per Worked Hour"),
			"fieldtype": "Currency",
			"width": 140,
		},
	]


def chart(data):
	rows = sorted(data, key=lambda r: r["utilisation"])[:15]
	if not rows:
		return None
	return {
		"data": {
			"labels": [r["equipment_name"] for r in rows],
			"datasets": [{"name": _("Utilisation %"), "values": [r["utilisation"] for r in rows]}],
		},
		"type": "bar",
		"colors": ["#b45309"],
	}


def summary(data):
	worked = sum(flt(r["hours_worked"]) for r in data)
	idle = sum(flt(r["idle_hours"]) for r in data)
	cost = sum(flt(r["hire_cost"]) for r in data)
	return [
		{"label": _("Machines"), "value": len(data), "datatype": "Int"},
		{"label": _("Hours Worked"), "value": worked, "datatype": "Float"},
		{
			"label": _("Idle Hours"),
			"value": idle,
			"datatype": "Float",
			"indicator": "Orange" if idle > worked * 0.25 else "Green",
		},
		{"label": _("Hire Cost"), "value": cost, "datatype": "Currency"},
	]
