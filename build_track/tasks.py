"""Daily scheduled jobs. Each record is processed and committed on its own, so one failure never stops the rest."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, formatdate, get_url_to_form, getdate, nowdate

from build_track.utils.accounting import CERTIFICATES, refresh_certificate_status
from build_track.utils.notify import notify, project_people, send_email, users_with_role
from build_track.utils.progress import ACTIVE_STATUSES, update_project_rollup
from build_track.utils.settings import get_settings


def _run_safely(fn, items, title: str):
	for item in items:
		try:
			fn(item)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"BuildTrack: {title} failed for {item}")


def refresh_active_projects():
	"""Re-read ERPNext costs and recompute earned value, forecasts and planned progress."""
	names = frappe.get_all("Construction Project", filters={"status": ("in", ACTIVE_STATUSES)}, pluck="name")
	_run_safely(lambda name: update_project_rollup(name, refresh_costs=True), names, "project refresh")


def update_certificate_status():
	"""Certificates paid through journal entries or reconciliation move to Paid here."""
	for doctype in CERTIFICATES:
		names = frappe.get_all(
			doctype, filters={"docstatus": 1, "status": ("in", ("Certified", "Invoiced"))}, pluck="name"
		)
		_run_safely(lambda name, dt=doctype: refresh_certificate_status(dt, name), names, f"{doctype} status")


def is_holiday(company: str | None, date) -> bool:
	holiday_list = frappe.get_cached_value("Company", company, "default_holiday_list") if company else None
	return bool(
		holiday_list
		and frappe.db.exists(
			"Holiday", {"parent": holiday_list, "parenttype": "Holiday List", "holiday_date": date}
		)
	)


def remind_missing_site_reports():
	"""Tell the project's site team when yesterday's daily report is missing (working days only)."""
	if not cint(get_settings().remind_missing_reports):
		return
	yesterday = getdate(add_days(nowdate(), -1))
	projects = frappe.get_all(
		"Construction Project",
		filters={"status": "In Progress", "start_date": ("<=", yesterday)},
		fields=["name", "project_title", "company"],
	)

	def remind(project):
		if is_holiday(project.company, yesterday):
			return
		if frappe.db.exists(
			"Site Daily Report",
			{"construction_project": project.name, "report_date": yesterday, "docstatus": ("<", 2)},
		):
			return
		users = project_people(project.name, roles=("Project Manager", "Site Engineer", "Foreman"))
		subject = _("No site daily report for {0} on {1}").format(
			project.project_title, formatdate(yesterday)
		)
		notify(users, subject, subject, "Construction Project", project.name)
		send_email(
			users,
			subject,
			"site_report_reminder",
			{
				"project_title": project.project_title,
				"report_date": formatdate(yesterday),
				"new_report_url": get_url_to_form("Site Daily Report", "new")
				+ "?construction_project="
				+ project.name,
			},
			("Construction Project", project.name),
		)

	_run_safely(remind, projects, "site report reminder")


def flag_overdue_equipment():
	"""Equipment kept past its expected off-hire date keeps costing money: remind once a week."""
	today = getdate(nowdate())
	hires = frappe.get_all(
		"Equipment Hire",
		filters={"docstatus": 1, "status": "On Hire", "expected_off_hire": ("<", today)},
		fields=["name", "equipment_name", "construction_project", "expected_off_hire", "supplier_name"],
	)

	def flag(hire):
		overdue = date_diff(today, hire.expected_off_hire)
		if overdue % 7 != 1:
			return
		subject = _("{0} ({1}) is {2} day(s) past its expected off-hire date").format(
			hire.equipment_name, hire.name, overdue
		)
		notify(project_people(hire.construction_project), subject, subject, "Equipment Hire", hire.name)

	_run_safely(flag, hires, "equipment reminder")


def remind_retention_due():
	"""Retention becomes claimable at the end of the defects liability period: remind 30 and 7 days ahead and on the day."""
	today = getdate(nowdate())
	projects = frappe.get_all(
		"Construction Project",
		filters={"status": "Practical Completion", "dlp_end_date": ("is", "set")},
		fields=["name", "project_title", "dlp_end_date", "retention_held"],
	)

	def remind(project):
		days_left = date_diff(project.dlp_end_date, today)
		if days_left not in (30, 7, 0) or flt(project.retention_held) <= 0:
			return
		subject = _("{0}: defects liability period ends {1}. Retention of {2} can then be released.").format(
			project.project_title,
			formatdate(project.dlp_end_date),
			frappe.format(project.retention_held, "Currency"),
		)
		users = set(project_people(project.name, roles=("Project Manager", "Quantity Surveyor")))
		users |= set(users_with_role("Construction Manager"))
		notify(users, subject, subject, "Construction Project", project.name)

	_run_safely(remind, projects, "retention reminder")
