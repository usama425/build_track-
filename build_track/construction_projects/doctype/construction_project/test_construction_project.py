# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from build_track.tests.factories import boq_of, make_project, require_company


class TestConstructionProject(FrappeTestCase):
	def setUp(self):
		require_company(self)

	def tearDown(self):
		frappe.db.rollback()

	def test_creates_erpnext_project_and_boq(self):
		project = make_project()
		self.assertTrue(project.project)
		erp = frappe.db.get_value(
			"Project",
			project.project,
			["bt_construction_project", "percent_complete_method", "customer"],
			as_dict=True,
		)
		self.assertEqual(erp.bt_construction_project, project.name)
		self.assertEqual(erp.percent_complete_method, "Manual")
		self.assertEqual(erp.customer, project.customer)
		boq = frappe.get_doc("BOQ", boq_of(project))
		self.assertEqual(boq.status, "Draft")
		self.assertEqual([b.bill_no for b in boq.bills], ["1"])

	def test_terms_default_from_settings(self):
		settings = frappe.get_cached_doc("BuildTrack Settings")
		project = make_project(retention_percent=None, payment_terms_days=None)
		self.assertEqual(project.retention_percent, settings.retention_percent)
		self.assertEqual(project.payment_terms_days, settings.payment_terms_days)

	def test_status_flow(self):
		project = make_project()
		project.set_status("In Progress")
		self.assertEqual(frappe.db.get_value("Construction Project", project.name, "status"), "In Progress")
		project.reload()
		self.assertRaises(frappe.ValidationError, project.set_status, "Closed")
		project.set_status("Practical Completion")
		project.reload()
		self.assertTrue(project.dlp_end_date)
		self.assertEqual(frappe.db.get_value("Project", project.project, "status"), "Open")
		project.set_status("Closed")
		self.assertEqual(frappe.db.get_value("Project", project.project, "status"), "Completed")
