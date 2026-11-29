# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, nowdate

from build_track.utils import calculations as calc
from build_track.utils.boq import boq_of_project
from build_track.utils.permissions import reset_cache
from build_track.utils.progress import s_curve_data, sync_erpnext_project, update_project_rollup
from build_track.utils.settings import copy_terms, get_settings

PERCENT_FIELDS = (
	"retention_percent",
	"retention_limit_percent",
	"advance_recovery_percent",
	"recovery_start_percent",
	"full_recovery_percent",
)
# documents that make a project "live" (it can no longer be deleted)
TRANSACTIONS = (
	"Interim Payment Certificate",
	"Site Daily Report",
	"Variation Order",
	"Subcontract",
	"Equipment Hire",
	"Retention Release",
)


class ConstructionProject(Document):
	def before_insert(self):
		copy_terms(self)
		if self.get("defects_liability_months") is None:
			self.defects_liability_months = cint(get_settings().defects_liability_months)
		self.status = "Planning"

	def validate(self):
		self.project_title = (self.project_title or "").strip()
		if (
			self.start_date
			and self.planned_end_date
			and getdate(self.planned_end_date) < getdate(self.start_date)
		):
			frappe.throw(_("Planned Completion cannot be before the Start Date."))
		for field in PERCENT_FIELDS:
			if not 0 <= flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 0 and 100.").format(_(self.meta.get_label(field))))
		if flt(self.full_recovery_percent) and flt(self.full_recovery_percent) <= flt(
			self.recovery_start_percent
		):
			frappe.throw(_("The advance must be fully recovered after recovery starts."))
		for field in ("advance_amount", "payment_terms_days", "defects_liability_months"):
			if flt(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		self.validate_customer_change()
		self.validate_team()
		self.validate_cost_center()
		self.update_milestones()
		self.set_dates()

	def validate_customer_change(self):
		if self.is_new() or not self.has_value_changed("customer"):
			return
		if frappe.db.exists(
			"Interim Payment Certificate", {"construction_project": self.name, "docstatus": ("<", 2)}
		):
			frappe.throw(_("The client cannot be changed once payment certificates exist."))

	def validate_team(self):
		seen = set()
		for row in self.team:
			if row.user in seen:
				frappe.throw(_("{0} is listed twice in the project team.").format(row.user))
			seen.add(row.user)

	def validate_cost_center(self):
		if not self.cost_center:
			return
		values = frappe.db.get_value("Cost Center", self.cost_center, ["company", "is_group"], as_dict=True)
		if not values or values.company != self.company:
			frappe.throw(_("Cost Center {0} does not belong to {1}.").format(self.cost_center, self.company))
		if values.is_group:
			frappe.throw(
				_("Cost Center {0} is a group. Select a ledger cost center.").format(self.cost_center)
			)

	def update_milestones(self):
		today = getdate(nowdate())
		for row in self.milestones:
			if row.actual_date:
				row.status = "Achieved"
			elif row.planned_date and getdate(row.planned_date) < today:
				row.status = "Delayed"
			else:
				row.status = "Pending"

	def set_dates(self):
		if self.planned_end_date:
			self.revised_end_date = add_days(self.planned_end_date, cint(self.extension_days))
		self.dlp_end_date = (
			calc.add_months(getdate(self.practical_completion_date), cint(self.defects_liability_months))
			if self.practical_completion_date
			else None
		)

	def after_insert(self):
		create_erpnext_project(self)
		create_boq(self)

	def on_update(self):
		reset_cache()
		if not self.is_new():
			sync_erpnext_project(self)

	def on_trash(self):
		for doctype in TRANSACTIONS:
			if frappe.db.exists(doctype, {"construction_project": self.name}):
				frappe.throw(
					_(
						"This project already has {0} records. Cancel the project instead of deleting it."
					).format(_(doctype))
				)
		boq = boq_of_project(self.name)
		if boq:
			if frappe.db.get_value("BOQ", boq, "status") != "Draft":
				frappe.throw(
					_("The BOQ of this project is approved. Cancel the project instead of deleting it.")
				)
			for item in frappe.get_all("BOQ Item", filters={"boq": boq}, pluck="name"):
				frappe.delete_doc("BOQ Item", item, ignore_permissions=True)
			frappe.delete_doc("BOQ", boq, ignore_permissions=True)
		if self.project and frappe.db.exists("Project", self.project):
			frappe.db.set_value("Project", self.project, "bt_construction_project", None)

	# ------------------------------------------------------------ actions
	@frappe.whitelist()
	def set_status(self, status: str, date: str | None = None):
		self.check_permission("write")
		if not calc.can_transition(self.status, status):
			frappe.throw(_("A project cannot move from {0} to {1}.").format(_(self.status), _(status)))
		if status == "Practical Completion":
			completion = getdate(date or nowdate())
			if completion < getdate(self.start_date):
				frappe.throw(_("Practical completion cannot be before the start date."))
			self.practical_completion_date = completion
		elif status == "In Progress" and self.status == "Practical Completion":
			self.practical_completion_date = None
		elif status == "Closed":
			self.closed_on = getdate(date or nowdate())
		self.status = status
		self.save()
		if status == "Closed":
			update_project_rollup(self.name)
			held = flt(frappe.db.get_value("Construction Project", self.name, "retention_held"))
			if held > 0:
				frappe.msgprint(
					_(
						"The client still holds {0} of retention. Raise a Retention Release to recover it."
					).format(frappe.format(held, "Currency")),
					indicator="orange",
				)
		return self.status

	@frappe.whitelist()
	def refresh_figures(self):
		self.check_permission("read")
		update_project_rollup(self.name, refresh_costs=True)
		return True

	@frappe.whitelist()
	def get_s_curve(self, periodicity: str = "Monthly"):
		self.check_permission("read")
		return s_curve_data(self.name, periodicity)

	@frappe.whitelist()
	def get_cost_overview(self):
		"""Budget vs actual by cost type, and progress by bill, for the Progress tab."""
		self.check_permission("read")
		from build_track.utils.costing import actual_costs_by_item, budget_by_type, project_ledger_cost

		items = frappe.get_all("BOQ Item", filters={"construction_project": self.name}, pluck="name")
		actual = dict.fromkeys(calc.COST_TYPES, 0.0)
		for costs in actual_costs_by_item(items).values():
			for kind, amount in costs.items():
				actual[kind] += amount
		budget = budget_by_type(self.name)
		ledger = project_ledger_cost(self.project)
		boq = boq_of_project(self.name)
		bills = (
			frappe.get_all(
				"BOQ Bill",
				filters={"parent": boq, "parenttype": "BOQ"},
				fields=["bill_no", "title", "amount", "budget_cost", "progress_percent"],
				order_by="idx",
			)
			if boq
			else []
		)
		return {
			"cost_types": [
				{"cost_type": kind, "budget": flt(budget.get(kind), 2), "actual": flt(actual.get(kind), 2)}
				for kind in calc.COST_TYPES
			],
			"unallocated": flt(ledger - sum(actual.values()), 2),
			"bills": bills,
			"boq": boq,
		}


def create_cost_center(doc) -> str | None:
	"""A ledger cost center for the project under the company's root cost center (never fails the insert)."""
	parent = frappe.db.get_value(
		"Cost Center", {"company": doc.company, "is_group": 1}, "name", order_by="lft asc"
	)
	if not parent:
		return None
	name = f"{doc.name} {doc.project_title}"[:100].strip()
	existing = frappe.db.get_value("Cost Center", {"company": doc.company, "cost_center_name": name}, "name")
	if existing:
		return existing
	frappe.db.savepoint("buildtrack_cost_center")
	try:
		return (
			frappe.get_doc(
				{
					"doctype": "Cost Center",
					"cost_center_name": name,
					"parent_cost_center": parent,
					"company": doc.company,
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	except Exception:
		frappe.db.rollback(save_point="buildtrack_cost_center")
		frappe.log_error(title=f"BuildTrack: could not create a cost center for {doc.name}")
		return None


def create_erpnext_project(doc):
	"""The ERPNext Project that purchases, stock issues, timesheets and invoices are tagged with."""
	if doc.project and frappe.db.exists("Project", doc.project):
		return
	settings = get_settings()
	cost_center = doc.cost_center
	if not cost_center and cint(settings.create_cost_center_per_project):
		cost_center = create_cost_center(doc)
	project = frappe.new_doc("Project")
	project.update(
		{
			"project_name": doc.project_title,
			"company": doc.company,
			"customer": doc.customer,
			"status": "Open",
			"expected_start_date": doc.start_date,
			"expected_end_date": doc.revised_end_date or doc.planned_end_date,
			"percent_complete_method": "Manual",
			"percent_complete": 0,
			"cost_center": cost_center,
			"notes": _("Created by BuildTrack for {0}").format(doc.name),
		}
	)
	if settings.project_type and frappe.db.exists("Project Type", settings.project_type):
		project.project_type = settings.project_type
	if project.meta.has_field("bt_construction_project"):
		project.bt_construction_project = doc.name
	project.flags.ignore_permissions = True
	project.insert()
	doc.db_set({"project": project.name, "cost_center": cost_center}, update_modified=False)


def create_boq(doc):
	if boq_of_project(doc.name):
		return
	frappe.get_doc(
		{
			"doctype": "BOQ",
			"construction_project": doc.name,
			"bills": [{"bill_no": "1", "title": _("Preliminaries and General")}],
		}
	).insert(ignore_permissions=True)
