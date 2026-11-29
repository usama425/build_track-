# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from build_track.site_operations.doctype.equipment_hire.equipment_hire import compute_bill
from build_track.tests.factories import approved_project, make_site_report, make_supplier, require_company


class TestEquipmentHire(FrappeTestCase):
	def setUp(self):
		require_company(self)
		self.project = approved_project()

	def tearDown(self):
		frappe.db.rollback()

	def make_hire(self, **values):
		hire = frappe.get_doc(
			{
				"doctype": "Equipment Hire",
				"construction_project": self.project.name,
				"ownership": "Hired",
				"supplier": make_supplier("_BT Plant Hire"),
				"equipment_type": "Excavator",
				"equipment_name": "_BT 20t Excavator",
				"rate_basis": "Per Day",
				"rate": 300,
				"mobilisation_charge": 500,
				"hire_start": add_days(nowdate(), -9),
				**values,
			}
		).insert()
		hire.submit()
		return hire

	def test_daily_bill_with_mobilisation(self):
		hire = self.make_hire()
		bill = compute_bill(hire, nowdate())
		self.assertEqual(bill["units"], 10)
		self.assertTrue(bill["mobilisation"])
		self.assertEqual(bill["amount"], 10 * 300 + 500)

	def test_usage_and_hourly_bill_from_site_reports(self):
		hire = self.make_hire(rate_basis="Per Hour", rate=45, minimum_hours_per_day=6, mobilisation_charge=0)
		for days_ago, worked, idle in ((3, 7, 1), (2, 2, 0), (1, 9, 0)):
			make_site_report(
				self.project,
				date=add_days(nowdate(), -days_ago),
				equipment=[{"equipment_hire": hire.name, "hours_worked": worked, "idle_hours": idle}],
			)
		hire.reload()
		self.assertEqual(hire.total_hours_worked, 18)
		self.assertEqual(hire.total_idle_hours, 1)
		bill = compute_bill(hire, nowdate())
		self.assertEqual(bill["units"], 8 + 6 + 9)  # the 2-hour day is billed at the 6-hour minimum
		self.assertEqual(bill["days_logged"], 3)

	def test_off_hire_before_last_use_is_refused(self):
		hire = self.make_hire()
		make_site_report(
			self.project, date=nowdate(), equipment=[{"equipment_hire": hire.name, "hours_worked": 5}]
		)
		hire.reload()
		self.assertRaises(frappe.ValidationError, hire.off_hire, add_days(nowdate(), -1))
		hire.off_hire(nowdate())
		self.assertEqual(frappe.db.get_value("Equipment Hire", hire.name, "status"), "Off-Hired")
