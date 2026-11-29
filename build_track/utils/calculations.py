"""Construction finance and progress maths.

Pure Python (no Frappe imports), so every rule here can be unit tested without a site:
retention and advance recovery on payment certificates, cost build-ups, earned value,
planned progress, S-curves and equipment hire charges.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

COST_TYPES = ("Material", "Labour", "Equipment", "Subcontract", "Other")

PROJECT_FLOW = {
	"Planning": ("In Progress", "On Hold", "Cancelled"),
	"In Progress": ("On Hold", "Practical Completion", "Cancelled"),
	"On Hold": ("In Progress", "Cancelled"),
	"Practical Completion": ("Closed", "In Progress"),
	"Closed": (),
	"Cancelled": (),
}

ITEM_NO_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]*$")


# ---------------------------------------------------------------- basics
def money(value, precision: int = 2) -> float:
	"""Round half up (not banker's rounding), the way certificates are rounded on paper."""
	quantum = Decimal(1).scaleb(-precision)
	return float(Decimal(str(value or 0)).quantize(quantum, rounding=ROUND_HALF_UP))


def pct(part, whole, cap: float | None = None) -> float:
	if not whole:
		return 0.0
	value = float(part or 0) / float(whole) * 100
	return min(value, cap) if cap is not None else value


def can_transition(current: str, new: str) -> bool:
	return current == new or new in PROJECT_FLOW.get(current, ())


def valid_item_no(item_no: str | None) -> bool:
	return bool(item_no) and bool(ITEM_NO_PATTERN.match(item_no))


def item_no_key(item_no: str | None) -> tuple:
	"""Natural sort key: 2.9 < 2.10 < 10.1, letters after numbers."""
	parts = re.split(r"[.\-]", item_no or "")
	return tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in parts)


def add_months(d: date, months: int) -> date:
	month_index = d.month - 1 + int(months)
	year, month = d.year + month_index // 12, month_index % 12 + 1
	return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def days_between(start: date, end: date) -> int:
	"""Inclusive number of days, 0 if the range is empty."""
	return (end - start).days + 1 if start and end and end >= start else 0


def overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> tuple[date, date] | None:
	start, end = max(a_start, b_start), min(a_end, b_end)
	return (start, end) if end >= start else None


# ---------------------------------------------------------------- payment certificates
def measurement_line(rate, previous_qty, cumulative_qty, contract_qty=0) -> dict:
	"""One measured line on a payment certificate (amounts are cumulative, so rounding never drifts)."""
	rate, previous_qty, cumulative_qty = (
		float(rate or 0),
		float(previous_qty or 0),
		float(cumulative_qty or 0),
	)
	previous_amount = money(previous_qty * rate)
	cumulative_amount = money(cumulative_qty * rate)
	return {
		"this_period_qty": round(cumulative_qty - previous_qty, 6),
		"previous_amount": previous_amount,
		"cumulative_amount": cumulative_amount,
		"this_period_amount": money(cumulative_amount - previous_amount),
		"percent_complete": round(pct(cumulative_qty, contract_qty), 2) if contract_qty else 0.0,
	}


def retention_to_date(gross_to_date, retention_percent, limit_amount=0) -> float:
	"""Cumulative retention: a percentage of gross valuation, capped at the retention limit."""
	held = max(float(gross_to_date or 0), 0) * float(retention_percent or 0) / 100
	if limit_amount and float(limit_amount) > 0:
		held = min(held, float(limit_amount))
	return money(held)


def advance_recovery_to_date(
	gross_to_date,
	advance_amount,
	contract_value,
	recovery_percent=0,
	start_percent=0,
	full_percent=0,
) -> float:
	"""Cumulative advance recovered once `gross_to_date` has been certified.

	Recovery starts when certified value passes `start_percent` of the contract value. From there,
	`recovery_percent` of every further amount certified is deducted (0 = in proportion to the
	remaining contract value). If `full_percent` is set, whatever is left is recovered once certified
	value reaches it (FIDIC 14.2 style).
	"""
	gross, advance, contract = (
		float(gross_to_date or 0),
		float(advance_amount or 0),
		float(contract_value or 0),
	)
	if advance <= 0 or gross <= 0:
		return 0.0
	start = contract * float(start_percent or 0) / 100
	if full_percent and contract > 0 and gross >= contract * float(full_percent) / 100:
		return money(advance)
	if gross <= start:
		return 0.0
	rate = float(recovery_percent or 0) / 100
	if rate <= 0:
		rate = advance / (contract - start) if contract > start else 1.0
	return money(min(advance, (gross - start) * rate))


