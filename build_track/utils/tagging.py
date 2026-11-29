"""Validation for ERPNext lines charged to a BOQ item (custom field ``bt_boq_item``).

Runs on Material Request, Purchase Order, Purchase Receipt, Purchase Invoice, Stock Entry and Journal Entry. A tagged line
always carries the BOQ item's ERPNext project (so the General Ledger and the BOQ agree), and gets a
default cost type when none is chosen.
"""

import frappe
from frappe import _

from build_track.utils.calculations import COST_TYPES

ROW_FIELDS = {
	"Purchase Order": "items",
	"Purchase Receipt": "items",
	"Purchase Invoice": "items",
	"Material Request": "items",
	"Stock Entry": "items",
	"Journal Entry": "accounts",
}


def validate_boq_tags(doc, method=None):
	rows = [r for r in doc.get(ROW_FIELDS.get(doc.doctype, "items")) or [] if r.get("bt_boq_item")]
	if not rows:
		return
	items = {
		i.name: i
		for i in frappe.get_all(
			"BOQ Item",
			filters={"name": ("in", list({r.bt_boq_item for r in rows}))},
			fields=["name", "project", "construction_project"],
		)
	}
	header_project = doc.get("project")
	for row in rows:
		item = items.get(row.bt_boq_item)
		if not item:
			frappe.throw(_("Row {0}: BOQ Item {1} does not exist.").format(row.idx, row.bt_boq_item))
		project = item.project
		if not project:
			frappe.throw(
				_("Row {0}: Construction Project {1} has no ERPNext Project yet.").format(
					row.idx, item.construction_project
				)
			)
		if row.meta.has_field("project"):
			if row.get("project") and row.project != project:
				frappe.throw(
					_("Row {0}: BOQ Item {1} belongs to project {2}, but the row is charged to {3}.").format(
						row.idx, row.bt_boq_item, project, row.project
					)
				)
			row.project = project
		elif header_project and header_project != project:
			frappe.throw(
				_("Row {0}: BOQ Item {1} belongs to project {2}, not {3}.").format(
					row.idx, row.bt_boq_item, project, header_project
				)
			)
		if doc.doctype == "Journal Entry":
			root_type = frappe.get_cached_value("Account", row.account, "root_type")
			if root_type != "Expense":
				frappe.throw(
					_("Row {0}: only expense accounts can be charged to a BOQ item ({1} is not one).").format(
						row.idx, row.account
					)
				)
		if row.get("bt_cost_type") not in COST_TYPES:
			row.bt_cost_type = _default_cost_type(doc, row)


def _default_cost_type(doc, row) -> str:
	if doc.doctype == "Stock Entry":
		return "Material"
	if doc.doctype == "Journal Entry":
		return "Other"
	if row.get("item_code") and frappe.get_cached_value("Item", row.item_code, "is_stock_item"):
		return "Material"
	return "Other"
