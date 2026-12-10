"""Pure-logic tests: no database needed."""

from datetime import date

try:
	from frappe.tests import UnitTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as UnitTestCase

from build_track.utils.calculations import (
	add_months,
	advance_recovery_to_date,
	can_transition,
	certificate_figures,
	cost_build_up,
	days_between,
	evm,
	hire_units,
	item_no_key,
	labour_line,
	measurement_line,
	months_fraction,
	overlap,
	period_buckets,
	planned_value_at,
	progress_fraction,
	release_amounts,
	resource_line,
	retention_to_date,
	s_curve,
	utilisation,
	valid_item_no,
)

TERMS = {
	"contract_value": 1_000_000,
	"retention_percent": 10,
	"retention_limit_percent": 5,
	"advance_amount": 100_000,
	"advance_recovery_percent": 25,
	"recovery_start_percent": 10,
	"full_recovery_percent": 80,
}


class TestRetention(UnitTestCase):
	def test_percentage_of_gross(self):
		self.assertEqual(retention_to_date(200_000, 10), 20_000)

	def test_capped_at_the_limit(self):
		# 10% of 700k = 70k, but the limit is 5% of a 1M contract
		self.assertEqual(retention_to_date(700_000, 10, 50_000), 50_000)

	def test_release_amounts_share_every_balance(self):
		self.assertEqual(release_amounts([1000, 333.33, 0], 50), [500.0, 166.67, 0.0])
		self.assertEqual(release_amounts([100], 150), [100.0])


class TestAdvanceRecovery(UnitTestCase):
	def test_nothing_before_the_start_threshold(self):
		self.assertEqual(advance_recovery_to_date(90_000, 100_000, 1_000_000, 25, 10, 80), 0)

	def test_rate_applies_above_the_threshold(self):
		# certified 300k, threshold 100k: 25% of 200k
		self.assertEqual(advance_recovery_to_date(300_000, 100_000, 1_000_000, 25, 10, 80), 50_000)

	def test_never_more_than_the_advance(self):
		self.assertEqual(advance_recovery_to_date(700_000, 100_000, 1_000_000, 25, 10, 0), 100_000)

	def test_fully_recovered_at_the_deadline(self):
		# 25% of (800k - 100k) is 175k anyway, but with a lower rate the deadline forces full recovery
		self.assertEqual(advance_recovery_to_date(800_000, 100_000, 1_000_000, 5, 10, 80), 100_000)

	def test_proportional_when_no_rate(self):
		# 100k advance over the 900k above the threshold: 450k certified above it recovers half
		self.assertEqual(advance_recovery_to_date(550_000, 100_000, 1_000_000, 0, 10, 0), 50_000)


class TestCertificates(UnitTestCase):
	def test_measurement_line_is_cumulative(self):
		line = measurement_line(rate=12.5, previous_qty=40, cumulative_qty=100, contract_qty=200)
		self.assertEqual(line["this_period_qty"], 60)
		self.assertEqual(line["previous_amount"], 500)
		self.assertEqual(line["cumulative_amount"], 1250)
		self.assertEqual(line["this_period_amount"], 750)
		self.assertEqual(line["percent_complete"], 50)

	def test_first_and_second_certificate(self):
		first = certificate_figures(300_000, None, TERMS)
		self.assertEqual(first["retention_to_date"], 30_000)
		self.assertEqual(first["advance_recovered_to_date"], 50_000)
		self.assertEqual(first["amount_due"], 220_000)

		second = certificate_figures(600_000, first, TERMS)
		self.assertEqual(second["gross_this_period"], 300_000)
		self.assertEqual(second["retention_this_period"], 20_000)  # capped at 50k in total
		self.assertEqual(second["advance_recovery_this_period"], 50_000)  # advance fully repaid
		self.assertEqual(second["amount_due"], 230_000)
		self.assertEqual(second["previous_net_value"], 220_000)
		self.assertEqual(second["percent_certified"], 60)

	def test_amount_due_never_negative(self):
		# a small certificate right at the full-recovery deadline cannot absorb the whole advance
		terms = {**TERMS, "advance_recovery_percent": 1}
		previous = certificate_figures(790_000, None, terms)
		late = certificate_figures(800_000, previous, terms)
		self.assertGreaterEqual(late["amount_due"], 0)
		self.assertEqual(late["amount_due"], 0)
		self.assertLess(late["advance_recovered_to_date"], 100_000)  # the rest carries over
		after = certificate_figures(900_000, late, terms)
		self.assertEqual(after["advance_recovered_to_date"], 100_000)

	def test_net_to_date_identity(self):
		figures = certificate_figures(450_000, certificate_figures(200_000, None, TERMS), TERMS)
		self.assertAlmostEqual(
			figures["net_value_to_date"],
			figures["gross_value_to_date"]
			- figures["retention_to_date"]
			- figures["advance_recovered_to_date"],
		)
		self.assertAlmostEqual(
			figures["amount_due"], figures["net_value_to_date"] - figures["previous_net_value"]
		)


