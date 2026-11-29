# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate, nowdate

from build_track.utils import calculations as calc
from build_track.utils.boq import progress_values, refresh_boq_totals

# fields frozen once the BOQ is approved (changes go through a Variation Order)
CONTRACT_FIELDS = ("bill_no", "description", "uom", "original_qty", "rate", "item_type")

# documents that point at a BOQ item: (doctype, field, label)
REFERENCES = (
	("Site Daily Progress", "boq_item", "Site Daily Report"),
	("Site Daily Photo", "boq_item", "Site Daily Report"),
	("Interim Payment Certificate Item", "boq_item", "Interim Payment Certificate"),
	("Subcontract Item", "boq_item", "Subcontract"),
	("Subcontract Payment Certificate Item", "boq_item", "Subcontract Payment Certificate"),
	("Variation Order Item", "boq_item", "Variation Order"),
	("Material Request Item", "bt_boq_item", "Material Request"),
	("Purchase Order Item", "bt_boq_item", "Purchase Order"),
	("Purchase Receipt Item", "bt_boq_item", "Purchase Receipt"),
	("Purchase Invoice Item", "bt_boq_item", "Purchase Invoice"),
	("Stock Entry Detail", "bt_boq_item", "Stock Entry"),
	("Journal Entry Account", "bt_boq_item", "Journal Entry"),
)


