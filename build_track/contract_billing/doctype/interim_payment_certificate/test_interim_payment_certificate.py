# Copyright (c) 2026, Usama Abdullah and contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from build_track.tests.factories import (
	approved_project,
	boq_item_name,
	make_site_report,
	require_company,
	setup_billing,
)


class TestInterimPaymentCertificate(FrappeTestCase):
	def setUp(self):
		require_company(self)
		setup_billing()
		# contract 10,000: retention 10% capped at 5% (500); advance 2,000 recovered at 25% above 10% certified
		self.project = approved_project(advance_amount=2000)

	def tearDown(self):
		frappe.db.rollback()

	def make_ipc(self, period_to, submit=True):
		ipc = frappe.get_doc(
			{
				"doctype": "Interim Payment Certificate",
				"construction_project": self.project.name,
				"period_to": period_to,
			}
		).insert()
		if submit:
			ipc.submit()
		return ipc

	def test_certificates_are_cumulative(self):
		make_site_report(self.project, [("1.1", 40)], date=add_days(nowdate(), -20))
		first = self.make_ipc(add_days(nowdate(), -15))
		self.assertEqual(first.ipc_no, 1)
		self.assertEqual(first.gross_value_to_date, 2000)  # 40 x 50
		self.assertEqual(first.retention_this_period, 200)
		self.assertEqual(first.advance_recovery_this_period, 250)  # 25% of (2000 - 1000)
		self.assertEqual(first.amount_due, 1550)
		self.assertEqual(
			frappe.db.get_value("BOQ Item", boq_item_name(self.project, "1.1"), "certified_qty"), 40
		)
		self.assertTrue(first.sales_invoice)
		self.assertEqual(frappe.db.get_value("Sales Invoice", first.sales_invoice, "docstatus"), 0)

		make_site_report(self.project, [("1.1", 60), ("1.2", 100)], date=add_days(nowdate(), -5))
		second = self.make_ipc(nowdate())
		self.assertEqual(second.ipc_no, 2)
		self.assertEqual(second.previous_gross_value, 2000)
		self.assertEqual(second.gross_value_to_date, 7500)  # 100 x 50 + 100 x 25
		self.assertEqual(second.retention_to_date, 500)  # capped at 5% of 10,000
		self.assertEqual(second.retention_this_period, 300)
		self.assertEqual(second.advance_recovered_to_date, 1625)  # 25% of (7500 - 1000)
		self.assertEqual(second.amount_due, 5500 - 300 - 1375)

		self.assertRaises(frappe.ValidationError, first.cancel)  # the later certificate goes first
		draft_invoice = second.sales_invoice
		self.assertTrue(draft_invoice)
		second.cancel()
		self.assertFalse(
			frappe.db.exists("Sales Invoice", draft_invoice)
		)  # draft invoices go with the certificate
		self.assertEqual(
			frappe.db.get_value("BOQ Item", boq_item_name(self.project, "1.1"), "certified_qty"), 40
		)

	def test_lump_sum_cannot_exceed_contract_quantity(self):
		frappe.db.set_value("Construction Project", self.project.name, "contract_type", "Lump Sum")
		ipc = frappe.get_doc(
			{
				"doctype": "Interim Payment Certificate",
				"construction_project": self.project.name,
				"period_to": nowdate(),
				"items": [{"boq_item": boq_item_name(self.project, "1.1"), "cumulative_qty": 150}],
			}
		)
		self.assertRaises(frappe.ValidationError, ipc.insert)