class TestCostAndEarnedValue(UnitTestCase):
	def test_cost_build_up(self):
		resources = [
			{
				"resource_type": "Material",
				"qty_per_unit": 0.5,
				"rate": 100,
				"wastage_percent": 10,
			},  # 55 / unit
			{"resource_type": "Labour", "qty_per_unit": 2, "rate": 10},  # 20 / unit
			{"resource_type": "Equipment", "qty_per_unit": 0.25, "rate": 40},  # 10 / unit
		]
		build_up = cost_build_up(resources, 100)
		self.assertEqual(build_up["budget_rate"], 85)
		self.assertEqual(build_up["budget_amount"], 8500)
		self.assertEqual(build_up["by_type"]["Material"], 5500)
		self.assertEqual(build_up["by_type"]["Subcontract"], 0)

	def test_progress_fraction(self):
		self.assertEqual(progress_fraction(50, 200), 0.25)
		self.assertEqual(progress_fraction(300, 200), 1)
		self.assertEqual(progress_fraction(5, 0), 1)

	def test_evm_overrun(self):
		figures = evm(bac=100_000, ev=40_000, ac=50_000, pv=50_000)
		self.assertEqual(figures["cost_variance"], -10_000)
		self.assertEqual(figures["cpi"], 0.8)
		self.assertEqual(figures["spi"], 0.8)
		self.assertEqual(figures["eac"], 125_000)  # 50k spent + 60k remaining / 0.8
		self.assertEqual(figures["vac"], -25_000)

	def test_evm_without_cost(self):
		figures = evm(bac=100_000, ev=10_000, ac=0)
		self.assertIsNone(figures["cpi"])
		self.assertEqual(figures["eac"], 90_000)

	def test_labour_line(self):
		line = labour_line(headcount=5, hours=8, overtime_hours=2, hourly_rate=10, overtime_multiplier=1.5)
		self.assertEqual(line["man_hours"], 50)
		self.assertEqual(line["labour_cost"], 550)


