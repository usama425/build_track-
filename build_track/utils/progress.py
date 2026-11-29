"""Project roll-up (contract value, progress, billing, cost, earned value) and S-curve data."""

import frappe
from frappe.utils import flt, formatdate, getdate, now_datetime, nowdate

from build_track.utils import calculations as calc
from build_track.utils.costing import ledger_cost_events, project_ledger_cost, refresh_item_costs
from build_track.utils.settings import get_settings

ACTIVE_STATUSES = ("Planning", "In Progress", "On Hold", "Practical Completion")
ERP_STATUS = {"Closed": "Completed", "Cancelled": "Cancelled"}
MAX_PERIODS = 104


def project_window(cp) -> tuple:
	start = getdate(cp.start_date)
	end = getdate(cp.revised_end_date or cp.planned_end_date or cp.start_date)
	return start, max(end, start)


def spread_items(construction_project: str, field: str, start, end) -> list[tuple]:
	"""(amount, start, end) per BOQ item; items without dates are spread over the whole project."""
	out = []
	for r in frappe.get_all(
		"BOQ Item",
		filters={"construction_project": construction_project},
		fields=[field, "planned_start", "planned_end"],
	):
		s = getdate(r.planned_start) if r.planned_start else start
		e = getdate(r.planned_end) if r.planned_end else end
		out.append((flt(r.get(field)), s, max(e, s)))
	return out


def retention_balance(cp, release_for: str = "Client") -> float:
	"""Retention still held: from the ledger when the retention account is set, else from the certificates."""
	settings = get_settings()
	if release_for == "Client":
		account, party_type, sign = settings.retention_receivable_account, "Customer", "debit - credit"
	else:
		account, party_type, sign = settings.retention_payable_account, "Supplier", "credit - debit"
	if account and cp.project:
		return flt(
			frappe.db.sql(
				f"""select sum({sign}) from `tabGL Entry`
				where account = %s and party_type = %s and project = %s and is_cancelled = 0""",
				(account, party_type, cp.project),
			)[0][0]
		)
	if release_for != "Client":
		# each subcontract's retention_held is already net of its releases (see refresh_subcontract)
		return flt(
			frappe.db.sql(
				"""select sum(retention_held) from `tabSubcontract`
				where construction_project = %s and docstatus = 1""",
				cp.name,
			)[0][0]
		)
	held = flt(
		frappe.db.get_value(
			"Interim Payment Certificate",
			{"construction_project": cp.name, "docstatus": 1},
			"retention_to_date",
			order_by="ipc_no desc",
		)
	)
	released = flt(
		frappe.db.sql(
			"""select sum(release_amount) from `tabRetention Release`
			where construction_project = %s and release_for = %s and docstatus = 1""",
			(cp.name, release_for),
		)[0][0]
	)
	return max(held - released, 0)


def update_project_rollup(name: str, refresh_costs: bool = False) -> dict:
	"""Recompute every figure shown on the Construction Project. `refresh_costs` also re-reads ERPNext costs."""
	if not name or not frappe.db.exists("Construction Project", name):
		return {}
	cp = frappe.get_doc("Construction Project", name)
	if refresh_costs:
		refresh_item_costs(name)
	agg = frappe.db.sql(
		"""select sum(original_qty * rate) as original, sum(variation_qty * rate) as variations,
			sum(amount) as revised, sum(budget_amount) as budget, sum(earned_value) as earned,
			sum(committed_cost) as committed,
			sum(case when qty > 0 then least(executed_qty / qty, 1) * amount
				when executed_qty > 0 then amount else 0 end) as done
		from `tabBOQ Item` where construction_project = %s""",
		name,
		as_dict=True,
	)[0]
	revised, budget, earned = flt(agg.revised), flt(agg.budget), flt(agg.earned)
	today = getdate(nowdate())
	start, end = project_window(cp)
	planned_budget = calc.planned_value_at(spread_items(name, "budget_amount", start, end), today)
	planned_value = calc.planned_value_at(spread_items(name, "amount", start, end), today)
	actual = project_ledger_cost(cp.project)
	figures = calc.evm(budget, earned, actual, planned_budget)

	latest = (
		frappe.db.get_value(
			"Interim Payment Certificate",
			{"construction_project": name, "docstatus": 1},
			["gross_value_to_date", "advance_recovered_to_date"],
			as_dict=True,
			order_by="ipc_no desc",
		)
		or frappe._dict()
	)
	invoiced = flt(
		frappe.db.sql(
			"""select sum(si.base_net_total) from `tabSales Invoice` si
			join `tabInterim Payment Certificate` c on c.name = si.bt_interim_payment_certificate
			where si.docstatus = 1 and c.construction_project = %s""",
			name,
		)[0][0]
	)
	outstanding = payments = 0.0
	if cp.project:
		outstanding = flt(
			frappe.db.sql(
				"""select sum(outstanding_amount) from `tabSales Invoice`
				where docstatus = 1 and project = %s and customer = %s""",
				(cp.project, cp.customer),
			)[0][0]
		)
		payments = flt(
			frappe.db.sql(
				"""select sum(base_received_amount) from `tabPayment Entry`
				where docstatus = 1 and payment_type = 'Receive' and party_type = 'Customer'
					and party = %s and project = %s""",
				(cp.customer, cp.project),
			)[0][0]
		)
	sub = frappe.db.sql(
		"""select sum(contract_value), sum(certified_to_date) from `tabSubcontract`
		where construction_project = %s and docstatus = 1 and status != 'Cancelled'""",
		name,
	)[0]
	last_report = frappe.db.get_value(
		"Site Daily Report",
		{"construction_project": name, "docstatus": 1},
		"report_date",
		order_by="report_date desc",
	)
	forecast = figures["eac"] if budget or actual else 0
	values = {
		"original_contract_value": calc.money(agg.original),
		"variations_value": calc.money(agg.variations),
		"revised_contract_value": calc.money(revised),
		"budget_cost": calc.money(budget),
		"planned_margin": calc.money(revised - budget),
		"planned_margin_percent": round(calc.pct(revised - budget, revised), 2),
		"physical_progress": round(calc.pct(agg.done, revised, cap=100), 2),
		"planned_progress": round(calc.pct(planned_value, revised, cap=100), 2),
		"earned_value": calc.money(earned),
		"actual_cost": calc.money(actual),
		"committed_cost": calc.money(agg.committed),
		"cpi": figures["cpi"] or 0,
		"spi": figures["spi"] or 0,
		"forecast_cost": calc.money(forecast),
		"forecast_margin": calc.money(revised - forecast),
		"forecast_margin_percent": round(calc.pct(revised - forecast, revised), 2),
		"certified_to_date": flt(latest.gross_value_to_date),
		"advance_recovered": flt(latest.advance_recovered_to_date),
		"invoiced_to_date": calc.money(invoiced),
		"outstanding_receivable": calc.money(outstanding),
		"payments_received": calc.money(payments),
		"retention_held": calc.money(retention_balance(cp, "Client")),
		"subcontract_value": calc.money(sub[0]),
		"subcontract_certified": calc.money(sub[1]),
		"subcontract_retention": calc.money(retention_balance(cp, "Subcontractor")),
		"last_site_report": last_report,
		"last_refreshed": now_datetime(),
	}
	frappe.db.set_value("Construction Project", name, values, update_modified=False)
	cp.update(values)
	sync_erpnext_project(cp)
	return values


