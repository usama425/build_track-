"""Row-level permissions.

* Construction Managers, Quantity Surveyors and Accounts users see every project.
* Site Engineers (with no wider role) see only the projects they run: as project manager, site engineer or
  team member, and the BOQs, site reports, equipment and subcontracts of those projects.
* Clients (ERPNext's "Customer" portal role) see their own projects in the portal; the portal pages check
  access themselves and never expose desk documents.
"""

import frappe

WIDE_ROLES = {
	"System Manager",
	"Construction Manager",
	"Quantity Surveyor",
	"Accounts User",
	"Accounts Manager",
}
APP_ROLES = {"System Manager", "Construction Manager", "Quantity Surveyor", "Site Engineer"}

# doctype -> field holding the Construction Project
PROJECT_FIELD = {
	"Construction Project": "name",
	"BOQ": "construction_project",
	"BOQ Item": "construction_project",
	"Variation Order": "construction_project",
	"Site Daily Report": "construction_project",
	"Equipment Hire": "construction_project",
	"Subcontract": "construction_project",
}


def _roles(user=None) -> set:
	return set(frappe.get_roles(user or frappe.session.user))


def has_app_permission() -> bool:
	return frappe.session.user == "Administrator" or bool(_roles() & APP_ROLES)


def is_site_only(user=None) -> bool:
	"""True for users whose only BuildTrack role is Site Engineer."""
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	roles = _roles(user)
	return "Site Engineer" in roles and not roles & WIDE_ROLES


def projects_for_user(user=None) -> list[str]:
	"""Construction projects a user takes part in (cached for the request)."""
	user = user or frappe.session.user
	cache = getattr(frappe.local, "buildtrack_user_projects", None)
	if cache is None:
		cache = frappe.local.buildtrack_user_projects = {}
	if user not in cache:
		names = set(frappe.get_all("Construction Project", filters={"site_engineer": user}, pluck="name"))
		names |= set(frappe.get_all("Construction Project", filters={"project_manager": user}, pluck="name"))
		names |= set(
			frappe.get_all(
				"Construction Project Team",
				filters={"user": user, "parenttype": "Construction Project"},
				pluck="parent",
			)
		)
		cache[user] = sorted(names)
	return cache[user]


def _in(values) -> str:
	return "({})".format(", ".join(frappe.db.escape(v) for v in values)) if values else "('')"


def _query(doctype: str, user=None) -> str:
	user = user or frappe.session.user
	if not is_site_only(user):
		return ""
	return f"`tab{doctype}`.`{PROJECT_FIELD[doctype]}` in {_in(projects_for_user(user))}"


def _has(doc, user=None) -> bool:
	user = user or frappe.session.user
	if not is_site_only(user):
		return True
	project = doc.get(PROJECT_FIELD[doc.doctype])
	# new documents: allow the form to open, the project link is validated on save
	return not project or project in projects_for_user(user)


# permission_query_conditions hooks
def project_query(user=None, doctype=None):
	return _query("Construction Project", user)


def boq_query(user=None, doctype=None):
	return _query("BOQ", user)


def boq_item_query(user=None, doctype=None):
	return _query("BOQ Item", user)


def variation_query(user=None, doctype=None):
	return _query("Variation Order", user)


def site_report_query(user=None, doctype=None):
	return _query("Site Daily Report", user)


def equipment_query(user=None, doctype=None):
	return _query("Equipment Hire", user)


def subcontract_query(user=None, doctype=None):
	return _query("Subcontract", user)


# has_permission hook (same rule for every project document)
def has_project_permission(doc, ptype=None, user=None):
	return _has(doc, user)


def reset_cache(doc=None, method=None):
	if hasattr(frappe.local, "buildtrack_user_projects"):
		del frappe.local.buildtrack_user_projects


# ---------------------------------------------------------------- client portal
def get_customers_for_user(user=None) -> list[str]:
	"""Customers a portal login may act for (Contact links and Customer → Portal Users)."""
	user = user or frappe.session.user
	via_contact = frappe.db.sql(
		"""select distinct dl.link_name from `tabContact` c
		join `tabDynamic Link` dl on dl.parent = c.name and dl.parenttype = 'Contact'
		where c.user = %s and dl.link_doctype = 'Customer'""",
		user,
		pluck=True,
	)
	# ERPNext 15 added a Portal Users table to Customer
	via_portal = (
		frappe.get_all("Portal User", filters={"user": user, "parenttype": "Customer"}, pluck="parent")
		if frappe.db.table_exists("Portal User")
		else []
	)
	return sorted(set(via_contact) | set(via_portal))


def is_staff(user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(_roles(user) & (WIDE_ROLES | {"Site Engineer"}))


def portal_projects(user=None) -> list[str]:
	"""Construction projects visible to a portal user (staff see their desk projects)."""
	user = user or frappe.session.user
	if user == "Guest":
		return []
	if is_staff(user):
		if is_site_only(user):
			return projects_for_user(user)
		return frappe.get_all("Construction Project", pluck="name")
	customers = get_customers_for_user(user)
	if not customers:
		return []
	return frappe.get_all(
		"Construction Project",
		filters={"customer": ("in", customers), "status": ("!=", "Cancelled")},
		pluck="name",
	)


def can_view_project(name: str, user=None) -> bool:
	return bool(name) and name in portal_projects(user)
