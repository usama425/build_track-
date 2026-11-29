# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

"""Budget against actual cost for every BOQ item, with earned value: is each piece of work making money?"""

import frappe
from frappe import _
from frappe.utils import flt

from build_track.utils import calculations as calc
from build_track.utils.costing import actual_costs_by_item, committed_costs_by_item


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.construction_project:
		frappe.throw(_("Select a Construction Project."))
	frappe.has_permission("Construction Project", "read", filters.construction_project, throw=True)
	conditions = {"construction_project": filters.construction_project}
	if filters.bill_no:
		conditions["bill_no"] = filters.bill_no
	items = frappe.get_all(
		"BOQ Item",
		filters=conditions,
		fields=[
			"name",
			"bill_no",
			"item_no",
			"description",
			"uom",
			"qty",
			"amount",
			"budget_amount",
			"executed_qty",
		],
	)
	items.sort(key=lambda i: (calc.item_no_key(i.bill_no), calc.item_no_key(i.item_no)))
	actual = actual_costs_by_item([i.name for i in items])
	committed = committed_costs_by_item([i.name for i in items])

	rows, bills = [], {}
	for i in items:
		ac = sum((actual.get(i.name) or {}).values())
		if filters.only_with_cost and not ac and not committed.get(i.name):
			continue
		fraction = calc.progress_fraction(i.executed_qty, i.qty)
		ev = calc.money(flt(i.budget_amount) * fraction)
		figures = calc.evm(i.budget_amount, ev, ac)
		row = {
			"boq_item": i.name,
			"bill_no": i.bill_no,
			"item_no": i.item_no,
			"description": i.description,
			"uom": i.uom,
			"qty": i.qty,
			"amount": i.amount,
			"budget": i.budget_amount,
			"progress": round(fraction * 100, 1),
			"earned": ev,
			"actual": calc.money(ac),
			"committed": calc.money(committed.get(i.name)),
			"cost_variance": figures["cost_variance"],
			"cpi": figures["cpi"],
			"eac": figures["eac"],
			"vac": figures["vac"],
		}
		rows.append(row)
		total = bills.setdefault(
			i.bill_no, dict.fromkeys(("amount", "budget", "earned", "actual", "committed", "eac"), 0.0)
		)
		for key in total:
			total[key] += flt(row[key])

	data = []
	for bill_no in sorted(bills, key=calc.item_no_key):
		bill_rows = [r for r in rows if r["bill_no"] == bill_no]
		data.extend(bill_rows)
		t = bills[bill_no]
		figures = calc.evm(t["budget"], t["earned"], t["actual"])
		data.append(
			{
				"item_no": _("Bill {0} total").format(bill_no),
				"bill_no": bill_no,
				"bold": 1,
				"amount": t["amount"],
				"budget": t["budget"],
				"progress": round(calc.pct(t["earned"], t["budget"]), 1) if t["budget"] else None,
				"earned": t["earned"],
				"actual": t["actual"],
				"committed": t["committed"],
				"cost_variance": figures["cost_variance"],
				"cpi": figures["cpi"],
				"eac": calc.money(t["eac"]),
				"vac": calc.money(t["budget"] - t["eac"]),
			}
		)
	return columns(), data, None, chart(bills), summary(rows)


def columns():
	currency = {"fieldtype": "Currency", "width": 125}
	return [
		{
			"fieldname": "boq_item",
			"label": _("BOQ Item"),
			"fieldtype": "Link",
			"options": "BOQ Item",
			"width": 150,
		},
		{"fieldname": "item_no", "label": _("Item No."), "fieldtype": "Data", "width": 110},
		{"fieldname": "description", "label": _("Description"), "fieldtype": "Data", "width": 220},
		{"fieldname": "uom", "label": _("Unit"), "fieldtype": "Data", "width": 60},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 80},
		{"fieldname": "amount", "label": _("Contract Amount"), **currency},
		{"fieldname": "budget", "label": _("Budget (BAC)"), **currency},
		{"fieldname": "progress", "label": _("% Done"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "earned", "label": _("Earned Value"), **currency},
		{"fieldname": "actual", "label": _("Actual Cost"), **currency},
		{"fieldname": "committed", "label": _("Committed"), **currency},
		{"fieldname": "cost_variance", "label": _("Cost Variance"), **currency},
		{"fieldname": "cpi", "label": _("CPI"), "fieldtype": "Float", "precision": 2, "width": 70},
		{"fieldname": "eac", "label": _("Forecast (EAC)"), **currency},
		{"fieldname": "vac", "label": _("Variance at Completion"), **currency},
	]


def chart(bills):
	if not bills:
		return None
	labels = sorted(bills, key=calc.item_no_key)
	return {
		"data": {
			"labels": [_("Bill {0}").format(b) for b in labels],
			"datasets": [
				{"name": _("Budget"), "values": [calc.money(bills[b]["budget"]) for b in labels]},
				{"name": _("Earned Value"), "values": [calc.money(bills[b]["earned"]) for b in labels]},
				{"name": _("Actual Cost"), "values": [calc.money(bills[b]["actual"]) for b in labels]},
			],
		},
		"type": "bar",
		"colors": ["#94a3b8", "#2563eb", "#dc2626"],
		"fieldtype": "Currency",
	}


def summary(rows):
	bac = sum(flt(r["budget"]) for r in rows)
	ev = sum(flt(r["earned"]) for r in rows)
	ac = sum(flt(r["actual"]) for r in rows)
	figures = calc.evm(bac, ev, ac)
	cpi = figures["cpi"]
	return [
		{"label": _("Budget (BAC)"), "value": bac, "datatype": "Currency"},
		{"label": _("Earned Value"), "value": ev, "datatype": "Currency"},
		{"label": _("Actual Cost"), "value": ac, "datatype": "Currency"},
		{
			"label": _("CPI"),
			"value": cpi if cpi is not None else "-",
			"datatype": "Float" if cpi is not None else "Data",
			"indicator": "Green" if (cpi or 1) >= 1 else "Red",
		},
		{"label": _("Forecast at Completion"), "value": figures["eac"], "datatype": "Currency"},
		{
			"label": _("Variance at Completion"),
			"value": figures["vac"],
			"datatype": "Currency",
			"indicator": "Green" if figures["vac"] >= 0 else "Red",
		},
	]
