# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from build_track.utils import calculations as calc
from build_track.utils.accounting import cancel_journal_entry, make_release_entry, retention_entries
from build_track.utils.progress import update_project_rollup


class RetentionRelease(Document):
	def validate(self):
		project = frappe.db.get_value(
			"Construction Project", self.construction_project, ["customer", "company"], as_dict=True
		)
		if not project:
			frappe.throw(_("Construction Project {0} not found.").format(self.construction_project))
		self.company = project.company
		if self.release_for == "Client":
			self.customer = project.customer
			self.subcontract = self.supplier = None
		else:
			sub = frappe.db.get_value(
				"Subcontract",
				self.subcontract,
				["construction_project", "supplier", "docstatus"],
				as_dict=True,
			)
			if not sub or sub.construction_project != self.construction_project or sub.docstatus != 1:
				frappe.throw(_("Select a submitted subcontract of {0}.").format(self.construction_project))
			self.supplier = sub.supplier
		if not 0 <= flt(self.release_percent) <= 100:
			frappe.throw(_("The release percentage must be between 0 and 100."))
		if not self.items:
			self.fill_items()
		self.validate_items()

	def entries(self) -> list[dict]:
		return retention_entries(self.release_for, self.construction_project, self.subcontract)

	def fill_items(self):
		entries = self.entries()
		amounts = calc.release_amounts([e["balance"] for e in entries], self.release_percent)
		self.set("items", [])
		for entry, amount in zip(entries, amounts, strict=True):
			self.append("items", {**entry, "release_amount": amount})

	def validate_items(self):
		open_entries = {e["retention_journal_entry"]: e for e in self.entries()}
		seen = set()
		totals = {"retention_amount": 0.0, "released_before": 0.0, "balance": 0.0, "release_amount": 0.0}
		for row in self.items:
			entry = open_entries.get(row.retention_journal_entry)
			if not entry:
				frappe.throw(
					_("Row {0}: {1} has no retention left to release.").format(
						row.idx, row.retention_journal_entry
					)
				)
			if row.retention_journal_entry in seen:
				frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, row.retention_journal_entry))
			seen.add(row.retention_journal_entry)
			row.update(
				{
					k: entry[k]
					for k in (
						"reference_doctype",
						"reference_name",
						"retention_amount",
						"released_before",
						"balance",
					)
				}
			)
			row.release_amount = calc.money(row.release_amount)
			if row.release_amount < 0 or row.release_amount > flt(row.balance) + 0.005:
				frappe.throw(
					_("Row {0}: release between 0 and the balance of {1}.").format(
						row.idx, frappe.format(row.balance, "Currency")
					)
				)
			for field in totals:
				totals[field] += flt(row.get(field))
		self.total_retention = calc.money(totals["retention_amount"])
		self.total_released_before = calc.money(totals["released_before"])
		self.balance_before = calc.money(totals["balance"])
		self.release_amount = calc.money(totals["release_amount"])

	def before_submit(self):
		if flt(self.release_amount) <= 0:
			frappe.throw(_("Enter an amount to release."))

	def on_submit(self):
		self.db_set("journal_entry", make_release_entry(self))
		self.after_change()

	def on_cancel(self):
		cancel_journal_entry(self.journal_entry)
		self.after_change()

	def after_change(self):
		if self.subcontract:
			from build_track.contract_billing.doctype.subcontract.subcontract import refresh_subcontract

			refresh_subcontract(self.subcontract)
		update_project_rollup(self.construction_project)

	@frappe.whitelist()
	def get_entries(self):
		self.check_permission("write")
		self.fill_items()
		return [row.as_dict() for row in self.items]
