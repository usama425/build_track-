# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, formatdate, getdate, nowdate

from build_track.utils import calculations as calc
from build_track.utils.settings import get_settings, require_setting

UNITS = {"Per Hour": "hours", "Per Day": "days", "Per Week": "weeks", "Per Month": "months"}
BILLING_ROLES = {
	"System Manager",
	"Construction Manager",
	"Quantity Surveyor",
	"Accounts User",
	"Accounts Manager",
}


class EquipmentHire(Document):
	def validate(self):
		if self.ownership == "Hired" and not self.supplier:
			frappe.throw(_("Select the hire company."))
		if self.ownership == "Own Fleet":
			self.supplier = None
		for field in ("rate", "mobilisation_charge", "demobilisation_charge", "minimum_hours_per_day"):
			if flt(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		if self.rate_basis != "Per Hour":
			self.minimum_hours_per_day = 0
		elif flt(self.minimum_hours_per_day) > 24:
			frappe.throw(_("Minimum billable hours cannot exceed 24 a day."))
		if self.expected_off_hire and getdate(self.expected_off_hire) < getdate(self.hire_start):
			frappe.throw(_("Expected Off-Hire cannot be before the hire start."))
		if self.is_new() and frappe.db.get_value(
			"Construction Project", self.construction_project, "status"
		) in (
			"Closed",
			"Cancelled",
		):
			frappe.throw(_("{0} is closed.").format(self.construction_project))
		if self.docstatus == 0:
			self.status = "Draft"

	def on_submit(self):
		self.db_set("status", "On Hire")
		refresh_usage(self.name)

	def before_cancel(self):
		invoices = [
			r.purchase_invoice
			for r in self.billing
			if r.purchase_invoice
			and frappe.db.get_value("Purchase Invoice", r.purchase_invoice, "docstatus") == 1
		]
		if invoices:
			frappe.throw(_("Cancel the hire invoices first: {0}").format(", ".join(invoices)))
		report = frappe.db.sql(
			"""select r.name from `tabSite Daily Equipment` e join `tabSite Daily Report` r on r.name = e.parent
			where r.docstatus = 1 and e.equipment_hire = %s limit 1""",
			self.name,
		)
		if report:
			frappe.throw(
				_("Submitted site report {0} records this equipment. Off-hire it instead.").format(
					report[0][0]
				)
			)

	def on_cancel(self):
		for row in self.billing:
			if (
				row.purchase_invoice
				and frappe.db.get_value("Purchase Invoice", row.purchase_invoice, "docstatus") == 0
			):
				frappe.delete_doc("Purchase Invoice", row.purchase_invoice, ignore_permissions=True)
		self.db_set("status", "Cancelled")

	@frappe.whitelist()
	def off_hire(self, date: str | None = None):
		self.check_permission("write")
		if self.docstatus != 1 or self.status != "On Hire":
			frappe.throw(_("Only equipment on hire can be off-hired."))
		date = getdate(date or nowdate())
		if date < getdate(self.hire_start):
			frappe.throw(_("The off-hire date cannot be before the hire start."))
		last_used = frappe.db.get_value("Equipment Hire", self.name, "last_used_on")
		if last_used and date < getdate(last_used):
			frappe.throw(_("The equipment was used on {0}, after that date.").format(formatdate(last_used)))
		self.db_set({"off_hire_date": date, "status": "Off-Hired"})
		refresh_usage(self.name)
		return self.status

	@frappe.whitelist()
	def put_back_on_hire(self):
		self.check_permission("write")
		if self.status != "Off-Hired":
			frappe.throw(_("Only off-hired equipment can be put back on hire."))
		if any(r.includes_demobilisation for r in self.billing if _live_invoice(r.purchase_invoice)):
			frappe.throw(_("Demobilisation has already been invoiced."))
		self.db_set({"off_hire_date": None, "status": "On Hire"})
		refresh_usage(self.name)
		return self.status

	@frappe.whitelist()
	def preview_invoice(self, to_date: str | None = None):
		self.check_permission("read")
		return compute_bill(self, to_date)

	@frappe.whitelist()
	def create_invoice(self, to_date: str | None = None):
		self.check_permission("read")
		if not set(frappe.get_roles()) & BILLING_ROLES:
			frappe.throw(
				_("Only Quantity Surveyors, Construction Managers and Accounts can raise hire invoices.")
			)
		if self.docstatus != 1 or self.ownership != "Hired":
			frappe.throw(_("Only submitted hires from a hire company can be invoiced."))
		from build_track.utils.accounting import make_invoice, project_cost_center, submit_if_configured

		bill = compute_bill(self, to_date)
		if flt(bill["amount"]) <= 0:
			frappe.throw(
				_("Nothing to invoice for {0} – {1}.").format(
					formatdate(bill["from_date"]), formatdate(bill["to_date"])
				)
			)
		item_code = require_setting("equipment_hire_item", "Equipment Hire Item")
		lines = []
		if flt(bill["units"]) > 0 and flt(self.rate) > 0:
			lines.append(
				{
					"item_code": item_code,
					"qty": bill["units"],
					"rate": self.rate,
					"description": bill["description"],
				}
			)
		if bill["mobilisation"]:
			lines.append(
				{
					"item_code": item_code,
					"qty": 1,
					"rate": self.mobilisation_charge,
					"description": _("Mobilisation: {0}").format(self.equipment_name),
				}
			)
		if bill["demobilisation"]:
			lines.append(
				{
					"item_code": item_code,
					"qty": 1,
					"rate": self.demobilisation_charge,
					"description": _("Demobilisation: {0}").format(self.equipment_name),
				}
			)
		inv, _allocated = make_invoice(
			"Purchase Invoice",
			self.supplier,
			self.company,
			lines,
			posting_date=nowdate(),
			project=self.project,
			cost_center=project_cost_center(self.construction_project, self.company),
			links={"bt_equipment_hire": self.name},
			remarks=_("Equipment hire {0} ({1}) for {2}").format(
				self.name, self.equipment_name, self.project_title
			),
		)
		row = self.append(
			"billing",
			{
				"from_date": bill["from_date"],
				"to_date": bill["to_date"],
				"billable_qty": bill["units"],
				"unit": _(UNITS[self.rate_basis]),
				"amount": bill["amount"],
				"purchase_invoice": inv.name,
				"includes_mobilisation": int(bill["mobilisation"]),
				"includes_demobilisation": int(bill["demobilisation"]),
			},
		)
		row.db_insert()
		refresh_billing(self.name)
		submit_if_configured(inv)
		return inv.name


def _live_invoice(name: str | None) -> bool:
	return bool(name) and frappe.db.get_value("Purchase Invoice", name, "docstatus") in (0, 1)


def compute_bill(hire, to_date=None) -> dict:
	"""Next hire period to invoice: from the day after the last bill up to `to_date` (or the off-hire date)."""
	start = add_days(hire.billed_upto, 1) if hire.billed_upto else getdate(hire.hire_start)
	start = getdate(start)
	end = getdate(to_date or nowdate())
	if hire.off_hire_date:
		end = min(end, getdate(hire.off_hire_date))
	if end < start:
		frappe.throw(_("{0} is already invoiced up to {1}.").format(hire.name, formatdate(hire.billed_upto)))
	logs = frappe.db.sql(
		"""select r.report_date, sum(e.hours_worked), sum(e.idle_hours), sum(e.breakdown_hours)
		from `tabSite Daily Equipment` e join `tabSite Daily Report` r on r.name = e.parent
		where r.docstatus = 1 and e.equipment_hire = %s and r.report_date between %s and %s
		group by r.report_date""",
		(hire.name, start, end),
	)
	units = calc.hire_units(
		hire.rate_basis, start, end, [row[1:] for row in logs], hire.minimum_hours_per_day
	)
	billed_rows = [r for r in hire.billing if _live_invoice(r.purchase_invoice)]
	mobilisation = flt(hire.mobilisation_charge) > 0 and not any(r.includes_mobilisation for r in billed_rows)
	demobilisation = (
		bool(hire.off_hire_date)
		and end >= getdate(hire.off_hire_date)
		and flt(hire.demobilisation_charge) > 0
		and not any(r.includes_demobilisation for r in billed_rows)
	)
	amount = calc.money(
		units * flt(hire.rate)
		+ (flt(hire.mobilisation_charge) if mobilisation else 0)
		+ (flt(hire.demobilisation_charge) if demobilisation else 0)
	)
	unit = _(UNITS[hire.rate_basis])
	return {
		"from_date": str(start),
		"to_date": str(end),
		"units": units,
		"unit": unit,
		"days_logged": len(logs),
		"mobilisation": mobilisation,
		"demobilisation": demobilisation,
		"amount": amount,
		"description": _("{0} {1} hire {2} – {3}: {4} {5}").format(
			hire.equipment_name,
			f"({hire.registration_no})" if hire.registration_no else "",
			formatdate(start),
			formatdate(end),
			units,
			unit,
		),
	}


def refresh_usage(name: str):
	"""Hours, utilisation and last use from submitted site reports."""
	hire = frappe.db.get_value(
		"Equipment Hire", name, ["hire_start", "off_hire_date", "docstatus", "status"], as_dict=True
	)
	if not hire:
		return
	worked, idle, breakdown, last = frappe.db.sql(
		"""select sum(e.hours_worked), sum(e.idle_hours), sum(e.breakdown_hours), max(r.report_date)
		from `tabSite Daily Equipment` e join `tabSite Daily Report` r on r.name = e.parent
		where r.docstatus = 1 and e.equipment_hire = %s""",
		name,
	)[0]
	end = getdate(hire.off_hire_date) if hire.off_hire_date else getdate(nowdate())
	days = calc.days_between(getdate(hire.hire_start), end) if hire.docstatus == 1 else 0
	standard = flt(get_settings().standard_hours_per_day) or 8
	frappe.db.set_value(
		"Equipment Hire",
		name,
		{
			"total_hours_worked": flt(worked, 2),
			"total_idle_hours": flt(idle, 2),
			"total_breakdown_hours": flt(breakdown, 2),
			"last_used_on": last,
			"days_on_hire": days,
			"utilisation_percent": calc.utilisation(worked, days, standard),
		},
		update_modified=False,
	)


def refresh_billing(name: str):
	rows = frappe.get_all(
		"Equipment Hire Billing",
		filters={"parent": name, "parenttype": "Equipment Hire"},
		fields=["to_date", "amount", "purchase_invoice"],
	)
	live = [r for r in rows if _live_invoice(r.purchase_invoice)]
	frappe.db.set_value(
		"Equipment Hire",
		name,
		{
			"billed_upto": max((r.to_date for r in live), default=None),
			"total_billed": calc.money(sum(flt(r.amount) for r in live)),
		},
		update_modified=False,
	)


def remove_billing(name: str, purchase_invoice: str):
	"""A hire invoice was cancelled or deleted: forget its period so it can be invoiced again."""
	frappe.db.delete(
		"Equipment Hire Billing",
		{"parent": name, "parenttype": "Equipment Hire", "purchase_invoice": purchase_invoice},
	)
	refresh_billing(name)
