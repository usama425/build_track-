"""Actual and committed costs from ERPNext.

* Project actual cost: every expense posted to the ERPNext project in the General Ledger.
* BOQ item actual cost: ERPNext lines tagged with the BOQ item (custom field ``bt_boq_item``):
  Purchase Invoice lines booked to expense accounts, Material Issues from stock (less Material Receipts
  back into stock) and Journal Entry lines on expense accounts.
* Commitments: open Purchase Orders (not yet billed) and the uncertified balance of active subcontracts.
"""

from collections import defaultdict

import frappe
from frappe.utils import flt, getdate, now_datetime

from build_track.utils.boq import progress_values
from build_track.utils.calculations import COST_TYPES


def _tuple(values) -> tuple:
	return tuple(sorted({v for v in values if v})) or ("",)


def actual_costs_by_item(boq_items) -> dict:
	"""{boq_item: {cost type: amount}} from tagged ERPNext documents."""
	items = _tuple(boq_items)
	result = defaultdict(lambda: defaultdict(float))
	rows = frappe.db.sql(
		"""select pii.bt_boq_item as boq_item, pii.bt_cost_type as cost_type, coalesce(i.is_stock_item, 0) as is_stock,
			sum(pii.base_net_amount) as amount
		from `tabPurchase Invoice Item` pii
		join `tabPurchase Invoice` pi on pi.name = pii.parent
		join `tabAccount` acc on acc.name = pii.expense_account
		left join `tabItem` i on i.name = pii.item_code
		where pi.docstatus = 1 and pii.bt_boq_item in %(items)s and acc.root_type = 'Expense'
		group by pii.bt_boq_item, pii.bt_cost_type, i.is_stock_item""",
		{"items": items},
		as_dict=True,
	)
	rows += frappe.db.sql(
		"""select sed.bt_boq_item as boq_item, sed.bt_cost_type as cost_type, 1 as is_stock,
			sum(case when se.purpose = 'Material Receipt' then -sed.amount else sed.amount end) as amount
		from `tabStock Entry Detail` sed
		join `tabStock Entry` se on se.name = sed.parent
		where se.docstatus = 1 and se.purpose in ('Material Issue', 'Material Receipt')
			and sed.bt_boq_item in %(items)s
		group by sed.bt_boq_item, sed.bt_cost_type""",
		{"items": items},
		as_dict=True,
	)
	rows += frappe.db.sql(
		"""select jea.bt_boq_item as boq_item, jea.bt_cost_type as cost_type, 0 as is_stock,
			sum(jea.debit - jea.credit) as amount
		from `tabJournal Entry Account` jea
		join `tabJournal Entry` je on je.name = jea.parent
		join `tabAccount` acc on acc.name = jea.account
		where je.docstatus = 1 and jea.bt_boq_item in %(items)s and acc.root_type = 'Expense'
		group by jea.bt_boq_item, jea.bt_cost_type""",
		{"items": items},
		as_dict=True,
	)
	for r in rows:
		cost_type = r.cost_type if r.cost_type in COST_TYPES else ("Material" if r.is_stock else "Other")
		result[r.boq_item][cost_type] += flt(r.amount)
	return result


def committed_costs_by_item(boq_items) -> dict:
	items = _tuple(boq_items)
	committed = defaultdict(float)
	for boq_item, amount in frappe.db.sql(
		"""select poi.bt_boq_item, sum(greatest(poi.base_net_amount - poi.billed_amt * po.conversion_rate, 0))
		from `tabPurchase Order Item` poi
		join `tabPurchase Order` po on po.name = poi.parent
		where po.docstatus = 1 and po.status not in ('Closed', 'Completed') and poi.bt_boq_item in %(items)s
		group by poi.bt_boq_item""",
		{"items": items},
	):
		committed[boq_item] += flt(amount)
	for boq_item, amount in frappe.db.sql(
		"""select si.boq_item, sum(greatest(si.amount - si.certified_amount, 0))
		from `tabSubcontract Item` si
		join `tabSubcontract` s on s.name = si.parent
		where s.docstatus = 1 and s.status = 'Active' and si.boq_item in %(items)s
		group by si.boq_item""",
		{"items": items},
	):
		committed[boq_item] += flt(amount)
	return committed


def refresh_item_costs(construction_project: str) -> dict:
	"""Store actual / committed cost and earned value on every BOQ item of a project. Returns totals by type."""
	items = frappe.get_all(
		"BOQ Item",
		filters={"construction_project": construction_project},
		fields=["name", "qty", "budget_amount", "executed_qty", "actual_cost", "committed_cost"],
	)
	names = [i.name for i in items]
	actual = actual_costs_by_item(names)
	committed = committed_costs_by_item(names)
	by_type = dict.fromkeys(COST_TYPES, 0.0)
	stamp = now_datetime()
	for item in items:
		costs = actual.get(item.name) or {}
		for kind, amount in costs.items():
			by_type[kind] += amount
		item.actual_cost = sum(costs.values())
		values = progress_values(item)
		values.update(
			{
				"actual_cost": flt(item.actual_cost, 2),
				"committed_cost": flt(committed.get(item.name), 2),
				"last_cost_update": stamp,
			}
		)
		frappe.db.set_value("BOQ Item", item.name, values, update_modified=False)
	return by_type


def project_ledger_cost(erp_project: str | None, upto=None) -> float:
	"""All expenses posted to the ERPNext project (purchases, stock issues, payroll, journals...)."""
	if not erp_project:
		return 0.0
	conditions, values = "", {"project": erp_project}
	if upto:
		conditions = " and gle.posting_date <= %(upto)s"
		values["upto"] = getdate(upto)
	return flt(
		frappe.db.sql(
			f"""select sum(gle.debit - gle.credit) from `tabGL Entry` gle
			join `tabAccount` acc on acc.name = gle.account
			where gle.project = %(project)s and gle.is_cancelled = 0 and acc.root_type = 'Expense'{conditions}""",
			values,
		)[0][0]
	)


def ledger_cost_events(erp_project: str | None) -> list[tuple]:
	"""(posting date, expense) pairs for the S-curve."""
	if not erp_project:
		return []
	return frappe.db.sql(
		"""select gle.posting_date, sum(gle.debit - gle.credit) from `tabGL Entry` gle
		join `tabAccount` acc on acc.name = gle.account
		where gle.project = %s and gle.is_cancelled = 0 and acc.root_type = 'Expense'
		group by gle.posting_date""",
		erp_project,
	)


def budget_by_type(construction_project: str) -> dict:
	row = frappe.db.sql(
		"""select sum(material_budget), sum(labour_budget), sum(equipment_budget), sum(subcontract_budget),
			sum(other_budget) from `tabBOQ Item` where construction_project = %s""",
		construction_project,
	)[0]
	return {kind: flt(value) for kind, value in zip(COST_TYPES, row, strict=True)}