def sync_erpnext_project(cp):
	"""Keep the linked ERPNext Project's name, dates, status, % complete and estimate in step."""
	if not cp.project or not frappe.db.exists("Project", cp.project):
		return
	closed = cp.status == "Closed"
	values = {
		"project_name": cp.project_title,
		"customer": cp.customer,
		"expected_start_date": cp.start_date,
		"expected_end_date": cp.revised_end_date or cp.planned_end_date,
		"status": ERP_STATUS.get(cp.status, "Open"),
		"percent_complete_method": "Manual",
		"percent_complete": 100 if closed else flt(cp.physical_progress),
		"estimated_costing": flt(cp.budget_cost),
	}
	if cp.cost_center:
		values["cost_center"] = cp.cost_center
	if cp.practical_completion_date:
		values["actual_end_date"] = cp.practical_completion_date
	frappe.db.set_value("Project", cp.project, values, update_modified=False)


def s_curve_data(name: str, periodicity: str = "Monthly") -> dict:
	"""Cumulative planned / work done / certified (% of contract value) and actual cost (% of budget)."""
	cp = frappe.get_doc("Construction Project", name)
	start, end = project_window(cp)
	today = getdate(nowdate())
	earned_events = frappe.db.sql(
		"""select r.report_date, sum(p.qty_done * b.rate) from `tabSite Daily Progress` p
		join `tabSite Daily Report` r on r.name = p.parent
		join `tabBOQ Item` b on b.name = p.boq_item
		where r.docstatus = 1 and r.construction_project = %s group by r.report_date""",
		name,
	)
	certified_points = frappe.db.sql(
		"""select period_to, gross_value_to_date from `tabInterim Payment Certificate`
		where docstatus = 1 and construction_project = %s""",
		name,
	)
	cost_events = ledger_cost_events(cp.project)
	activity = [getdate(d) for d, _v in (*earned_events, *certified_points, *cost_events) if d]
	horizon = max([end, *[d for d in activity if d <= today]] or [end])
	periodicity = periodicity if periodicity in ("Weekly", "Monthly") else "Monthly"
	periods = calc.period_buckets(start, horizon, periodicity)
	if len(periods) > MAX_PERIODS and periodicity == "Weekly":
		periodicity = "Monthly"
		periods = calc.period_buckets(start, horizon, periodicity)

	revised = flt(cp.revised_contract_value) or sum(
		a for a, _s, _e in spread_items(name, "amount", start, end)
	)
	budget = flt(cp.budget_cost)
	rows = calc.s_curve(
		periods,
		spread_items(name, "amount", start, end),
		earned_events,
		certified_points,
		cost_events,
		revised,
		budget,
		as_of=today,
	)
	label_format = "MMM yy" if periodicity == "Monthly" else "dd MMM"
	labels = [
		formatdate(r["period_end"] if periodicity == "Monthly" else r["period_start"], label_format)
		for r in rows
	]
	current = next((i for i, (s, e) in enumerate(periods) if s <= today <= e), None)
	for r in rows:
		r["period_start"], r["period_end"] = str(r["period_start"]), str(r["period_end"])
	return {
		"periodicity": periodicity,
		"labels": labels,
		"rows": rows,
		"current_index": current,
		"revised_contract_value": revised,
		"budget_cost": budget,
		"physical_progress": flt(cp.physical_progress),
		"planned_progress": flt(cp.planned_progress),
	}


def chart_series(rows: list[dict], key: str) -> list[float]:
	"""Chart values for a curve. Frappe Charts plots missing values as zero, so future periods of the
	actual curves carry the last value forward instead of dropping to the axis."""
	out, last = [], 0.0
	for row in rows:
		value = row.get(key)
		last = last if value is None else value
		out.append(last)
	return out
