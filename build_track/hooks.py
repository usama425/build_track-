app_name = "build_track"
app_title = "BuildTrack"
app_publisher = "Usama Abdullah"
app_description = "Construction project costing and progress billing on ERPNext: bills of quantities with cost build-ups, variation orders, site daily reports with photos, equipment hire, interim payment certificates with retention and advance recovery, subcontractor certificates, earned value and S-curves"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe", "erpnext"]

add_to_apps_screen = [
	{
		"name": "build_track",
		"logo": "/assets/build_track/images/buildtrack-logo.svg",
		"title": "BuildTrack",
		"route": "/desk/buildtrack",
		"has_permission": "build_track.utils.permissions.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/build_track/css/build_track.css"
app_include_js = "/assets/build_track/js/build_track.js"
web_include_css = "/assets/build_track/css/build_track_portal.css"

# BOQ item pickers on ERPNext purchase, stock and journal lines; a link back from ERPNext's Project
doctype_js = {
	"Purchase Order": "public/js/boq_tagging.js",
	"Purchase Receipt": "public/js/boq_tagging.js",
	"Purchase Invoice": "public/js/boq_tagging.js",
	"Material Request": "public/js/boq_tagging.js",
	"Stock Entry": "public/js/boq_tagging.js",
	"Journal Entry": "public/js/boq_tagging.js",
	"Project": "public/js/project.js",
}

# BuildTrack documents on ERPNext's Project, Customer and Supplier dashboards
override_doctype_dashboards = {
	"Project": "build_track.overrides.dashboards.project_dashboard",
	"Customer": "build_track.overrides.dashboards.customer_dashboard",
	"Supplier": "build_track.overrides.dashboards.supplier_dashboard",
}

# Installation
after_install = "build_track.install.after_install"
after_migrate = "build_track.install.after_migrate"
before_uninstall = "build_track.install.before_uninstall"
before_tests = "build_track.install.before_tests"

# Client portal (ERPNext's "Customer" role, linked through Contact → Customer or Customer → Portal Users)
portal_menu_items = [
	{"title": "My Construction Projects", "route": "/construction-projects", "role": "Customer"},
]

# Site Engineers only see the projects they work on
permission_query_conditions = {
	"Construction Project": "build_track.utils.permissions.project_query",
	"BOQ": "build_track.utils.permissions.boq_query",
	"BOQ Item": "build_track.utils.permissions.boq_item_query",
	"Variation Order": "build_track.utils.permissions.variation_query",
	"Site Daily Report": "build_track.utils.permissions.site_report_query",
	"Equipment Hire": "build_track.utils.permissions.equipment_query",
	"Subcontract": "build_track.utils.permissions.subcontract_query",
}

has_permission = {
	"Construction Project": "build_track.utils.permissions.has_project_permission",
	"BOQ": "build_track.utils.permissions.has_project_permission",
	"BOQ Item": "build_track.utils.permissions.has_project_permission",
	"Variation Order": "build_track.utils.permissions.has_project_permission",
	"Site Daily Report": "build_track.utils.permissions.has_project_permission",
	"Equipment Hire": "build_track.utils.permissions.has_project_permission",
	"Subcontract": "build_track.utils.permissions.has_project_permission",
}

_tagging = "build_track.utils.tagging.validate_boq_tags"
_accounting = "build_track.utils.accounting"

doc_events = {
	# Certificates → invoices → retention journals, kept in sync both ways
	"Sales Invoice": {
		"on_submit": f"{_accounting}.on_invoice_submit",
		"before_cancel": f"{_accounting}.before_invoice_cancel",
		"on_cancel": f"{_accounting}.on_invoice_cancel",
		"on_trash": f"{_accounting}.on_invoice_trash",
	},
	"Purchase Invoice": {
		"validate": _tagging,
		"on_submit": f"{_accounting}.on_invoice_submit",
		"before_cancel": f"{_accounting}.before_invoice_cancel",
		"on_cancel": f"{_accounting}.on_invoice_cancel",
		"on_trash": f"{_accounting}.on_invoice_trash",
	},
	"Journal Entry": {
		"validate": _tagging,
		"before_cancel": f"{_accounting}.before_journal_entry_cancel",
		"on_cancel": f"{_accounting}.on_journal_entry_cancel",
	},
	"Payment Entry": {
		"on_submit": f"{_accounting}.on_payment_entry_change",
		"on_cancel": f"{_accounting}.on_payment_entry_change",
	},
	# lines charged to a BOQ item
	"Purchase Order": {"validate": _tagging},
	"Purchase Receipt": {"validate": _tagging},
	"Material Request": {"validate": _tagging},
	"Stock Entry": {"validate": _tagging},
}

scheduler_events = {
	"daily": [
		"build_track.tasks.refresh_active_projects",
		"build_track.tasks.update_certificate_status",
		"build_track.tasks.remind_missing_site_reports",
		"build_track.tasks.flag_overdue_equipment",
		"build_track.tasks.remind_retention_due",
	],
}

jinja = {
	"methods": [
		"build_track.utils.jinja.get_boq_lines",
		"build_track.utils.jinja.get_company_details",
		"build_track.utils.jinja.get_project_details",
		"build_track.utils.jinja.get_bill_titles",
	],
}
