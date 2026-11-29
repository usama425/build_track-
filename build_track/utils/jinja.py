"""Helpers available in BuildTrack print formats (see `jinja` in hooks.py)."""

import frappe

from build_track.utils import boq


def get_boq_lines(boq_name: str) -> list[dict]:
	return boq.get_boq_lines(boq_name) if boq_name else []


def get_company_details(company=None):
	company = company or frappe.db.get_single_value("BuildTrack Settings", "company")
	if not company:
		return frappe._dict()
	return frappe._dict(
		frappe.db.get_value(
			"Company",
			company,
			["company_name", "company_logo", "phone_no", "email", "website", "tax_id"],
			as_dict=True,
		)
		or {}
	)


def get_project_details(construction_project: str):
	if not construction_project:
		return frappe._dict()
	return frappe._dict(
		frappe.db.get_value(
			"Construction Project",
			construction_project,
			[
				"name",
				"project_title",
				"customer_name",
				"contract_no",
				"consultant",
				"site_address",
				"start_date",
				"revised_end_date",
				"contract_type",
				"retention_percent",
				"retention_limit_percent",
				"advance_amount",
				"revised_contract_value",
				"original_contract_value",
				"variations_value",
			],
			as_dict=True,
		)
		or {}
	)


def get_bill_titles(construction_project: str) -> dict:
	boq_name = boq.boq_of_project(construction_project) if construction_project else None
	if not boq_name:
		return {}
	return dict(
		frappe.get_all(
			"BOQ Bill",
			filters={"parent": boq_name, "parenttype": "BOQ"},
			fields=["bill_no", "title"],
			as_list=True,
		)
	)
