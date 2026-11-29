import frappe
from frappe import _

SETTINGS = "BuildTrack Settings"

# Contract terms copied from the settings to new projects / subcontracts when left empty
TERM_FIELDS = (
	"retention_percent",
	"retention_limit_percent",
	"advance_recovery_percent",
	"recovery_start_percent",
	"full_recovery_percent",
	"payment_terms_days",
)


def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def setting(fieldname, default=None):
	value = get_settings().get(fieldname)
	return default if value in (None, "") else value


def settings_link() -> str:
	return '<a href="/desk/buildtrack-settings">' + _("BuildTrack Settings") + "</a>"


def require_setting(fieldname: str, label: str):
	value = get_settings().get(fieldname)
	if not value:
		frappe.throw(
			_("Set {0} in {1} first (or click Create Default Accounts and Items there).").format(
				frappe.bold(_(label)), settings_link()
			),
			title=_("Setup Required"),
		)
	return value


def default_company() -> str | None:
	return (
		setting("company")
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
	)


def copy_terms(doc, source=None):
	"""Fill empty contract terms on `doc` from `source` (a project) or from the settings."""
	source = source or get_settings()
	for field in TERM_FIELDS:
		if doc.meta.has_field(field) and doc.get(field) is None:
			doc.set(field, source.get(field) or 0)
