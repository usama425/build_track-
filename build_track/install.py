import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

ROLES = {
	# role: desk access
	"Construction Manager": 1,
	"Quantity Surveyor": 1,
	"Site Engineer": 1,
	"Customer": 0,  # ERPNext's portal role; created only if missing
}

TRADES = [
	"General Labourer",
	"Mason",
	"Carpenter",
	"Steel Fixer",
	"Concrete Finisher",
	"Electrician",
	"Plumber",
	"Painter",
	"Welder",
	"Plant Operator",
	"Scaffolder",
	"Foreman",
]

CM, QS, SE = "Construction Manager", "Quantity Surveyor", "Site Engineer"

# Read access to the ERPNext masters our roles pick from. Account and Item are needed by anyone who
# creates invoices (ERPNext checks them for the logged-in user even when the invoice is system-made).
READ_ACCESS = {
	"Customer": (CM, QS, SE),
	"Supplier": (CM, QS, SE),
	"Item": (CM, QS, SE),
	"UOM": (CM, QS, SE),
	"Project": (CM, QS, SE),
	"Company": (CM, QS),
	"Cost Center": (CM, QS),
	"Account": (CM, QS),
	"Warehouse": (CM, QS),
	"Project Type": (CM,),
	"Sales Taxes and Charges Template": (CM,),
	"Purchase Taxes and Charges Template": (CM,),
}


def get_custom_fields() -> dict:
	"""Links added to ERPNext documents. BOQ tags go next to each line's project."""
	ro = {"read_only": 1, "no_copy": 1}

	def boq_tag(after="project"):
		return [
			{
				"fieldname": "bt_boq_item",
				"fieldtype": "Link",
				"label": "BOQ Item",
				"options": "BOQ Item",
				"insert_after": after,
				"search_index": 1,
				"description": "BuildTrack: charge this line to a BOQ item.",
			},
			{
				"fieldname": "bt_cost_type",
				"fieldtype": "Select",
				"label": "Cost Type",
				"options": "\nMaterial\nLabour\nEquipment\nSubcontract\nOther",
				"insert_after": "bt_boq_item",
				"depends_on": "eval:doc.bt_boq_item",
			},
		]

	return {
		"Project": [
			{
				"fieldname": "bt_construction_project",
				"fieldtype": "Link",
				"label": "Construction Project",
				"options": "Construction Project",
				"insert_after": "project_type",
				**ro,
			}
		],
		"Sales Invoice": [
			{
				"fieldname": "bt_interim_payment_certificate",
				"fieldtype": "Link",
				"label": "Interim Payment Certificate",
				"options": "Interim Payment Certificate",
				"insert_after": "project",
				"search_index": 1,
				**ro,
			}
		],
		"Purchase Invoice": [
			{
				"fieldname": "bt_subcontract_payment_certificate",
				"fieldtype": "Link",
				"label": "Subcontract Payment Certificate",
				"options": "Subcontract Payment Certificate",
				"insert_after": "project",
				"search_index": 1,
				**ro,
			},
			{
				"fieldname": "bt_equipment_hire",
				"fieldtype": "Link",
				"label": "Equipment Hire",
				"options": "Equipment Hire",
				"insert_after": "bt_subcontract_payment_certificate",
				"search_index": 1,
				**ro,
			},
		],
		"Journal Entry": [
			{
				"fieldname": "bt_reference_doctype",
				"fieldtype": "Link",
				"label": "BuildTrack Document Type",
				"options": "DocType",
				"insert_after": "user_remark",
				**ro,
			},
			{
				"fieldname": "bt_reference_name",
				"fieldtype": "Dynamic Link",
				"label": "BuildTrack Document",
				"options": "bt_reference_doctype",
				"insert_after": "bt_reference_doctype",
				"search_index": 1,
				**ro,
			},
		],
		"Purchase Invoice Item": boq_tag(),
		"Purchase Order Item": boq_tag(),
		"Purchase Receipt Item": boq_tag(),
		"Material Request Item": boq_tag(),
		"Stock Entry Detail": boq_tag(),
		"Journal Entry Account": boq_tag(),
	}


def after_install():
	create_roles()
	create_masters()
	create_custom_fields(get_custom_fields(), update=True)
	grant_read_access()
	setup_settings()
	frappe.db.commit()
	print(_("BuildTrack installed. Open /desk/buildtrack to get started."))


def after_migrate():
	create_custom_fields(get_custom_fields(), update=True)


def before_tests():
	frappe.clear_cache()
	after_install()


def before_uninstall():
	for doctype, fields in get_custom_fields().items():
		for field in fields:
			frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
		frappe.clear_cache(doctype=doctype)


def create_roles():
	for role, desk_access in ROLES.items():
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk_access}).insert(
				ignore_permissions=True
			)


def create_masters():
	for trade in TRADES:
		if not frappe.db.exists("Labour Trade", trade):
			frappe.get_doc({"doctype": "Labour Trade", "trade_name": trade}).insert(ignore_permissions=True)
	if frappe.db.exists("DocType", "Project Type") and not frappe.db.exists("Project Type", "Construction"):
		frappe.get_doc(
			{
				"doctype": "Project Type",
				"project_type": "Construction",
				"description": _("Created by BuildTrack"),
			}
		).insert(ignore_permissions=True)


def grant_read_access():
	"""Add read-only permission rules (Custom DocPerm) where a role has none yet. Never removes anything."""
	from frappe.permissions import add_permission

	for doctype, roles in READ_ACCESS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			customised = frappe.db.exists("Custom DocPerm", {"parent": doctype})
			source = "Custom DocPerm" if customised else "DocPerm"
			if frappe.db.exists(source, {"parent": doctype, "role": role, "permlevel": 0}):
				continue
			frappe.db.savepoint("buildtrack_perm")
			try:
				add_permission(doctype, role, 0, "read")
			except Exception:
				frappe.db.rollback(save_point="buildtrack_perm")
				frappe.log_error(title=f"BuildTrack: could not grant read on {doctype} to {role}")


def _default_company() -> str | None:
	company = frappe.db.get_single_value("Global Defaults", "default_company")
	return company or frappe.db.get_value("Company", {}, "name", order_by="creation asc")


def setup_settings():
	"""Fill BuildTrack Settings from the DocType defaults and whatever ERPNext already has set up."""
	settings = frappe.get_single("BuildTrack Settings")
	for df in settings.meta.fields:
		if (
			df.default
			and df.fieldtype not in ("Section Break", "Column Break", "Tab Break")
			and settings.get(df.fieldname) in (None, "", 0)
			and df.fieldtype != "Check"
		):
			settings.set(df.fieldname, df.default)
	if settings.project_type and not frappe.db.exists("Project Type", settings.project_type):
		settings.project_type = None
	company = settings.company or _default_company()
	if company:
		settings.company = company
	settings.flags.ignore_mandatory = True
	settings.flags.ignore_permissions = True
	settings.save()

	if company:
		# Items need ERPNext's item groups and UOMs and accounts need a chart of accounts, which only exist
		# after the setup wizard. Never fail the install: the settings page has a button to do it later.
		frappe.db.savepoint("buildtrack_defaults")
		try:
			from build_track.construction_setup.doctype.buildtrack_settings.buildtrack_settings import (
				create_defaults,
			)

			create_defaults()
		except Exception:
			frappe.db.rollback(save_point="buildtrack_defaults")
			if hasattr(frappe, "clear_last_message"):
				frappe.clear_last_message()
