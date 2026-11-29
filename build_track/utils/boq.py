"""BOQ roll-ups: bill and BOQ totals, and the progress quantities kept on each BOQ item.

Quantities are always recomputed from the source documents (never incremented), so cancelling and
amending documents can never leave a BOQ item out of step.
"""

import frappe
from frappe.utils import flt

from build_track.utils.calculations import evm, item_no_key, money, pct, progress_fraction


def boq_of_project(construction_project: str) -> str | None:
	return frappe.db.get_value("BOQ", {"construction_project": construction_project}, "name")


def refresh_boq_totals(boq: str):
	"""Bill subtotals and BOQ totals (contract value, variations, budget, margin)."""
	if not boq or not frappe.db.exists("BOQ", boq):
		return
	by_bill = frappe.db.sql(
		"""select bill_no, count(*) as item_count, sum(amount) as amount, sum(budget_amount) as budget_cost,
			sum(original_qty * rate) as original_value, sum(variation_qty * rate) as variation_value
		from `tabBOQ Item` where boq = %s group by bill_no""",
		boq,
		as_dict=True,
	)
	done = {
		r.bill_no: flt(r.done)
		for r in frappe.db.sql(
			"""select bill_no, sum(case when qty > 0 then least(executed_qty / qty, 1) * amount
				when executed_qty > 0 then amount else 0 end) as done
			from `tabBOQ Item` where boq = %s group by bill_no""",
			boq,
			as_dict=True,
		)
	}
	totals = {r.bill_no: r for r in by_bill}
	for row in frappe.get_all(
		"BOQ Bill", filters={"parent": boq, "parenttype": "BOQ"}, fields=["name", "bill_no"]
	):
		t = totals.get(row.bill_no) or frappe._dict()
		frappe.db.set_value(
			"BOQ Bill",
			row.name,
			{
				"item_count": t.get("item_count") or 0,
				"amount": flt(t.get("amount")),
				"budget_cost": flt(t.get("budget_cost")),
				"progress_percent": round(pct(done.get(row.bill_no), t.get("amount")), 2),
			},
			update_modified=False,
		)
	original = sum(flt(r.original_value) for r in by_bill)
	variations = sum(flt(r.variation_value) for r in by_bill)
	revised = sum(flt(r.amount) for r in by_bill)
	budget = sum(flt(r.budget_cost) for r in by_bill)
	frappe.db.set_value(
		"BOQ",
		boq,
		{
			"item_count": sum(r.item_count for r in by_bill),
			"original_contract_value": money(original),
			"variations_value": money(variations),
			"revised_contract_value": money(revised),
			"budget_cost": money(budget),
			"planned_margin": money(revised - budget),
			"planned_margin_percent": round(pct(revised - budget, revised), 2),
		},
		update_modified=False,
	)


def item_status(executed_qty, qty) -> str:
	fraction = progress_fraction(executed_qty, qty)
	if fraction >= 1:
		return "Completed"
	return "In Progress" if flt(executed_qty) > 0 else "Not Started"


def progress_values(item: dict, executed_qty=None) -> dict:
	"""Progress and earned-value fields of a BOQ item, from its quantities and stored costs."""
	executed = flt(item.get("executed_qty") if executed_qty is None else executed_qty)
	fraction = progress_fraction(executed, item.get("qty"))
	earned = money(flt(item.get("budget_amount")) * fraction)
	figures = evm(item.get("budget_amount"), earned, item.get("actual_cost"))
	return {
		"executed_qty": executed,
		"progress_percent": round(fraction * 100, 2),
		"status": item_status(executed, item.get("qty")),
		"earned_value": earned,
		"cost_variance": figures["cost_variance"],
		"cpi": figures["cpi"] or 0,
		"forecast_cost": figures["eac"],
	}


def recompute_executed(boq_items):
	"""Executed quantity = sum of submitted site report progress."""
	boq_items = sorted({b for b in boq_items or [] if b})
	if not boq_items:
		return
	executed = dict(
		frappe.db.sql(
			"""select p.boq_item, sum(p.qty_done) from `tabSite Daily Progress` p
			join `tabSite Daily Report` r on r.name = p.parent
			where r.docstatus = 1 and p.boq_item in %(items)s group by p.boq_item""",
			{"items": tuple(boq_items)},
		)
	)
	boqs = set()
	for item in frappe.get_all(
		"BOQ Item",
		filters={"name": ("in", boq_items)},
		fields=["name", "boq", "qty", "budget_amount", "actual_cost"],
	):
		values = progress_values(item, flt(executed.get(item.name)))
		frappe.db.set_value("BOQ Item", item.name, values, update_modified=False)
		boqs.add(item.boq)
	for boq in boqs:
		refresh_boq_totals(boq)


def recompute_certified(boq_items):
	"""Certified quantity = cumulative quantity on the latest submitted IPC that measures the item."""
	boq_items = sorted({b for b in boq_items or [] if b})
	if not boq_items:
		return
	rows = frappe.db.sql(
		"""select i.boq_item, i.cumulative_qty, i.cumulative_amount from `tabInterim Payment Certificate Item` i
		join `tabInterim Payment Certificate` c on c.name = i.parent
		where c.docstatus = 1 and i.boq_item in %(items)s
		order by c.ipc_no desc, c.creation desc""",
		{"items": tuple(boq_items)},
		as_dict=True,
	)
	latest = {}
	for r in rows:
		latest.setdefault(r.boq_item, r)
	for name in boq_items:
		r = latest.get(name) or frappe._dict()
		frappe.db.set_value(
			"BOQ Item",
			name,
			{
				"certified_qty": flt(r.get("cumulative_qty")),
				"certified_amount": flt(r.get("cumulative_amount")),
			},
			update_modified=False,
		)


def recompute_subcontracted(boq_items):
	boq_items = sorted({b for b in boq_items or [] if b})
	if not boq_items:
		return
	qty = dict(
		frappe.db.sql(
			"""select i.boq_item, sum(i.qty) from `tabSubcontract Item` i
			join `tabSubcontract` s on s.name = i.parent
			where s.docstatus = 1 and s.status != 'Cancelled' and i.boq_item in %(items)s group by i.boq_item""",
			{"items": tuple(boq_items)},
		)
	)
	for name in boq_items:
		frappe.db.set_value("BOQ Item", name, "subcontracted_qty", flt(qty.get(name)), update_modified=False)


def get_boq_lines(boq: str) -> list[dict]:
	"""BOQ items grouped by bill in natural item order (used by the BOQ form and print format)."""
	bills = frappe.get_all(
		"BOQ Bill", filters={"parent": boq, "parenttype": "BOQ"}, fields=["bill_no", "title"], order_by="idx"
	)
	items = frappe.get_all(
		"BOQ Item",
		filters={"boq": boq},
		fields=[
			"name",
			"bill_no",
			"item_no",
			"item_type",
			"description",
			"uom",
			"original_qty",
			"variation_qty",
			"qty",
			"rate",
			"amount",
			"budget_amount",
			"progress_percent",
			"certified_amount",
			"is_variation",
		],
	)
	items.sort(key=lambda i: item_no_key(i.item_no))
	grouped = []
	for bill in bills:
		lines = [i for i in items if i.bill_no == bill.bill_no]
		grouped.append(
			{
				"bill_no": bill.bill_no,
				"title": bill.title,
				"items": lines,
				"amount": money(sum(flt(i.amount) for i in lines)),
				"budget": money(sum(flt(i.budget_amount) for i in lines)),
			}
		)
	return grouped
