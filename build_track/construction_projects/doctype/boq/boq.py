# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from build_track.utils.boq import get_boq_lines, refresh_boq_totals
from build_track.utils.progress import update_project_rollup

APPROVER_ROLES = {"System Manager", "Construction Manager", "Quantity Surveyor"}


class BOQ(Document):
	def autoname(self):
		self.name = f"BOQ-{self.construction_project}"

	def validate(self):
		self.validate_bills()
		if not self.is_new():
			self.update_totals()

	def validate_bills(self):
		seen = set()
		for row in self.bills:
			row.bill_no = (row.bill_no or "").strip()
			row.title = (row.title or "").strip()
			if row.bill_no in seen:
				frappe.throw(_("Bill {0} is listed twice.").format(row.bill_no))
			seen.add(row.bill_no)
		if self.is_new():
			return
		used = set(frappe.get_all("BOQ Item", filters={"boq": self.name}, pluck="bill_no", distinct=True))
		missing = sorted(used - seen)
		if missing:
			frappe.throw(
				_(
					"Bill(s) {0} still have BOQ items. Move or delete the items before removing the bill."
				).format(", ".join(missing))
			)

	def update_totals(self):
		"""Totals are kept by the BOQ items; read them back so a save never overwrites them with stale values."""
		refresh_boq_totals(self.name)
		saved = frappe.db.get_value(
			"BOQ",
			self.name,
			[
				"item_count",
				"original_contract_value",
				"variations_value",
				"revised_contract_value",
				"budget_cost",
				"planned_margin",
				"planned_margin_percent",
			],
			as_dict=True,
		)
		self.update(saved)
		bill_values = {
			r.bill_no: r
			for r in frappe.get_all(
				"BOQ Bill",
				filters={"parent": self.name, "parenttype": "BOQ"},
				fields=["bill_no", "item_count", "amount", "budget_cost", "progress_percent"],
			)
		}
		for row in self.bills:
			values = bill_values.get(row.bill_no)
			if values:
				row.update(
					{k: values[k] for k in ("item_count", "amount", "budget_cost", "progress_percent")}
				)

	def on_trash(self):
		if self.status != "Draft":
			frappe.throw(_("An approved BOQ cannot be deleted."))
		if frappe.db.exists("BOQ Item", {"boq": self.name}) and not self.flags.get("from_project"):
			frappe.throw(_("Delete the BOQ items first, or delete the construction project."))

	@frappe.whitelist()
	def get_lines(self):
		self.check_permission("read")
		return get_boq_lines(self.name)

	@frappe.whitelist()
	def approve(self):
		self.check_permission("write")
		if not set(frappe.get_roles()) & APPROVER_ROLES:
			frappe.throw(_("Only a Construction Manager or Quantity Surveyor can approve a BOQ."))
		if self.status != "Draft":
			frappe.throw(_("Only a draft BOQ can be approved."))
		items = frappe.get_all(
			"BOQ Item", filters={"boq": self.name}, fields=["name", "item_no", "qty", "rate", "uom"]
		)
		if not items:
			frappe.throw(_("Add BOQ items before approving the BOQ."))
		bad = [i.item_no for i in items if flt(i.qty) <= 0 or flt(i.rate) < 0 or not i.uom]
		if bad:
			frappe.throw(
				_("These items need a quantity above zero, a rate and a UOM: {0}").format(", ".join(bad[:20]))
			)
		self.status = "Approved"
		self.approved_by = frappe.session.user
		self.approved_on = now_datetime()
		self.save()
		update_project_rollup(self.construction_project)
		return self.status

	@frappe.whitelist()
	def reopen(self):
		self.check_permission("write")
		if "Construction Manager" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
			frappe.throw(_("Only a Construction Manager can reopen an approved BOQ."))
		if self.status != "Approved":
			frappe.throw(_("Only an approved BOQ can be reopened."))
		for doctype in ("Variation Order", "Interim Payment Certificate"):
			if frappe.db.exists(doctype, {"construction_project": self.construction_project, "docstatus": 1}):
				frappe.throw(
					_("The BOQ cannot be reopened because submitted {0} records exist.").format(_(doctype))
				)
		self.status = "Draft"
		self.approved_by = None
		self.approved_on = None
		self.save()
		return self.status
