# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from build_track.tests.factories import approved_project, boq_item_name, make_site_report, require_company


class TestSiteDailyReport(FrappeTestCase):
	def setUp(self):
		require_company(self)
		self.project = approved_project()

	def tearDown(self):
		frappe.db.rollback()

	def test_progress_updates_the_boq(self):
		report = make_site_report(self.project, [("1.1", 25), ("1.2", 50)], date=add_days(nowdate(), -1))
		self.assertEqual(report.value_of_work_done, 25 * 50 + 50 * 25)
		item = frappe.get_doc("BOQ Item", boq_item_name(self.project, "1.1"))
		self.assertEqual(item.executed_qty, 25)
		self.assertEqual(item.progress_percent, 25)
		self.assertEqual(item.status, "In Progress")
		project = frappe.get_doc("Construction Project", self.project.name)
		# 1250 + 1250 done out of 5000 + 5000
		self.assertEqual(project.physical_progress, 25)
		report.cancel()
		self.assertEqual(
			frappe.db.get_value("BOQ Item", boq_item_name(self.project, "1.1"), "executed_qty"), 0
		)

	def test_progress_above_boq_quantity_is_blocked(self):
		make_site_report(self.project, [("1.1", 90)], date=add_days(nowdate(), -2))
		self.assertRaises(frappe.ValidationError, make_site_report, self.project, [("1.1", 20)])

	def test_one_report_per_day_and_shift(self):
		make_site_report(self.project, [("1.2", 10)], submit=False)
		self.assertRaises(frappe.ValidationError, make_site_report, self.project, [("1.2", 5)], submit=False)

	def test_labour_cost(self):
		trade = frappe.get_doc("Labour Trade", "Mason")
		trade.hourly_rate = 12
		trade.save()
		report = make_site_report(
			self.project,
			[],
			submit=False,
			labour=[{"trade": "Mason", "headcount": 4, "hours": 8, "overtime_hours": 2}],
		)
		self.assertEqual(report.total_headcount, 4)
		self.assertEqual(report.total_man_hours, 40)
		multiplier = frappe.get_cached_doc("BuildTrack Settings").overtime_multiplier or 1.5
		self.assertEqual(report.total_labour_cost, 4 * 12 * (8 + 2 * multiplier))