def certificate_figures(gross_to_date, previous: dict | None, terms: dict) -> dict:
	"""Valuation summary of an interim payment certificate.

	`previous` holds the to-date figures of the last submitted certificate (gross_value_to_date,
	retention_to_date, advance_recovered_to_date). `terms` holds contract_value, retention_percent,
	retention_limit_percent, advance_amount, advance_recovery_percent, recovery_start_percent and
	full_recovery_percent.

	The advance recovered on one certificate never exceeds what is left after retention, so the amount
	due is never negative; anything not recovered yet carries over to the next certificate.
	"""
	previous = previous or {}
	gross = money(gross_to_date)
	contract = float(terms.get("contract_value") or 0)
	prev_gross = money(previous.get("gross_value_to_date"))
	prev_retention = money(previous.get("retention_to_date"))
	prev_advance = money(previous.get("advance_recovered_to_date"))

	limit = contract * float(terms.get("retention_limit_percent") or 0) / 100
	retention = retention_to_date(gross, terms.get("retention_percent"), limit)

	advance = advance_recovery_to_date(
		gross,
		terms.get("advance_amount"),
		contract,
		terms.get("advance_recovery_percent"),
		terms.get("recovery_start_percent"),
		terms.get("full_recovery_percent"),
	)
	gross_this = money(gross - prev_gross)
	retention_this = money(retention - prev_retention)
	# never recover more than this certificate leaves after retention, and never hand recovery back
	room = max(money(gross_this - retention_this), 0)
	advance = max(min(advance, money(prev_advance + room)), prev_advance)
	advance_this = money(advance - prev_advance)

	net = money(gross - retention - advance)
	prev_net = money(prev_gross - prev_retention - prev_advance)
	return {
		"gross_value_to_date": gross,
		"retention_to_date": retention,
		"advance_recovered_to_date": advance,
		"net_value_to_date": net,
		"previous_gross_value": prev_gross,
		"previous_net_value": prev_net,
		"gross_this_period": gross_this,
		"retention_this_period": retention_this,
		"advance_recovery_this_period": advance_this,
		"amount_due": money(net - prev_net),
		"percent_certified": round(pct(gross, contract), 2) if contract else 0.0,
	}


def release_amounts(balances: Iterable[float], release_percent) -> list[float]:
	"""Retention to release from each entry: the same share of every balance."""
	share = max(min(float(release_percent or 0), 100), 0) / 100
	return [money(max(float(b or 0), 0) * share) for b in balances]


# ---------------------------------------------------------------- cost build-up and earned value
def resource_line(qty_per_unit, rate, wastage_percent, item_qty) -> dict:
	factor = 1 + float(wastage_percent or 0) / 100
	per_unit = float(qty_per_unit or 0) * float(rate or 0) * factor
	return {
		"amount_per_unit": money(per_unit),
		"total_qty": round(float(qty_per_unit or 0) * float(item_qty or 0) * factor, 3),
		"total_amount": money(per_unit * float(item_qty or 0)),
	}


def cost_build_up(resources: Iterable[dict], item_qty) -> dict:
	"""Budget rate, budget and budget by cost type for a BOQ item.

	Each resource: {resource_type, qty_per_unit, rate, wastage_percent}.
	"""
	by_type = dict.fromkeys(COST_TYPES, 0.0)
	rate = 0.0
	for r in resources:
		line = resource_line(r.get("qty_per_unit"), r.get("rate"), r.get("wastage_percent"), item_qty)
		kind = r.get("resource_type") if r.get("resource_type") in by_type else "Other"
		by_type[kind] += line["total_amount"]
		rate += (
			float(r.get("qty_per_unit") or 0)
			* float(r.get("rate") or 0)
			* (1 + float(r.get("wastage_percent") or 0) / 100)
		)
	return {
		"budget_rate": money(rate),
		"budget_amount": money(sum(by_type.values())),
		"by_type": {k: money(v) for k, v in by_type.items()},
	}


def progress_fraction(executed_qty, qty) -> float:
	qty, executed = float(qty or 0), float(executed_qty or 0)
	if qty <= 0:
		return 1.0 if executed > 0 else 0.0
	return min(max(executed / qty, 0), 1)


def evm(bac, ev, ac, pv=None) -> dict:
	"""Earned value figures. CPI/SPI are None when undefined (nothing spent / nothing planned yet)."""
	bac, ev, ac = float(bac or 0), float(ev or 0), float(ac or 0)
	cpi = ev / ac if ac > 0 else None
	spi = ev / float(pv) if pv else None
	remaining = max(bac - ev, 0)
	if cpi and cpi > 0:
		eac = ac + remaining / cpi
	else:
		eac = ac + remaining
	return {
		"cost_variance": money(ev - ac),
		"schedule_variance": money(ev - float(pv)) if pv is not None else None,
		"cpi": round(cpi, 3) if cpi is not None else None,
		"spi": round(spi, 3) if spi is not None else None,
		"eac": money(eac),
		"vac": money(bac - eac),
	}


def labour_line(headcount, hours, overtime_hours, hourly_rate, overtime_multiplier=1.5) -> dict:
	headcount = int(headcount or 0)
	hours, overtime = float(hours or 0), float(overtime_hours or 0)
	return {
		"man_hours": round(headcount * (hours + overtime), 2),
		"labour_cost": money(
			headcount * float(hourly_rate or 0) * (hours + overtime * float(overtime_multiplier or 1))
		),
	}


