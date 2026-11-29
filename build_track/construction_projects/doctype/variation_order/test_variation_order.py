# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from build_track.tests.factories import approved_project, boq_item_name, require_company


class TestVariationOrder(FrappeTestCase):
	def setUp(self):
		require_company(self)
		self.project = approved_project()

	def tearDown(self):
		frappe.db.rollback()

	def make_vo(self, rows, days=0):
		return frappe.get_doc(
			{
				"doctype": "Variation Order",
				"construction_project": self.project.name,
				"title": "Client change",
				"time_extension_days": days,
				"items": rows,
			}
		).insert()

	def test_new_item_and_quantity_change(self):
		vo = self.make_vo(
			[
				{"change_type": "Change Quantity", "boq_item": boq_item_name(self.project, "1.1"), "qty": 20},
				{
					"change_type": "New Item",
					"bill_no": "1",
					"item_no": "1.9",
					"description": "Extra wall",
					"uom": frappe.db.get_value("BOQ Item", boq_item_name(self.project, "1.1"), "uom"),
					"qty": 10,
					"rate": 40,
					"budget_rate": 30,
				},
			],
			days=14,
		)
		self.assertEqual(vo.net_change, 20 * 50 + 10 * 40)
		vo.submit()
		self.assertEqual(vo.vo_no, 1)
		changed = frappe.get_doc("BOQ Item", boq_item_name(self.project, "1.1"))
		self.assertEqual(changed.qty, 120)
		added = frappe.get_doc("BOQ Item", boq_item_name(self.project, "1.9"))
		self.assertEqual(added.variation_order, vo.name)
		self.assertEqual(added.budget_amount, 300)
		project = frappe.get_doc("Construction Project", self.project.name)
		self.assertEqual(project.extension_days, 14)
		self.assertEqual(project.variations_value, 1400)

		vo.cancel()
		self.assertEqual(frappe.db.get_value("BOQ Item", boq_item_name(self.project, "1.1"), "qty"), 100)
		self.assertFalse(frappe.db.exists("BOQ Item", boq_item_name(self.project, "1.9")))
		self.assertEqual(frappe.db.get_value("Construction Project", self.project.name, "extension_days"), 0)

	def test_cannot_omit_below_certified(self):
		frappe.db.set_value("BOQ Item", boq_item_name(self.project, "1.1"), "certified_qty", 90)
		self.assertRaises(
			frappe.ValidationError,
			self.make_vo,
			[{"change_type": "Change Quantity", "boq_item": boq_item_name(self.project, "1.1"), "qty": -20}],
		)
