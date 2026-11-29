# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from build_track.tests.factories import boq_of, make_boq_item, make_project, require_company


class TestBOQ(FrappeTestCase):
	def setUp(self):
		require_company(self)
		self.project = make_project()

	def tearDown(self):
		frappe.db.rollback()

	def test_cost_build_up_and_totals(self):
		item = make_boq_item(self.project, "1.1", qty=100, rate=50, budget_rate=30)
		self.assertEqual(item.name, f"{self.project.name}-1.1")
		self.assertEqual(item.amount, 5000)
		self.assertEqual(item.budget_amount, 3000)
		self.assertEqual(item.margin_percent, 40)
		make_boq_item(self.project, "1.2", qty=10, rate=100, budget_rate=90)
		boq = frappe.get_doc("BOQ", boq_of(self.project))
		self.assertEqual(boq.revised_contract_value, 6000)
		self.assertEqual(boq.budget_cost, 3900)
		self.assertEqual(boq.bills[0].item_count, 2)

	def test_bill_must_exist(self):
		self.assertRaises(frappe.ValidationError, make_boq_item, self.project, "9.1", 1, 1, 0, "9")

	def test_approved_boq_is_locked(self):
		item = make_boq_item(self.project, "1.1", qty=100, rate=50)
		frappe.get_doc("BOQ", boq_of(self.project)).approve()
		item.reload()
		item.rate = 60
		self.assertRaises(frappe.ValidationError, item.save)
		self.assertRaises(frappe.ValidationError, make_boq_item, self.project, "1.3", 5, 5)
		# the cost build-up stays editable
		item.reload()
		item.append(
			"resources", {"resource_type": "Labour", "description": "Gang", "qty_per_unit": 0.5, "rate": 20}
		)
		item.save()
		self.assertEqual(item.labour_budget, 1000)