# ---------------------------------------------------------------- planned progress and S-curve
def planned_value_at(items: Iterable[tuple], as_of: date) -> float:
	"""Value planned to be done by `as_of`. Each item is (amount, start, end), spread evenly per day."""
	total = 0.0
	for amount, start, end in items:
		if not (start and end) or as_of < start:
			continue
		if as_of >= end:
			total += float(amount or 0)
			continue
		total += float(amount or 0) * days_between(start, as_of) / days_between(start, end)
	return total


def period_buckets(start: date, end: date, periodicity: str = "Monthly") -> list[tuple[date, date]]:
	"""Consecutive periods covering start..end: calendar months or Monday-based weeks."""
	if not (start and end) or end < start:
		return []
	periods = []
	if periodicity == "Weekly":
		cursor = start - timedelta(days=start.weekday())
		while cursor <= end:
			periods.append((cursor, cursor + timedelta(days=6)))
			cursor += timedelta(days=7)
	else:
		cursor = date(start.year, start.month, 1)
		while cursor <= end:
			last = date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1])
			periods.append((cursor, last))
			cursor = last + timedelta(days=1)
	return periods


def _running(events: Iterable[tuple], period_ends: list[date], cumulative_values=False) -> list[float]:
	"""Value reached at each period end, from dated increments (or dated cumulative values)."""
	events = sorted((d, float(v or 0)) for d, v in events if d)
	out, i, running = [], 0, 0.0
	for end in period_ends:
		while i < len(events) and events[i][0] <= end:
			running = events[i][1] if cumulative_values else running + events[i][1]
			i += 1
		out.append(running)
	return out


def s_curve(
	periods: list[tuple[date, date]],
	planned_items: list[tuple],
	earned_events: list[tuple],
	certified_points: list[tuple],
	cost_events: list[tuple],
	total_value: float,
	total_budget: float,
	as_of: date | None = None,
) -> list[dict]:
	"""Cumulative planned / earned / certified (% of contract value) and cost (% of budget) per period.

	Actual curves stop at `as_of` (normally today) so the chart does not draw a flat future.
	"""
	ends = [p[1] for p in periods]
	earned = _running(earned_events, ends)
	certified = _running(certified_points, ends, cumulative_values=True)
	cost = _running(cost_events, ends)
	rows = []
	for idx, (start, end) in enumerate(periods):
		future = as_of is not None and start > as_of
		rows.append(
			{
				"period_start": start,
				"period_end": end,
				"planned": round(pct(planned_value_at(planned_items, end), total_value), 2),
				"earned": None if future else round(pct(earned[idx], total_value), 2),
				"certified": None if future else round(pct(certified[idx], total_value), 2),
				"cost": None if future else round(pct(cost[idx], total_budget), 2),
				"planned_value": money(planned_value_at(planned_items, end)),
				"earned_value": None if future else money(earned[idx]),
				"certified_value": None if future else money(certified[idx]),
				"actual_cost": None if future else money(cost[idx]),
			}
		)
	return rows


# ---------------------------------------------------------------- equipment hire
def months_fraction(start: date, end: date) -> float:
	"""Calendar months covered by start..end, pro rata by the length of each month."""
	total = 0.0
	for p_start, p_end in period_buckets(start, end, "Monthly"):
		span = overlap(p_start, p_end, start, end)
		if span:
			total += days_between(*span) / calendar.monthrange(p_start.year, p_start.month)[1]
	return total


def hire_units(
	rate_basis: str, start: date, end: date, daily_logs: Iterable[tuple], min_hours_per_day=0
) -> float:
	"""Billable units for a hire period.

	daily_logs: (hours_worked, idle_hours, breakdown_hours) per day logged in site reports.
	* Per Hour: worked + standby hours, at least `min_hours_per_day` on every day the machine was
	  used or on standby. Breakdown hours are never billed.
	* Per Day / Week / Month: calendar time on hire, less days lost entirely to breakdowns.
	"""
	logs = list(daily_logs)
	if rate_basis == "Per Hour":
		minimum = float(min_hours_per_day or 0)
		return round(
			sum(
				max(float(w or 0) + float(i or 0), minimum)
				for w, i, _b in logs
				if float(w or 0) + float(i or 0) > 0
			),
			3,
		)
	days = days_between(start, end)
	if not days:
		return 0.0
	breakdown_days = sum(1 for w, i, b in logs if float(b or 0) > 0 and float(w or 0) + float(i or 0) <= 0)
	billable_days = max(days - breakdown_days, 0)
	if rate_basis == "Per Day":
		return float(billable_days)
	if rate_basis == "Per Week":
		return round(billable_days / 7, 3)
	return round(months_fraction(start, end) * billable_days / days, 3)


def utilisation(hours_worked, days_on_site, standard_hours=8) -> float:
	available = float(days_on_site or 0) * float(standard_hours or 8)
	return round(pct(hours_worked, available, cap=100), 2) if available else 0.0
