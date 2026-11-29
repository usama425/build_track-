"""Whitelisted endpoints: the Construction Cockpit page and the client portal (photos and certificate PDFs)."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from build_track.utils.permissions import can_view_project
from build_track.utils.progress import s_curve_data, update_project_rollup

PORTAL_PRINT_FORMAT = "BuildTrack Interim Payment Certificate"


# ---------------------------------------------------------------- cockpit
@frappe.whitelist(methods=["POST"])
def refresh_project(construction_project: str):
	"""Re-read ERPNext costs and recompute the project's figures."""
	frappe.get_doc("Construction Project", construction_project).check_permission("read")
	update_project_rollup(construction_project, refresh_costs=True)
	return True


@frappe.whitelist()
def get_cockpit_data(construction_project: str):
	doc = frappe.get_doc("Construction Project", construction_project)
	doc.check_permission("read")
	return {
		"project": {
			field: doc.get(field)
			for field in (
				"name",
				"project_title",
				"customer_name",
				"status",
				"start_date",
				"revised_end_date",
				"physical_progress",
				"planned_progress",
				"revised_contract_value",
				"original_contract_value",
				"variations_value",
				"budget_cost",
				"certified_to_date",
				"invoiced_to_date",
				"payments_received",
				"outstanding_receivable",
				"retention_held",
				"actual_cost",
				"committed_cost",
				"earned_value",
				"forecast_cost",
				"forecast_margin",
				"forecast_margin_percent",
				"cpi",
				"spi",
				"last_site_report",
				"last_refreshed",
			)
		},
		"s_curve": s_curve_data(doc.name, "Monthly"),
		"costs": doc.get_cost_overview(),
		"alerts": project_alerts(doc),
		"reports": frappe.get_all(
			"Site Daily Report",
			filters={"construction_project": doc.name, "docstatus": 1},
			fields=[
				"name",
				"report_date",
				"weather",
				"total_headcount",
				"total_man_hours",
				"value_of_work_done",
				"incidents",
			],
			order_by="report_date desc",
			limit=7,
		),
		"equipment": frappe.get_all(
			"Equipment Hire",
			filters={"construction_project": doc.name, "docstatus": 1, "status": "On Hire"},
			fields=[
				"name",
				"equipment_name",
				"equipment_type",
				"supplier_name",
				"utilisation_percent",
				"expected_off_hire",
			],
			order_by="hire_start asc",
		),
		"photos": frappe.db.sql(
			"""select p.photo, p.caption, r.report_date, r.name as report
			from `tabSite Daily Photo` p join `tabSite Daily Report` r on r.name = p.parent
			where r.construction_project = %s and r.docstatus = 1 and p.photo is not null
			order by r.report_date desc, p.idx asc limit 12""",
			doc.name,
			as_dict=True,
		),
	}


def project_alerts(doc) -> list[dict]:
	"""Things that need someone's attention on a project, most urgent first."""
	alerts = []
	boq_status = frappe.db.get_value("BOQ", {"construction_project": doc.name}, "status")
	if boq_status == "Draft":
		alerts.append(
			{"level": "orange", "text": _("The BOQ is still a draft. Approve it to start certifying work.")}
		)
	yesterday = getdate(add_days(nowdate(), -1))
	if doc.status == "In Progress" and not frappe.db.exists(
		"Site Daily Report",
		{"construction_project": doc.name, "report_date": (">=", yesterday), "docstatus": ("<", 2)},
	):
		alerts.append({"level": "orange", "text": _("No site daily report since yesterday.")})
	for doctype, label in (
		("Interim Payment Certificate", _("draft payment certificate(s)")),
		("Variation Order", _("variation order(s) awaiting approval")),
		("Site Daily Report", _("unsubmitted site report(s)")),
	):
		count = frappe.db.count(doctype, {"construction_project": doc.name, "docstatus": 0})
		if count:
			alerts.append({"level": "blue", "text": f"{count} {label}", "doctype": doctype})
	overdue = frappe.db.count(
		"Equipment Hire",
		{"construction_project": doc.name, "status": "On Hire", "expected_off_hire": ("<", nowdate())},
	)
	if overdue:
		alerts.append(
			{"level": "red", "text": _("{0} machine(s) kept past the expected off-hire date").format(overdue)}
		)
	if flt(doc.cpi) and flt(doc.cpi) < 0.95:
		alerts.append({"level": "red", "text": _("Cost overrun: CPI is {0}").format(round(flt(doc.cpi), 2))})
	if flt(doc.spi) and flt(doc.spi) < 0.9:
		alerts.append(
			{"level": "red", "text": _("Behind schedule: SPI is {0}").format(round(flt(doc.spi), 2))}
		)
	if doc.dlp_end_date and getdate(doc.dlp_end_date) <= getdate(nowdate()) and flt(doc.retention_held) > 0:
		alerts.append(
			{"level": "green", "text": _("The defects liability period has ended: release the retention.")}
		)
	order = {"red": 0, "orange": 1, "blue": 2, "green": 3}
	return sorted(alerts, key=lambda a: order[a["level"]])


# ---------------------------------------------------------------- client portal
@frappe.whitelist()
def site_photo(name: str):
	"""A site photo the project team chose to share with the client (served without exposing the report)."""
	row = frappe.db.get_value(
		"Site Daily Photo", name, ["parent", "parenttype", "photo", "share_with_client"], as_dict=True
	)
	report = (
		frappe.db.get_value(
			"Site Daily Report", row.parent, ["construction_project", "docstatus"], as_dict=True
		)
		if row and row.parenttype == "Site Daily Report"
		else None
	)
	if not (row and row.share_with_client and report and report.docstatus == 1):
		raise frappe.PermissionError
	if not can_view_project(report.construction_project):
		raise frappe.PermissionError
	file_name = frappe.db.get_value("File", {"file_url": row.photo}, "name")
	if not file_name:
		raise frappe.DoesNotExistError
	file = frappe.get_doc("File", file_name)
	frappe.local.response.filename = file.file_name or "photo.jpg"
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline"


@frappe.whitelist()
def certificate_pdf(name: str):
	"""PDF of a submitted interim payment certificate, for the client portal."""
	values = frappe.db.get_value(
		"Interim Payment Certificate", name, ["construction_project", "docstatus"], as_dict=True
	)
	if not values or values.docstatus != 1 or not can_view_project(values.construction_project):
		raise frappe.PermissionError
	frappe.local.flags.ignore_print_permissions = True
	try:
		pdf = frappe.get_print("Interim Payment Certificate", name, PORTAL_PRINT_FORMAT, as_pdf=True)
	finally:
		frappe.local.flags.ignore_print_permissions = False
	frappe.local.response.filename = f"{name}.pdf"
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"
