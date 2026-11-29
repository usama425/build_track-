# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from build_track.utils import calculations as calc
from build_track.utils.boq import recompute_subcontracted
from build_track.utils.progress import update_project_rollup
from build_track.utils.settings import copy_terms

PERCENT_FIELDS = (
	"retention_percent",
	"retention_limit_percent",
	"advance_recovery_percent",
	"recovery_start_percent",
	"full_recovery_percent",
)
STATUS_FLOW = {"Active": ("Completed",), "Completed": ("Active", "Closed"), "Closed": ()}


class Subcontract(Document):
	def before_insert(self):
		copy_terms(self)

	def validate(self):
		project_status = frappe.db.get_value("Construction Project", self.construction_project, "status")
		if self.is_new() and project_status in ("Closed", "Cancelled"):
			frappe.throw(_("{0} is closed.").format(self.construction_project))
		if self.end_date and getdate(self.end_date) < getdate(self.start_date):
			frappe.throw(_("The end date cannot be before the start date."))
		for field in PERCENT_FIELDS:
			if not 0 <= flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 0 and 100.").format(_(self.meta.get_label(field))))
		if flt(self.advance_amount) < 0:
			frappe.throw(_("The advance cannot be negative."))
		self.validate_items()
		if self.docstatus == 0:
			self.status = "Draft"

	def validate_items(self):
		seen = set()
		total = 0.0
		for row in self.items:
			item = frappe.db.get_value(
				"BOQ Item",
				row.boq_item,
				["construction_project", "item_no", "description", "uom", "rate", "qty", "subcontracted_qty"],
				as_dict=True,
			)
			if not item or item.construction_project != self.construction_project:
				frappe.throw(_("Row {0}: {1} is not in this project's BOQ.").format(row.idx, row.boq_item))
			if row.boq_item in seen:
				frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, item.item_no))
			seen.add(row.boq_item)
			if flt(row.qty) <= 0 or flt(row.rate) < 0:
				frappe.throw(_("Row {0}: enter a quantity above zero and a rate.").format(row.idx))
			row.description = row.description or item.description
			row.uom = item.uom
			row.boq_rate = item.rate
			row.amount = calc.money(flt(row.qty) * flt(row.rate))
			total += row.amount
			if self.docstatus == 0 and flt(item.subcontracted_qty) + flt(row.qty) > flt(item.qty) + 1e-9:
				frappe.msgprint(
					_("{0}: {1} would be subcontracted against a BOQ quantity of {2}.").format(
						item.item_no, flt(item.subcontracted_qty) + flt(row.qty), flt(item.qty)
					),
					indicator="orange",
					alert=True,
				)
		self.contract_value = calc.money(total)

	def on_submit(self):
		self.db_set("status", "Active")
		recompute_subcontracted([r.boq_item for r in self.items])
		update_project_rollup(self.construction_project)

	def before_cancel(self):
		certificate = frappe.db.get_value(
			"Subcontract Payment Certificate", {"subcontract": self.name, "docstatus": 1}, "name"
		)
		if certificate:
			frappe.throw(
				_("Cancel the payment certificates of this subcontract first ({0}).").format(certificate)
			)

	def on_cancel(self):
		self.db_set("status", "Cancelled")
		recompute_subcontracted([r.boq_item for r in self.items])
		update_project_rollup(self.construction_project)

	@frappe.whitelist()
	def set_status(self, status: str):
		self.check_permission("write")
		if self.docstatus != 1 or status not in STATUS_FLOW.get(self.status, ()):
			frappe.throw(_("A subcontract cannot move from {0} to {1}.").format(_(self.status), _(status)))
		self.db_set("status", status)
		update_project_rollup(self.construction_project)
		return status


def refresh_subcontract(name: str | None):
	"""Certified, retention, advance and invoiced figures on the subcontract and its lines."""
	if not name or not frappe.db.exists("Subcontract", name):
		return
	latest = (
		frappe.db.get_value(
			"Subcontract Payment Certificate",
			{"subcontract": name, "docstatus": 1},
			["name", "gross_value_to_date", "retention_to_date", "advance_recovered_to_date"],
			as_dict=True,
			order_by="certificate_no desc",
		)
		or frappe._dict()
	)
	lines = {}
	if latest.get("name"):
		for r in frappe.get_all(
			"Subcontract Payment Certificate Item",
			filters={"parent": latest.name, "parenttype": "Subcontract Payment Certificate"},
			fields=["subcontract_item", "cumulative_qty", "cumulative_amount"],
		):
			lines[r.subcontract_item] = r
	for row in frappe.get_all(
		"Subcontract Item", filters={"parent": name, "parenttype": "Subcontract"}, pluck="name"
	):
		r = lines.get(row) or frappe._dict()
		frappe.db.set_value(
			"Subcontract Item",
			row,
			{
				"certified_qty": flt(r.get("cumulative_qty")),
				"certified_amount": flt(r.get("cumulative_amount")),
			},
			update_modified=False,
		)
	invoiced = flt(
		frappe.db.sql(
			"""select sum(pi.base_net_total) from `tabPurchase Invoice` pi
			join `tabSubcontract Payment Certificate` c on c.name = pi.bt_subcontract_payment_certificate
			where pi.docstatus = 1 and c.subcontract = %s""",
			name,
		)[0][0]
	)
	released = flt(
		frappe.db.sql(
			"""select sum(release_amount) from `tabRetention Release`
			where subcontract = %s and release_for = 'Subcontractor' and docstatus = 1""",
			name,
		)[0][0]
	)
	contract_value = flt(frappe.db.get_value("Subcontract", name, "contract_value"))
	certified = flt(latest.get("gross_value_to_date"))
	frappe.db.set_value(
		"Subcontract",
		name,
		{
			"certified_to_date": certified,
			"retention_held": calc.money(max(flt(latest.get("retention_to_date")) - released, 0)),
			"advance_recovered": flt(latest.get("advance_recovered_to_date")),
			"invoiced_to_date": calc.money(invoiced),
			"percent_complete": round(calc.pct(certified, contract_value, cap=100), 2),
		},
		update_modified=False,
	)


@frappe.whitelist()
def get_boq_items(construction_project: str, bill_no: str | None = None):
	"""BOQ items with the quantity not yet subcontracted, for the 'Add BOQ Items' picker."""
	frappe.has_permission("Construction Project", "read", construction_project, throw=True)
	filters = {"construction_project": construction_project}
	if bill_no:
		filters["bill_no"] = bill_no
	rows = frappe.get_all(
		"BOQ Item",
		filters=filters,
		fields=[
			"name",
			"bill_no",
			"item_no",
			"description",
			"uom",
			"qty",
			"rate",
			"budget_rate",
			"subcontract_budget",
			"subcontracted_qty",
		],
	)
	rows.sort(key=lambda r: calc.item_no_key(r.item_no))
	for r in rows:
		r.open_qty = max(flt(r.qty) - flt(r.subcontracted_qty), 0)
		r.suggested_rate = calc.money(flt(r.subcontract_budget) / flt(r.qty)) if flt(r.qty) else 0
	return rows
