# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

DEFAULT_ITEMS = {
	# settings field: (item code, item name, is sales item, is purchase item, preferred UOMs)
	"works_item": ("BT-WORKS", "Construction Works (Payment Certificates)", 1, 0, ("Nos", "Unit")),
	"subcontract_item": ("BT-SUBCONTRACT", "Subcontract Works", 0, 1, ("Nos", "Unit")),
	"equipment_hire_item": ("BT-EQUIPMENT-HIRE", "Equipment Hire", 0, 1, ("Nos", "Unit", "Hour")),
}
PERCENT_FIELDS = (
	"retention_percent",
	"retention_limit_percent",
	"advance_recovery_percent",
	"recovery_start_percent",
	"full_recovery_percent",
)


class BuildTrackSettings(Document):
	def validate(self):
		for field in PERCENT_FIELDS:
			if not 0 <= flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 0 and 100.").format(_(self.meta.get_label(field))))
		if flt(self.full_recovery_percent) and flt(self.full_recovery_percent) <= flt(
			self.recovery_start_percent
		):
			frappe.throw(_("The advance must be fully recovered after recovery starts."))
		for field in ("defects_liability_months", "payment_terms_days"):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		if flt(self.standard_hours_per_day) <= 0 or flt(self.standard_hours_per_day) > 24:
			frappe.throw(_("Standard Hours per Day must be between 0 and 24."))
		if flt(self.overtime_multiplier) < 1:
			frappe.throw(_("The overtime multiplier cannot be below 1."))
		self.validate_company_links()

	def validate_company_links(self):
		if not self.company:
			return
		for field, account_type in (
			("retention_receivable_account", "Receivable"),
			("retention_payable_account", "Payable"),
		):
			account = self.get(field)
			if not account:
				continue
			values = frappe.db.get_value(
				"Account", account, ["company", "account_type", "is_group"], as_dict=True
			)
			if not values or values.company != self.company:
				frappe.throw(_("Account {0} does not belong to {1}.").format(account, self.company))
			if values.account_type != account_type or values.is_group:
				frappe.throw(_("{0} must be a {1} ledger account.").format(account, _(account_type)))
		for field in DEFAULT_ITEMS:
			if self.get(field) and frappe.db.get_value("Item", self.get(field), "is_stock_item"):
				frappe.throw(
					_("{0} must be a non-stock (service) item.").format(frappe.bold(self.get(field)))
				)
		if (
			self.material_warehouse
			and frappe.db.get_value("Warehouse", self.material_warehouse, "company") != self.company
		):
			frappe.throw(
				_("Warehouse {0} does not belong to {1}.").format(self.material_warehouse, self.company)
			)

	@frappe.whitelist()
	def setup_defaults(self):
		self.check_permission("write")
		if not self.company:
			frappe.throw(_("Select a Company first."))
		self.save()
		return create_defaults()


def _item_group() -> str | None:
	for name in ("Services", "All Item Groups"):
		if frappe.db.exists("Item Group", name):
			return name
	return frappe.db.get_value("Item Group", {"is_group": 1}, "name", order_by="lft asc")


def create_defaults() -> list[str]:
	"""Billing items and retention accounts for the settings' company. Safe to run more than once."""
	from build_track.utils.accounting import create_default_accounts

	settings = frappe.get_single("BuildTrack Settings")
	created = []
	group = _item_group()
	for field, (code, name, is_sales, is_purchase, uoms) in DEFAULT_ITEMS.items():
		if settings.get(field):
			continue
		item = frappe.db.exists("Item", code)
		if not item:
			uom = next((u for u in uoms if frappe.db.exists("UOM", u)), None) or frappe.db.get_value(
				"UOM", {}, "name"
			)
			if not (group and uom):
				continue
			item = (
				frappe.get_doc(
					{
						"doctype": "Item",
						"item_code": code,
						"item_name": name,
						"item_group": group,
						"stock_uom": uom,
						"is_stock_item": 0,
						"is_sales_item": is_sales,
						"is_purchase_item": is_purchase,
						"include_item_in_manufacturing": 0,
						"description": _("{0} (BuildTrack)").format(name),
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
			created.append(_("Item {0}").format(item))
		settings.set(field, item)
	if settings.company:
		created += create_default_accounts(settings, settings.company)
	if not settings.material_warehouse and settings.company:
		settings.material_warehouse = frappe.db.get_value(
			"Warehouse", {"company": settings.company, "is_group": 0, "warehouse_name": "Stores"}, "name"
		)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)
	return created
