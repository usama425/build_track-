# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from build_track.construction_projects.doctype.boq_item.boq_item import references
from build_track.utils import calculations as calc
from build_track.utils.boq import boq_of_project, refresh_boq_totals
from build_track.utils.progress import sync_erpnext_project, update_project_rollup

STATUS = {0: "Draft", 1: "Approved", 2: "Cancelled"}


class VariationOrder(Document):
	def validate(self):
		self.boq = boq_of_project(self.construction_project)
		if not self.boq or frappe.db.get_value("BOQ", self.boq, "status") != "Approved":
			frappe.throw(
				_("Approve the BOQ of {0} before raising variations.").format(self.construction_project)
			)
		if frappe.db.get_value("Construction Project", self.construction_project, "status") in (
			"Closed",
			"Cancelled",
		):
			frappe.throw(_("{0} is closed.").format(self.construction_project))
		if cint(self.time_extension_days) < 0:
			frappe.throw(_("The time extension cannot be negative."))
		if not self.items:
			frappe.throw(_("Add at least one change."))
		self.validate_items()
		self.status = STATUS[self.docstatus]

	def validate_items(self):
		bills = set(
			frappe.get_all("BOQ Bill", filters={"parent": self.boq, "parenttype": "BOQ"}, pluck="bill_no")
		)
		seen_items, seen_new = set(), set()
		additions = omissions = budget = 0.0
		for row in self.items:
			if row.change_type == "New Item":
				self.validate_new_item(row, bills, seen_new)
			else:
				self.validate_quantity_change(row, seen_items)
			row.amount = calc.money(flt(row.qty) * flt(row.rate))
			row.budget_amount = calc.money(flt(row.qty) * flt(row.budget_rate))
			if row.amount >= 0:
				additions += row.amount
			else:
				omissions -= row.amount
			budget += row.budget_amount
		self.total_additions = calc.money(additions)
		self.total_omissions = calc.money(omissions)
		self.net_change = calc.money(additions - omissions)
		self.budget_impact = calc.money(budget)

	def validate_new_item(self, row, bills, seen):
		if self.docstatus == 0:
			row.boq_item = None
		row.item_no = (row.item_no or "").strip()
		if not calc.valid_item_no(row.item_no):
			frappe.throw(_("Row {0}: enter an Item No. (letters, digits, dots and dashes).").format(row.idx))
		if row.item_no in seen or (
			self.docstatus == 0 and frappe.db.exists("BOQ Item", f"{self.construction_project}-{row.item_no}")
		):
			frappe.throw(
				_("Row {0}: item {1} already exists in the BOQ.").format(row.idx, frappe.bold(row.item_no))
			)
		seen.add(row.item_no)
		if row.bill_no not in bills:
			frappe.throw(
				_("Row {0}: choose one of the BOQ's bills ({1}).").format(row.idx, ", ".join(sorted(bills)))
			)
		if not (row.description and row.uom):
			frappe.throw(_("Row {0}: a new item needs a description and a UOM.").format(row.idx))
		if flt(row.qty) <= 0 or flt(row.rate) < 0:
			frappe.throw(_("Row {0}: a new item needs a positive quantity and a rate.").format(row.idx))

	def validate_quantity_change(self, row, seen):
		if not row.boq_item:
			frappe.throw(_("Row {0}: select the BOQ item to change.").format(row.idx))
		if row.boq_item in seen:
			frappe.throw(_("Row {0}: {1} is changed twice. Combine the rows.").format(row.idx, row.boq_item))
		seen.add(row.boq_item)
		item = frappe.db.get_value(
			"BOQ Item",
			row.boq_item,
			[
				"construction_project",
				"item_no",
				"bill_no",
				"description",
				"uom",
				"rate",
				"qty",
				"certified_qty",
				"budget_rate",
			],
			as_dict=True,
		)
		if not item or item.construction_project != self.construction_project:
			frappe.throw(_("Row {0}: {1} is not in this project's BOQ.").format(row.idx, row.boq_item))
		row.update(
			{
				"item_no": item.item_no,
				"bill_no": item.bill_no,
				"description": item.description,
				"uom": item.uom,
				"rate": item.rate,
				"budget_rate": item.budget_rate,
			}
		)
		if not flt(row.qty):
			frappe.throw(
				_("Row {0}: enter the quantity added (or a negative quantity to omit).").format(row.idx)
			)
		if self.docstatus < 2 and flt(item.qty) + flt(row.qty) < flt(item.certified_qty) - 1e-9:
			frappe.throw(
				_("Row {0}: {1} cannot be omitted below its certified quantity ({2}).").format(
					row.idx, item.item_no, flt(item.certified_qty)
				)
			)

	def before_submit(self):
		last = frappe.db.sql(
			"select max(vo_no) from `tabVariation Order` where construction_project = %s and docstatus = 1",
			self.construction_project,
		)[0][0]
		self.vo_no = cint(last) + 1

	def on_submit(self):
		for row in self.items:
			if row.change_type == "New Item":
				item = frappe.get_doc(
					{
						"doctype": "BOQ Item",
						"boq": self.boq,
						"bill_no": row.bill_no,
						"item_no": row.item_no,
						"description": row.description,
						"uom": row.uom,
						"original_qty": 0,
						"variation_qty": flt(row.qty),
						"rate": flt(row.rate),
						"is_variation": 1,
						"variation_order": self.name,
						"resources": [
							{
								"resource_type": "Other",
								"description": _("Budget from {0}").format(self.name),
								"qty_per_unit": 1,
								"rate": flt(row.budget_rate),
							}
						]
						if flt(row.budget_rate)
						else [],
					}
				)
				item.flags.from_variation_order = True
				item.flags.skip_boq_refresh = True
				item.insert(ignore_permissions=True)
				frappe.db.set_value(
					"Variation Order Item", row.name, "boq_item", item.name, update_modified=False
				)
				row.boq_item = item.name
			else:
				self.change_quantity(row.boq_item, flt(row.qty))
		self.after_change()

	def on_cancel(self):
		for row in self.items:
			if row.change_type == "New Item":
				self.remove_new_item(row)
			else:
				self.change_quantity(row.boq_item, -flt(row.qty))
		self.after_change()

	def change_quantity(self, boq_item: str, delta: float):
		item = frappe.get_doc("BOQ Item", boq_item)
		item.variation_qty = flt(item.variation_qty) + delta
		if flt(item.original_qty) + flt(item.variation_qty) < flt(item.certified_qty) - 1e-9:
			frappe.throw(
				_("{0} would drop below its certified quantity ({1}).").format(
					item.item_no, flt(item.certified_qty)
				)
			)
		item.flags.from_variation_order = True
		item.flags.skip_boq_refresh = True
		item.save(ignore_permissions=True)

	def remove_new_item(self, row):
		if not row.boq_item or not frappe.db.exists("BOQ Item", row.boq_item):
			return
		used = [(label, name) for label, name in references(row.boq_item) if name != self.name]
		if used:
			frappe.throw(
				_(
					"{0} added by this variation is already used in {1}. Omit it with a new Variation Order instead."
				).format(row.boq_item, ", ".join(f"{_(label)} {name}" for label, name in used[:5]))
			)
		frappe.db.set_value("Variation Order Item", row.name, "boq_item", None, update_modified=False)
		item = frappe.get_doc("BOQ Item", row.boq_item)
		item.flags.from_variation_order = True
		item.delete(ignore_permissions=True)

	def after_change(self):
		refresh_boq_totals(self.boq)
		days = frappe.db.sql(
			"select sum(time_extension_days) from `tabVariation Order` where construction_project = %s and docstatus = 1",
			self.construction_project,
		)[0][0]
		project = frappe.get_doc("Construction Project", self.construction_project)
		project.extension_days = cint(days)
		project.set_dates()
		project.db_set(
			{"extension_days": project.extension_days, "revised_end_date": project.revised_end_date},
			update_modified=False,
		)
		sync_erpnext_project(project)
		self.db_set("status", STATUS[self.docstatus], update_modified=False)
		update_project_rollup(self.construction_project)