class TestSchedule(UnitTestCase):
	def test_planned_value_is_linear(self):
		items = [(1000, date(2026, 1, 1), date(2026, 1, 10))]
		self.assertEqual(planned_value_at(items, date(2025, 12, 31)), 0)
		self.assertAlmostEqual(planned_value_at(items, date(2026, 1, 5)), 500)
		self.assertEqual(planned_value_at(items, date(2026, 2, 1)), 1000)

	def test_period_buckets(self):
		months = period_buckets(date(2026, 1, 15), date(2026, 3, 2))
		self.assertEqual(months[0], (date(2026, 1, 1), date(2026, 1, 31)))
		self.assertEqual(len(months), 3)
		weeks = period_buckets(date(2026, 11, 4), date(2026, 11, 16), "Weekly")  # Wed .. Mon
		self.assertEqual(weeks[0][0], date(2026, 11, 2))
		self.assertEqual(len(weeks), 3)

	def test_s_curve(self):
		periods = period_buckets(date(2026, 1, 1), date(2026, 3, 31))
		planned = [(900, date(2026, 1, 1), date(2026, 3, 31))]
		earned = [(date(2026, 1, 20), 200), (date(2026, 2, 10), 100)]
		certified = [(date(2026, 1, 31), 150), (date(2026, 2, 28), 280)]
		cost = [(date(2026, 1, 15), 120)]
		rows = s_curve(periods, planned, earned, certified, cost, 900, 600, as_of=date(2026, 2, 15))
		self.assertEqual([r["earned"] for r in rows], [22.22, 33.33, None])
		self.assertEqual([r["certified"] for r in rows], [16.67, 31.11, None])
		self.assertEqual(rows[0]["cost"], 20)
		self.assertEqual(rows[-1]["planned"], 100)

	def test_add_months_clamps_the_day(self):
		self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
		self.assertEqual(add_months(date(2026, 11, 15), 14), date(2028, 1, 15))


class TestEquipmentHire(UnitTestCase):
	def test_hourly_with_minimum(self):
		logs = [(6, 0, 0), (2, 1, 0), (0, 0, 8), (9, 0, 0)]
		# 8 (min), 8 (min), breakdown day not billed, 9
		self.assertEqual(hire_units("Per Hour", date(2026, 1, 1), date(2026, 1, 4), logs, 8), 25)

	def test_daily_less_breakdown_days(self):
		logs = [(8, 0, 0), (0, 0, 8)]
		self.assertEqual(hire_units("Per Day", date(2026, 1, 1), date(2026, 1, 10), logs), 9)

	def test_monthly_pro_rata(self):
		self.assertAlmostEqual(months_fraction(date(2026, 1, 16), date(2026, 2, 14)), 16 / 31 + 14 / 28)
		self.assertEqual(hire_units("Per Month", date(2026, 3, 1), date(2026, 3, 31), []), 1)

	def test_utilisation(self):
		self.assertEqual(utilisation(40, 10, 8), 50)
		self.assertEqual(utilisation(200, 10, 8), 100)


class TestHelpers(UnitTestCase):
	def test_item_numbers(self):
		self.assertTrue(valid_item_no("2.1.10"))
		self.assertTrue(valid_item_no("A-3"))
		self.assertFalse(valid_item_no("2/1"))
		self.assertFalse(valid_item_no(" 2.1"))
		self.assertEqual(
			sorted(["2.10", "2.9", "10.1", "2.9.1"], key=item_no_key), ["2.9", "2.9.1", "2.10", "10.1"]
		)

	def test_project_flow(self):
		self.assertTrue(can_transition("Planning", "In Progress"))
		self.assertTrue(can_transition("Practical Completion", "Closed"))
		self.assertFalse(can_transition("Planning", "Closed"))
		self.assertFalse(can_transition("Closed", "In Progress"))


class TestPeriodsAndResources(UnitTestCase):
	def test_days_between_is_inclusive(self):
		self.assertEqual(days_between(date(2026, 1, 1), date(2026, 1, 31)), 31)
		self.assertEqual(days_between(date(2026, 2, 1), date(2026, 1, 1)), 0)
		self.assertEqual(days_between(None, date(2026, 1, 1)), 0)

	def test_overlap(self):
		self.assertEqual(
			overlap(date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 20), date(2026, 2, 10)),
			(date(2026, 1, 20), date(2026, 1, 31)),
		)
		self.assertIsNone(overlap(date(2026, 1, 1), date(2026, 1, 10), date(2026, 1, 11), date(2026, 1, 20)))

	def test_resource_line_adds_wastage(self):
		line = resource_line(2, 10, 5, 3)
		self.assertEqual(line, {"amount_per_unit": 21.0, "total_qty": 6.3, "total_amount": 63.0})
		self.assertEqual(resource_line(None, 10, None, 3)["total_amount"], 0)
