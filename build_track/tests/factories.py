"""Test data builders. They need ERPNext on a site where the setup wizard has run (a company with a chart of
accounts); tests skip themselves otherwise."""

import frappe
from frappe.utils import add_days, add_months, nowdate


def get_company() -> str | None:
	return frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
		"Company", {}, "name"
	)


def require_company(testcase) -> str:
	company = get_company()
	if not company:
		testcase.skipTest("needs a company: run the ERPNext setup wizard on the test site first")
	return company


def _uom() -> str:
	return "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")


def make_customer(name="_BT Client") -> str:
	if frappe.db.exists("Customer", name):
		return name
	group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or frappe.db.get_value(
		"Customer Group", {}, "name"
	)
	territory = frappe.db.get_value("Territory", {"is_group": 0}, "name") or frappe.db.get_value(
		"Territory", {}, "name"
	)
	return (
		frappe.get_doc(
			{"doctype": "Customer", "customer_name": name, "customer_group": group, "territory": territory}
		)
		.insert()
		.name
	)


def make_supplier(name="_BT Subcontractor") -> str:
	if frappe.db.exists("Supplier", name):
		return name
	group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name") or frappe.db.get_value(
		"Supplier Group", {}, "name"
	)
	return (
		frappe.get_doc({"doctype": "Supplier", "supplier_name": name, "supplier_group": group}).insert().name
	)


def make_project(title="_BT Harbour Tower", **values):
	doc = frappe.get_doc(
		{
			"doctype": "Construction Project",
			"project_title": title,
			"customer": make_customer(),
			"company": get_company(),
			"start_date": add_days(nowdate(), -60),
			"planned_end_date": add_months(nowdate(), 10),
			"retention_percent": 10,
			"retention_limit_percent": 5,
			"advance_amount": 0,
			"advance_recovery_percent": 25,
			"recovery_start_percent": 10,
			"full_recovery_percent": 80,
			"payment_terms_days": 30,
			**values,
		}
	).insert()
	return doc


def boq_of(project) -> str:
	return frappe.db.get_value("BOQ", {"construction_project": project.name}, "name")


def make_boq_item(project, item_no, qty, rate, budget_rate=0, bill_no="1"):
	return frappe.get_doc(
		{
			"doctype": "BOQ Item",
			"boq": boq_of(project),
			"bill_no": bill_no,
			"item_no": item_no,
			"description": f"Test work {item_no}",
			"uom": _uom(),
			"original_qty": qty,
			"rate": rate,
			"resources": [
				{
					"resource_type": "Material",
					"description": "Materials",
					"qty_per_unit": 1,
					"rate": budget_rate,
				}
			]
			if budget_rate
			else [],
		}
	).insert()


def approved_project(items=(("1.1", 100, 50, 30), ("1.2", 200, 25, 20)), **values):
	"""A project with an approved BOQ. Items: (item no, qty, rate, budget rate)."""
	project = make_project(**values)
	for item_no, qty, rate, budget in items:
		make_boq_item(project, item_no, qty, rate, budget)
	frappe.get_doc("BOQ", boq_of(project)).approve()
	project.reload()
	project.set_status("In Progress")
	project.reload()
	return project


def boq_item_name(project, item_no) -> str:
	return f"{project.name}-{item_no}"


def make_site_report(project, progress=(), date=None, submit=True, **values):
	"""progress: (item no, qty done) pairs."""
	doc = frappe.get_doc(
		{
			"doctype": "Site Daily Report",
			"construction_project": project.name,
			"report_date": date or nowdate(),
			"progress": [
				{"boq_item": boq_item_name(project, item_no), "qty_done": qty} for item_no, qty in progress
			],
			**values,
		}
	).insert()
	if submit:
		doc.submit()
	return doc


def setup_billing():
	"""Billing items and retention accounts for the default company."""
	from build_track.construction_setup.doctype.buildtrack_settings.buildtrack_settings import create_defaults

	settings = frappe.get_single("BuildTrack Settings")
	settings.company = get_company()
	settings.auto_submit_invoices = 0
	settings.flags.ignore_mandatory = True
	settings.save()
	create_defaults()
	frappe.clear_document_cache("BuildTrack Settings", "BuildTrack Settings")
