# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate

from build_track.contract_billing.doctype.subcontract.subcontract import refresh_subcontract
from build_track.utils import calculations as calc
from build_track.utils.accounting import create_spc_invoice, refresh_certificate_status
from build_track.utils.certificates import (
	apply_figures,
	check_invoice_role,
	create_invoice_safely,
	measure_rows,
	previous_certificate,
	sync_accounting_fields,
	terms_of,
)
from build_track.utils.progress import update_project_rollup


class SubcontractPaymentCertificate(Document):
	def validate(self):
		sub = frappe.get_doc("Subcontract", self.subcontract)
		if sub.docstatus != 1 or sub.status not in ("Active", "Completed"):
			frappe.throw(_("{0} is not an active subcontract.").format(self.subcontract))
		self.supplier, self.supplier_name = sub.supplier, sub.supplier_name
		self.construction_project, self.company, self.project = (
			sub.construction_project,
			sub.company,
			sub.project,
		)
		previous = previous_certificate(
			"Subcontract Payment Certificate", {"subcontract": self.subcontract}, "certificate_no", self.name
		)
		self.certificate_no = (previous.certificate_no if previous else 0) + 1
		self.period_from = add_days(previous.period_to, 1) if previous else sub.start_date
		if getdate(self.period_to) < getdate(self.period_from):
			frappe.throw(
				_(
					"The valuation date must be on or after {0} (the day after the previous certificate)."
				).format(frappe.format(self.period_from, "Date"))
			)
		boq = {
			b.name: b
			for b in frappe.get_all(
				"BOQ Item",
				filters={"name": ("in", [r.boq_item for r in sub.items] or [""])},
				fields=["name", "item_no", "bill_no"],
			)
		}
		contract_rows = {
			r.name: frappe._dict(
				boq_item=r.boq_item,
				item_no=boq[r.boq_item].item_no if r.boq_item in boq else r.boq_item,
				bill_no=boq[r.boq_item].bill_no if r.boq_item in boq else None,
				description=r.description,
				uom=r.uom,
				qty=r.qty,
				rate=r.rate,
			)
			for r in sub.items
		}
		previous_qty = {
			r.subcontract_item: flt(r.cumulative_qty) for r in (previous.items if previous else [])
		}
		if not self.items:
			for key in contract_rows:
				self.append("items", {"subcontract_item": key, "cumulative_qty": previous_qty.get(key, 0)})
		present = {r.subcontract_item for r in self.items}
		for key, qty in previous_qty.items():
			if key not in present and qty:
				self.append("items", {"subcontract_item": key, "cumulative_qty": qty})
		measure_rows(self, contract_rows, previous_qty, allow_over=True, strict_progress=True)
		self.gross_work_to_date = calc.money(sum(flt(r.cumulative_amount) for r in self.items))
		apply_figures(self, self.gross_work_to_date, previous, terms_of(sub, sub.contract_value))
		self.status = "Draft"

	def before_submit(self):
		if not any(flt(r.cumulative_qty) for r in self.items):
			frappe.throw(_("Nothing is measured on this certificate yet."))

	def on_submit(self):
		self.db_set("status", "Certified")
		refresh_subcontract(self.subcontract)
		if flt(self.gross_this_period) > 0:
			create_invoice_safely(create_spc_invoice, self)
		update_project_rollup(self.construction_project)
		sync_accounting_fields(self, "purchase_invoice")

	def before_cancel(self):
		later = frappe.db.get_value(
			"Subcontract Payment Certificate",
			{"subcontract": self.subcontract, "docstatus": 1, "certificate_no": (">", self.certificate_no)},
			"name",
		)
		if later:
			frappe.throw(_("Cancel the later certificate {0} first.").format(frappe.bold(later)))
		if (
			self.purchase_invoice
			and frappe.db.get_value("Purchase Invoice", self.purchase_invoice, "docstatus") == 1
		):
			frappe.throw(_("Cancel Purchase Invoice {0} first.").format(frappe.bold(self.purchase_invoice)))

	def on_cancel(self):
		if (
			self.purchase_invoice
			and frappe.db.get_value("Purchase Invoice", self.purchase_invoice, "docstatus") == 0
		):
			frappe.delete_doc("Purchase Invoice", self.purchase_invoice, ignore_permissions=True)
		refresh_certificate_status(self.doctype, self.name)
		refresh_subcontract(self.subcontract)
		update_project_rollup(self.construction_project)
		sync_accounting_fields(self, "purchase_invoice")

	@frappe.whitelist()
	def create_invoice(self):
		self.check_permission("read")
		check_invoice_role()
		if self.docstatus != 1:
			frappe.throw(_("Submit the certificate first."))
		return create_spc_invoice(self)
