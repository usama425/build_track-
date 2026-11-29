"""Shared logic of client (IPC) and subcontractor payment certificates: numbering, the previous certificate,
the valuation summary and invoice creation that never blocks the certificate itself."""

import frappe
from frappe import _
from frappe.utils import flt

from build_track.utils import calculations as calc

INVOICE_ROLES = {
	"System Manager",
	"Construction Manager",
	"Quantity Surveyor",
	"Accounts User",
	"Accounts Manager",
}
FIGURE_FIELDS = (
	"gross_value_to_date",
	"retention_to_date",
	"advance_recovered_to_date",
	"net_value_to_date",
	"period_to",
)


def previous_certificate(doctype: str, filters: dict, number_field: str, exclude: str | None):
	"""Latest submitted certificate in the series (as a dict), or None."""
	name = frappe.db.get_value(
		doctype,
		{**filters, "docstatus": 1, "name": ("!=", exclude or "")},
		"name",
		order_by=f"{number_field} desc, creation desc",
	)
	return frappe.get_doc(doctype, name) if name else None


def terms_of(source, contract_value) -> dict:
	return {
		"contract_value": flt(contract_value),
		"retention_percent": source.retention_percent,
		"retention_limit_percent": source.retention_limit_percent,
		"advance_amount": source.advance_amount,
		"advance_recovery_percent": source.advance_recovery_percent,
		"recovery_start_percent": source.recovery_start_percent,
		"full_recovery_percent": source.full_recovery_percent,
	}


def apply_figures(doc, gross_value_to_date, previous, terms: dict):
	prev = {f: previous.get(f) for f in FIGURE_FIELDS} if previous else None
	figures = calc.certificate_figures(gross_value_to_date, prev, terms)
	doc.update(figures)
	doc.contract_value = flt(terms.get("contract_value"))


def measure_rows(doc, contract_rows: dict, previous_qty: dict, *, allow_over: bool, strict_progress: bool):
	"""Fill every measured line from the contract (BOQ / subcontract) and the previous certificate.

	contract_rows: key → {qty, rate, item_no, bill_no, description, uom, boq_item}
	previous_qty: key → cumulative quantity on the previous certificate
	"""
	key_field = "subcontract_item" if doc.doctype == "Subcontract Payment Certificate" else "boq_item"
	seen = set()
	warned = False
	for row in doc.items:
		key = row.get(key_field)
		contract = contract_rows.get(key)
		if not contract:
			frappe.throw(_("Row {0}: {1} is not part of the contract.").format(row.idx, row.boq_item or key))
		if key in seen:
			frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, contract.item_no))
		seen.add(key)
		row.update(
			{
				"boq_item": contract.boq_item,
				"item_no": contract.item_no,
				"bill_no": contract.bill_no,
				"description": contract.description,
				"uom": contract.uom,
				"contract_qty": flt(contract.qty),
				"rate": flt(contract.rate),
				"previous_qty": flt(previous_qty.get(key)),
			}
		)
		if row.cumulative_qty is None:
			row.cumulative_qty = row.previous_qty
		if flt(row.cumulative_qty) < 0:
			frappe.throw(_("Row {0}: the quantity to date cannot be negative.").format(row.idx))
		if strict_progress and flt(row.cumulative_qty) < flt(row.previous_qty) - 1e-9:
			frappe.throw(
				_(
					"Row {0}: {1} was already certified up to {2}. The quantity to date cannot go down."
				).format(row.idx, contract.item_no, flt(row.previous_qty, 3))
			)
		if flt(row.cumulative_qty) > flt(contract.qty) + 1e-9:
			if not allow_over:
				frappe.throw(
					_("Row {0}: {1} cannot be certified above its contract quantity ({2}).").format(
						row.idx, contract.item_no, flt(contract.qty, 3)
					)
				)
			if not warned:
				frappe.msgprint(
					_("Some items are measured above their contract quantity (remeasurement)."),
					indicator="orange",
					alert=True,
				)
				warned = True
		row.update(calc.measurement_line(row.rate, row.previous_qty, row.cumulative_qty, row.contract_qty))
	return seen


def create_invoice_safely(create, doc) -> str | None:
	"""Create the certificate's invoice; on failure keep the certificate and explain what to fix."""
	frappe.db.savepoint("buildtrack_invoice")
	try:
		return create(doc)
	except Exception as e:
		frappe.db.rollback(save_point="buildtrack_invoice")
		if hasattr(frappe, "clear_last_message"):
			frappe.clear_last_message()
		frappe.log_error(title=f"BuildTrack: invoice for {doc.name} failed")
		frappe.msgprint(
			_(
				"{0} was certified, but its invoice could not be created: {1}<br>Fix the cause and use <b>Create Invoice</b>."
			).format(doc.name, frappe.utils.strip_html(str(e)) or _("see the Error Log")),
			indicator="orange",
			title=_("Invoice Not Created"),
		)
		return None


def check_invoice_role():
	if not set(frappe.get_roles()) & INVOICE_ROLES:
		frappe.throw(
			_("Only Quantity Surveyors, Construction Managers and Accounts can raise certificate invoices.")
		)


ACCOUNTING_FIELDS = ("status", "invoice_outstanding", "retention_journal_entry", "advance_allocated")


def sync_accounting_fields(doc, invoice_field: str):
	"""Hooks update the certificate in the database while it is being submitted; mirror that on the
	in-memory document so the form shows the invoice and status straight away."""
	values = frappe.db.get_value(doc.doctype, doc.name, [invoice_field, *ACCOUNTING_FIELDS], as_dict=True)
	if values:
		doc.update(values)
