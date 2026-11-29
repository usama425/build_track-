# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, formatdate, getdate, nowdate

from build_track.utils import calculations as calc
from build_track.utils.boq import recompute_executed
from build_track.utils.progress import update_project_rollup
from build_track.utils.settings import get_settings


class SiteDailyReport(Document):
	def validate(self):
		project = frappe.db.get_value(
			"Construction Project", self.construction_project, ["status", "project_title"], as_dict=True
		)
		if not project:
			frappe.throw(_("Construction Project {0} not found.").format(self.construction_project))
		if project.status in ("Closed", "Cancelled"):
			frappe.throw(_("{0} is {1}.").format(self.construction_project, _(project.status).lower()))
		if getdate(self.report_date) > getdate(nowdate()):
			frappe.throw(_("A daily report cannot be dated in the future."))
		self.validate_duplicate()
		self.title = f"{project.project_title} · {formatdate(self.report_date)}"
		settings = get_settings()
		self.calculate_labour(settings)
		self.validate_equipment()
		self.validate_progress(settings)
		if self.weather_impact == "None":
			self.hours_lost = 0
		for field in ("incidents", "near_misses"):
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		if flt(self.hours_lost) < 0 or flt(self.hours_lost) > 24:
			frappe.throw(_("Hours Lost must be between 0 and 24."))

	def validate_duplicate(self):
		existing = frappe.db.get_value(
			"Site Daily Report",
			{
				"construction_project": self.construction_project,
				"report_date": self.report_date,
				"shift": self.shift,
				"docstatus": ("<", 2),
				"name": ("!=", self.name),
			},
			"name",
		)
		if existing:
			frappe.throw(
				_("{0} already exists for this project, date and shift.").format(frappe.bold(existing)),
				title=_("Duplicate Report"),
			)

	def calculate_labour(self, settings):
		multiplier = flt(settings.overtime_multiplier) or 1.5
		default_hours = flt(settings.standard_hours_per_day) or 8
		headcount = man_hours = cost = 0
		for row in self.labour:
			if cint(row.headcount) <= 0:
				frappe.throw(_("Labour row {0}: enter the headcount.").format(row.idx))
			if not flt(row.hours) and not flt(row.overtime_hours):
				row.hours = default_hours
			if (
				flt(row.hours) < 0
				or flt(row.overtime_hours) < 0
				or flt(row.hours) + flt(row.overtime_hours) > 24
			):
				frappe.throw(_("Labour row {0}: hours must be between 0 and 24.").format(row.idx))
			if row.workforce == "Subcontractor" and row.subcontract:
				sub = frappe.db.get_value(
					"Subcontract", row.subcontract, ["construction_project", "docstatus"], as_dict=True
				)
				if not sub or sub.construction_project != self.construction_project or sub.docstatus != 1:
					frappe.throw(
						_("Labour row {0}: {1} is not a submitted subcontract of this project.").format(
							row.idx, row.subcontract
						)
					)
			elif row.workforce != "Subcontractor":
				row.subcontract = None
			if not flt(row.hourly_rate) and row.trade:
				row.hourly_rate = flt(frappe.db.get_value("Labour Trade", row.trade, "hourly_rate"))
			row.update(
				calc.labour_line(row.headcount, row.hours, row.overtime_hours, row.hourly_rate, multiplier)
			)
			headcount += cint(row.headcount)
			man_hours += flt(row.man_hours)
			cost += flt(row.labour_cost)
		self.total_headcount = headcount
		self.total_man_hours = flt(man_hours, 2)
		self.total_labour_cost = calc.money(cost)

	def validate_equipment(self):
		seen = set()
		worked = idle = breakdown = 0.0
		for row in self.equipment:
			if not (row.equipment_hire or row.equipment_name):
				frappe.throw(_("Equipment row {0}: select the equipment or type its name.").format(row.idx))
			hours = [flt(row.hours_worked), flt(row.idle_hours), flt(row.breakdown_hours)]
			if min(*hours, flt(row.fuel_litres)) < 0 or sum(hours) > 24:
				frappe.throw(_("Equipment row {0}: hours must be between 0 and 24 in total.").format(row.idx))
			if row.equipment_hire:
				if row.equipment_hire in seen:
					frappe.throw(
						_("Equipment row {0}: {1} is listed twice.").format(row.idx, row.equipment_hire)
					)
				seen.add(row.equipment_hire)
				hire = frappe.db.get_value(
					"Equipment Hire",
					row.equipment_hire,
					["construction_project", "docstatus", "hire_start", "off_hire_date", "equipment_name"],
					as_dict=True,
				)
				if not hire or hire.construction_project != self.construction_project or hire.docstatus != 1:
					frappe.throw(
						_("Equipment row {0}: {1} is not a submitted equipment hire of this project.").format(
							row.idx, row.equipment_hire
						)
					)
				date = getdate(self.report_date)
				if date < getdate(hire.hire_start) or (
					hire.off_hire_date and date > getdate(hire.off_hire_date)
				):
					frappe.throw(
						_("Equipment row {0}: {1} was not on hire on {2}.").format(
							row.idx, row.equipment_hire, formatdate(self.report_date)
						)
					)
				row.equipment_name = row.equipment_name or hire.equipment_name
			worked += hours[0]
			idle += hours[1]
			breakdown += hours[2]
		self.total_equipment_hours = flt(worked, 2)
		self.total_idle_hours = flt(idle, 2)
		self.total_breakdown_hours = flt(breakdown, 2)

	def validate_progress(self, settings):
		total = 0.0
		done = {}
		for row in self.progress:
			item = frappe.db.get_value(
				"BOQ Item",
				row.boq_item,
				["construction_project", "item_no", "rate", "qty", "executed_qty"],
				as_dict=True,
			)
			if not item or item.construction_project != self.construction_project:
				frappe.throw(
					_("Progress row {0}: {1} is not in this project's BOQ.").format(row.idx, row.boq_item)
				)
			if not flt(row.qty_done):
				frappe.throw(_("Progress row {0}: enter the quantity done.").format(row.idx))
			row.rate = flt(item.rate)
			row.amount = calc.money(flt(row.qty_done) * row.rate)
			total += row.amount
			done.setdefault(row.boq_item, [item, 0.0])[1] += flt(row.qty_done)
		for item, qty in done.values():
			# executed_qty on the item only counts submitted reports, so this report is not in it yet
			reached = flt(item.executed_qty) + qty
			if reached < -1e-9:
				frappe.throw(_("Progress on {0} cannot go below zero.").format(item.item_no))
			if not cint(settings.allow_over_execution) and reached > flt(item.qty) + 1e-9:
				frappe.throw(
					_(
						"Progress on {0} would reach {1}, above its BOQ quantity of {2}. Raise a Variation Order, "
						"or allow it in BuildTrack Settings."
					).format(item.item_no, flt(reached, 3), flt(item.qty, 3)),
					title=_("Above BOQ Quantity"),
				)
		self.value_of_work_done = calc.money(total)

	def on_submit(self):
		self.update_linked()

	def on_cancel(self):
		self.update_linked()

	def update_linked(self):
		from build_track.site_operations.doctype.equipment_hire.equipment_hire import refresh_usage

		recompute_executed([r.boq_item for r in self.progress])
		for hire in {r.equipment_hire for r in self.equipment if r.equipment_hire}:
			refresh_usage(hire)
		update_project_rollup(self.construction_project)

	@frappe.whitelist()
	def get_previous_resources(self):
		"""Labour and equipment of the project's latest earlier report, to start today's report from."""
		self.check_permission("read")
		previous = frappe.db.get_value(
			"Site Daily Report",
			{
				"construction_project": self.construction_project,
				"docstatus": ("<", 2),
				"report_date": ("<", self.report_date or nowdate()),
			},
			"name",
			order_by="report_date desc",
		)
		if not previous:
			return {}
		doc = frappe.get_doc("Site Daily Report", previous)
		today = getdate(self.report_date or nowdate())
		equipment = []
		for r in doc.equipment:
			if r.equipment_hire:
				hire = frappe.db.get_value(
					"Equipment Hire", r.equipment_hire, ["status", "off_hire_date"], as_dict=True
				)
				if (
					not hire
					or hire.status != "On Hire"
					or (hire.off_hire_date and getdate(hire.off_hire_date) < today)
				):
					continue
			equipment.append(
				{
					"equipment_hire": r.equipment_hire,
					"equipment_name": r.equipment_name,
					"operator_name": r.operator_name,
				}
			)
		return {
			"report": previous,
			"labour": [
				{
					"trade": r.trade,
					"workforce": r.workforce,
					"subcontract": r.subcontract,
					"headcount": r.headcount,
					"hours": r.hours,
					"hourly_rate": r.hourly_rate,
				}
				for r in doc.labour
			],
			"equipment": equipment,
		}