class BOQItem(Document):
	def autoname(self):
		self.item_no = (self.item_no or "").strip()
		project = frappe.db.get_value("BOQ", self.boq, "construction_project")
		self.name = f"{project}-{self.item_no}"

	def validate(self):
		self.item_no = (self.item_no or "").strip()
		if not calc.valid_item_no(self.item_no):
			frappe.throw(
				_("Item No. {0} may only contain letters, digits, dots and dashes.").format(
					frappe.bold(self.item_no)
				)
			)
		self.validate_bill()
		self.validate_lock()
		self.validate_dates()
		if flt(self.original_qty) < 0 or flt(self.rate) < 0:
			frappe.throw(_("Quantity and rate cannot be negative."))
		self.qty = flt(flt(self.original_qty) + flt(self.variation_qty), 3)
		if self.qty < 0:
			frappe.throw(_("The variations would make the quantity negative."))
		self.amount = calc.money(self.qty * flt(self.rate))
		self.calculate_budget()
		self.update(progress_values(self.as_dict()))

	def validate_bill(self):
		bills = frappe.get_all("BOQ Bill", filters={"parent": self.boq, "parenttype": "BOQ"}, pluck="bill_no")
		if self.bill_no not in bills:
			frappe.throw(
				_("Bill {0} is not in {1}. Add it to the BOQ's bills first.").format(
					frappe.bold(self.bill_no), self.boq
				)
			)

	def validate_lock(self):
		if (
			self.flags.get("from_variation_order")
			or frappe.db.get_value("BOQ", self.boq, "status") == "Draft"
		):
			return
		if self.is_new():
			frappe.throw(_("The BOQ is approved. Add new items through a Variation Order."))
		before = self.get_doc_before_save()
		changed = [
			_(self.meta.get_label(f))
			for f in CONTRACT_FIELDS
			if before and _differs(before.get(f), self.get(f))
		]
		if changed:
			frappe.throw(
				_("The BOQ is approved, so {0} can only change through a Variation Order.").format(
					", ".join(changed)
				)
			)

	def validate_dates(self):
		if (
			self.planned_start
			and self.planned_end
			and getdate(self.planned_end) < getdate(self.planned_start)
		):
			frappe.throw(_("Planned Finish cannot be before Planned Start."))

	def calculate_budget(self):
		for row in self.resources:
			if row.resource_type == "Labour" and row.labour_trade and not flt(row.rate):
				row.rate = flt(frappe.db.get_value("Labour Trade", row.labour_trade, "hourly_rate"))
			if row.item_code and not row.description:
				row.description = frappe.get_cached_value("Item", row.item_code, "item_name")
			if row.item_code and not row.uom:
				row.uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
			if flt(row.qty_per_unit) < 0 or flt(row.rate) < 0 or flt(row.wastage_percent) < 0:
				frappe.throw(
					_("Row {0}: resource quantities, rates and wastage cannot be negative.").format(row.idx)
				)
			row.update(calc.resource_line(row.qty_per_unit, row.rate, row.wastage_percent, self.qty))
		build_up = calc.cost_build_up([r.as_dict() for r in self.resources], self.qty)
		self.budget_rate = build_up["budget_rate"]
		self.budget_amount = build_up["budget_amount"]
		for kind, amount in build_up["by_type"].items():
			self.set(f"{kind.lower()}_budget", amount)
		self.margin_amount = calc.money(flt(self.amount) - flt(self.budget_amount))
		self.margin_percent = round(calc.pct(self.margin_amount, self.amount), 2)

	def on_update(self):
		if not self.flags.get("skip_boq_refresh"):
			refresh_boq_totals(self.boq)

	def on_trash(self):
		if (
			not self.flags.get("from_variation_order")
			and frappe.db.get_value("BOQ", self.boq, "status") != "Draft"
		):
			frappe.throw(_("Items of an approved BOQ cannot be deleted. Omit them with a Variation Order."))
		used = references(self.name)
		if used:
			frappe.throw(
				_("{0} is used in {1}.").format(
					self.name, ", ".join(f"{_(label)} {name}" for label, name in used[:5])
				)
			)

	def after_delete(self):
		refresh_boq_totals(self.boq)

	@frappe.whitelist()
	def make_material_request(self):
		"""Draft Material Request for this item's material resources not requested yet."""
		self.check_permission("read")
		from build_track.utils.settings import get_settings

		materials = [r for r in self.resources if r.resource_type == "Material" and r.item_code]
		if not materials:
			frappe.throw(_("Add material resources with an Item to the cost build-up first."))
		project = frappe.db.get_value(
			"Construction Project", self.construction_project, ["company", "project"], as_dict=True
		)
		warehouse = get_settings().material_warehouse
		if not warehouse or frappe.db.get_value("Warehouse", warehouse, "company") != project.company:
			frappe.throw(
				_("Set the Material Request Warehouse (of {0}) in BuildTrack Settings.").format(
					project.company
				)
			)
		requested = dict(
			frappe.db.sql(
				"""select mri.item_code, sum(mri.stock_qty) from `tabMaterial Request Item` mri
				join `tabMaterial Request` mr on mr.name = mri.parent
				where mr.docstatus < 2 and mri.bt_boq_item = %s group by mri.item_code""",
				self.name,
			)
		)
		schedule = getdate(self.planned_start) if self.planned_start else getdate(add_days(nowdate(), 7))
		schedule = max(schedule, getdate(nowdate()))
		mr = frappe.new_doc("Material Request")
		mr.material_request_type = "Purchase"
		mr.company = project.company
		mr.transaction_date = nowdate()
		mr.schedule_date = schedule
		mr.set_warehouse = warehouse
		for row in materials:
			qty = flt(row.total_qty) - flt(requested.get(row.item_code))
			if qty <= 0:
				continue
			item = frappe.get_cached_value(
				"Item", row.item_code, ["item_name", "description", "stock_uom"], as_dict=True
			)
			mr.append(
				"items",
				{
					"item_code": row.item_code,
					"item_name": item.item_name,
					"description": item.description or item.item_name,
					"qty": flt(qty, 3),
					"uom": item.stock_uom,
					"stock_uom": item.stock_uom,
					"conversion_factor": 1,
					"schedule_date": schedule,
					"warehouse": warehouse,
					"project": project.project,
					"bt_boq_item": self.name,
					"bt_cost_type": "Material",
				},
			)
		if not mr.get("items"):
			frappe.throw(_("All material resources of {0} have already been requested.").format(self.name))
		mr.flags.ignore_permissions = True
		mr.insert()
		return mr.name


def _differs(old, new) -> bool:
	if isinstance(old, int | float) or isinstance(new, int | float):
		return abs(flt(old) - flt(new)) > 1e-9
	return (old or "") != (new or "")


def references(boq_item: str) -> list[tuple[str, str]]:
	"""(document type, name) of documents that use a BOQ item."""
	found = []
	for doctype, field, label in REFERENCES:
		if not frappe.get_meta(doctype).has_field(field):
			continue
		parent = frappe.db.get_value(doctype, {field: boq_item}, "parent")
		if parent:
			found.append((label, parent))
	return found
