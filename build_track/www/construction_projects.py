import frappe
from frappe import _

from build_track.utils.portal import build_context

no_cache = 1


def get_context(context):
	build_context(context, _("My Construction Projects"))
	context.projects = (
		frappe.get_all(
			"Construction Project",
			filters={"name": ("in", context.project_names)},
			fields=[
				"name",
				"project_title",
				"customer_name",
				"status",
				"site_address",
				"start_date",
				"revised_end_date",
				"physical_progress",
				"planned_progress",
				"revised_contract_value",
				"certified_to_date",
				"last_site_report",
			],
			order_by="start_date desc",
		)
		if context.project_names
		else []
	)
	return context
