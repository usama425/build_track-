# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate

from build_track.utils import calculations as calc
from build_track.utils.accounting import create_ipc_invoice, refresh_certificate_status
from build_track.utils.boq import boq_of_project, recompute_certified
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


class InterimPaymentCertificate(Document):
	def validate(self):
		project = frappe.get_doc("Construction Project", self.construction_project)
		if project.status in ("Closed", "Cancelled"):
			frappe.throw(_("{0} is {1}.").format(project.name, _(project.status).lower()))
		boq = boq_of_project(project.name)
		if not boq or frappe.db.get_value("BOQ", boq, "status") != "Approved":
			frappe.throw(_("Approve the BOQ of {0} before certifying work.").format(project.name))
		self.customer, self.company, self.project = project.customer, project.company, project.project
		previous = self.get_previous()
		self.ipc_no = (previous.ipc_no if previous else 0) + 1
		self.period_from = add_days(previous.period_to, 1) if previous else project.start_date
		if getdate(self.period_to) < getdate(self.period_from):
			frappe.throw(
				_(
					"The valuation date must be on or after {0} (the day after the previous certificate)."
				).format(frappe.format(self.period_from, "Date"))
			)
		if flt(self.materials_on_site) < 0:
			frappe.throw(_("Materials on site cannot be negative."))
		if not self.items:
			self.fill_items(previous)
		self.keep_previous_rows(previous)
		self.calculate(project, boq, previous)
		self.status = "Draft"

	def get_previous(self):
		return previous_certificate(
			"Interim Payment Certificate",
			{"construction_project": self.construction_project},
			"ipc_no",
			self.name,
		)

	def boq_rows(self) -> dict:
		rows = frappe.get_all(
			"BOQ Item",
			filters={"construction_project": self.construction_project},
			fields=[
				"name",
				"item_no",
				"bill_no",
				"description",
				"uom",
				"qty",
				"rate",
				"executed_qty",
				"certified_qty",
			],
		)
		return {r.name: frappe._dict(r, boq_item=r.name) for r in rows}

	def fill_items(self, previous=None):
		"""Every BOQ item with work done or certified, quantity to date pre-filled from the site reports."""
		lump_sum = (
			frappe.db.get_value("Construction Project", self.construction_project, "contract_type")
			== "Lump Sum"
		)
		previous_qty = {r.boq_item: flt(r.cumulative_qty) for r in (previous.items if previous else [])}
		existing = {r.boq_item for r in self.items}
		rows = sorted(self.boq_rows().values(), key=lambda r: calc.item_no_key(r.item_no))
		for r in rows:
			if r.name in existing or not (flt(r.executed_qty) or previous_qty.get(r.name)):
				continue
			qty = max(flt(r.executed_qty), previous_qty.get(r.name, 0))
			if lump_sum:
				qty = min(qty, flt(r.qty))
			self.append("items", {"boq_item": r.name, "cumulative_qty": qty})

	def keep_previous_rows(self, previous):
		"""Items certified before stay on every later certificate (amounts are cumulative)."""
		if not previous:
			return
		present = {r.boq_item for r in self.items}
		for r in previous.items:
			if r.boq_item not in present and flt(r.cumulative_qty):
				self.append("items", {"boq_item": r.boq_item, "cumulative_qty": r.cumulative_qty})

	def calculate(self, project, boq, previous):
		boq_rows = self.boq_rows()
		previous_qty = {r.boq_item: flt(r.cumulative_qty) for r in (previous.items if previous else [])}
		measure_rows(
			self,
			boq_rows,
			previous_qty,
			allow_over=project.contract_type != "Lump Sum",
			strict_progress=False,
		)
		for row in self.items:
			row.executed_qty = flt(boq_rows[row.boq_item].executed_qty)
		self.items.sort(key=lambda r: calc.item_no_key(r.item_no))
		for i, row in enumerate(self.items, start=1):
			row.idx = i
		self.gross_work_to_date = calc.money(sum(flt(r.cumulative_amount) for r in self.items))
		contract_value = flt(frappe.db.get_value("BOQ", boq, "revised_contract_value"))
		apply_figures(
			self,
			flt(self.gross_work_to_date) + flt(self.materials_on_site),
			previous,
			terms_of(project, contract_value),
		)

	def before_submit(self):
		if not self.items:
			frappe.throw(_("Nothing is measured on this certificate yet."))
		if flt(self.gross_this_period) < 0:
			frappe.throw(
				_(
					"This valuation is {0} lower than the previous certificate. Issue a credit note instead."
				).format(frappe.format(-flt(self.gross_this_period), "Currency"))
			)

	def on_submit(self):
		self.db_set("status", "Certified")
		recompute_certified([r.boq_item for r in self.items])
		if flt(self.gross_this_period) > 0:
			create_invoice_safely(create_ipc_invoice, self)
		update_project_rollup(self.construction_project)
		sync_accounting_fields(self, "sales_invoice")

	def before_cancel(self):
		later = frappe.db.get_value(
			"Interim Payment Certificate",
			{"construction_project": self.construction_project, "docstatus": 1, "ipc_no": (">", self.ipc_no)},
			"name",
		)
		if later:
			frappe.throw(_("Cancel the later certificate {0} first.").format(frappe.bold(later)))
		if self.sales_invoice and frappe.db.get_value("Sales Invoice", self.sales_invoice, "docstatus") == 1:
			frappe.throw(_("Cancel Sales Invoice {0} first.").format(frappe.bold(self.sales_invoice)))

	def on_cancel(self):
		if self.sales_invoice and frappe.db.get_value("Sales Invoice", self.sales_invoice, "docstatus") == 0:
			frappe.delete_doc("Sales Invoice", self.sales_invoice, ignore_permissions=True)
		refresh_certificate_status(self.doctype, self.name)
		recompute_certified([r.boq_item for r in self.items])
		update_project_rollup(self.construction_project)
		sync_accounting_fields(self, "sales_invoice")

	@frappe.whitelist()
	def create_invoice(self):
		self.check_permission("read")
		check_invoice_role()
		if self.docstatus != 1:
			frappe.throw(_("Submit the certificate first."))
		return create_ipc_invoice(self)
