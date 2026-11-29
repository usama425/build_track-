import frappe
from frappe import _
from frappe.utils import flt

from build_track.utils.permissions import can_view_project
from build_track.utils.portal import build_context, s_curve_svg
from build_track.utils.progress import s_curve_data

no_cache = 1


def get_context(context):
	name = frappe.form_dict.get("project")
	build_context(context, _("Construction Project"))
	if not can_view_project(name):
		raise frappe.PermissionError(_("You do not have access to this project."))
	project = frappe.get_doc("Construction Project", name)
	context.title = project.project_title
	# only client-safe figures: never costs, budgets or margins
	context.project = frappe._dict(
		{
			field: project.get(field)
			for field in (
				"name",
				"project_title",
				"status",
				"site_address",
				"contract_no",
				"consultant",
				"start_date",
				"planned_end_date",
				"revised_end_date",
				"extension_days",
				"practical_completion_date",
				"dlp_end_date",
				"physical_progress",
				"planned_progress",
				"original_contract_value",
				"variations_value",
				"revised_contract_value",
				"certified_to_date",
				"retention_held",
				"advance_recovered",
				"last_site_report",
			)
		}
	)
	context.milestones = project.milestones
	curve = s_curve_data(name, "Monthly")
	context.curve_svg = s_curve_svg(curve["labels"], curve["rows"])
	context.certificates = frappe.get_all(
		"Interim Payment Certificate",
		filters={"construction_project": name, "docstatus": 1},
		fields=[
			"name",
			"ipc_no",
			"period_to",
			"gross_value_to_date",
			"gross_this_period",
			"retention_this_period",
			"advance_recovery_this_period",
			"amount_due",
			"status",
		],
		order_by="ipc_no desc",
	)
	context.variations = frappe.get_all(
		"Variation Order",
		filters={"construction_project": name, "docstatus": 1},
		fields=["vo_no", "vo_date", "title", "net_change", "time_extension_days"],
		order_by="vo_no desc",
	)
	context.photos = frappe.db.sql(
		"""select p.name, p.caption, p.location, r.report_date from `tabSite Daily Photo` p
		join `tabSite Daily Report` r on r.name = p.parent
		where r.construction_project = %s and r.docstatus = 1 and p.share_with_client = 1 and p.photo is not null
		order by r.report_date desc, p.idx asc limit 24""",
		name,
		as_dict=True,
	)
	context.behind = flt(project.planned_progress) - flt(project.physical_progress)
	return context
