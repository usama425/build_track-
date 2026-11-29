"""ERPNext accounting for BuildTrack.

* Interim Payment Certificates → Sales Invoice for the gross value certified this period.
* Subcontract Payment Certificates and equipment hire → Purchase Invoices tagged to the project and BOQ items.
* Advance recovery: the certificate's recovery is allocated against the party's unallocated advance payments
  on the invoice itself (ERPNext's own "Advances" table), project-tagged advances first.
* Retention: when the invoice is submitted, a Journal Entry moves the retention out of the invoice's
  receivable/payable into a Retention Receivable/Payable account (party-wise, project-tagged). A Retention
  Release later moves it back, settling the original retention entries.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from build_track.utils.settings import get_settings, require_setting, settings_link

CERTIFICATES = ("Interim Payment Certificate", "Subcontract Payment Certificate")
# our documents that link to invoices / journal entries (must not block their cancellation)
LINKED_DOCTYPES = (*CERTIFICATES, "Equipment Hire", "Retention Release")


# ---------------------------------------------------------------- invoices
def tax_rows(template: str | None, doctype: str) -> list[dict]:
	"""Rows of a Sales/Purchase Taxes and Charges Template, ready to append to an invoice."""
	if not template:
		return []
	child = "Sales Taxes and Charges" if doctype == "Sales Invoice" else "Purchase Taxes and Charges"
	rows = frappe.get_all(
		child, filters={"parent": template, "parenttype": child + " Template"}, fields=["*"], order_by="idx"
	)
	skip = {
		"name",
		"parent",
		"parentfield",
		"parenttype",
		"idx",
		"owner",
		"creation",
		"modified",
		"modified_by",
		"docstatus",
	}
	return [{k: v for k, v in row.items() if k not in skip} for row in rows]


def company_currency(company: str) -> str:
	return frappe.get_cached_value("Company", company, "default_currency")


def project_cost_center(construction_project: str | None, company: str) -> str | None:
	cost_center = (
		frappe.db.get_value("Construction Project", construction_project, "cost_center")
		if construction_project
		else None
	)
	return cost_center or frappe.get_cached_value("Company", company, "cost_center")


def make_invoice(
	doctype: str,
	party: str,
	company: str,
	items: list[dict],
	*,
	posting_date=None,
	due_days=0,
	project=None,
	cost_center=None,
	links=None,
	remarks=None,
	advance_to_recover=0.0,
):
	"""Draft Sales / Purchase Invoice. Returns (invoice, advance allocated). The caller submits it."""
	settings = get_settings()
	inv = frappe.new_doc(doctype)
	inv.flags.ignore_permissions = True  # must be set before set_missing_values (party details)
	if doctype == "Sales Invoice":
		inv.customer = party
		template = settings.sales_taxes_template
	else:
		inv.supplier = party
		template = settings.purchase_taxes_template
	inv.company = company
	inv.set_posting_time = 1
	inv.posting_date = getdate(posting_date or nowdate())
	inv.allocate_advances_automatically = 0
	if project:
		inv.project = project
	if cost_center:
		inv.cost_center = cost_center
	if remarks:
		inv.remarks = remarks
	for field, value in (links or {}).items():
		inv.set(field, value)
	for item in items:
		row = {
			"item_code": item["item_code"],
			"qty": flt(item.get("qty") or 1),
			"rate": flt(item["rate"]),
			"price_list_rate": flt(item["rate"]),
			"description": item.get("description"),
			"project": project,
			"cost_center": cost_center,
		}
		if item.get("boq_item"):
			row.update({"bt_boq_item": item["boq_item"], "bt_cost_type": item.get("cost_type")})
		inv.append("items", row)
	if (
		template
		and frappe.db.get_value(
			"Sales Taxes and Charges Template"
			if doctype == "Sales Invoice"
			else "Purchase Taxes and Charges Template",
			template,
			"company",
		)
		== company
	):
		inv.taxes_and_charges = template
		inv.set("taxes", tax_rows(template, doctype))
	inv.set_missing_values()
	# a payment terms template on the party decides the due date; otherwise use the contract's payment days
	if cint(due_days) > 0 and not inv.get("payment_terms_template"):
		inv.due_date = add_days(inv.posting_date, cint(due_days))
	if not inv.get("due_date") or getdate(inv.due_date) < inv.posting_date:
		inv.due_date = inv.posting_date
	inv.calculate_taxes_and_totals()
	allocated = allocate_advance(inv, advance_to_recover, project) if flt(advance_to_recover) > 0 else 0.0
	inv.insert()
	return inv, allocated


def allocate_advance(inv, amount, project=None) -> float:
	"""Allocate up to `amount` of the party's unallocated advances on a draft invoice (project advances first)."""
	if inv.get("currency") != company_currency(inv.company):
		return 0.0
	try:
		entries = inv.get_advance_entries(include_unallocated=True)
	except Exception:
		frappe.log_error(title="BuildTrack: could not read advances")
		return 0.0

	def entry_project(d):
		if d.reference_type == "Payment Entry":
			return frappe.db.get_value("Payment Entry", d.reference_name, "project")
		if d.reference_type == "Journal Entry" and d.get("reference_row"):
			return frappe.db.get_value("Journal Entry Account", d.reference_row, "project")
		return None

	tagged = [d for d in entries if project and entry_project(d) == project]
	untagged = [d for d in entries if not entry_project(d)]
	limit = min(flt(amount), flt(inv.get("base_rounded_total") or inv.base_grand_total))
	remaining = limit
	inv.set("advances", [])
	for d in tagged + untagged:
		if remaining <= 0.005:
			break
		allocated = min(remaining, flt(d.amount))
		if allocated <= 0:
			continue
		row = {
			"doctype": inv.doctype + " Advance",
			"reference_type": d.reference_type,
			"reference_name": d.reference_name,
			"reference_row": d.reference_row,
			"remarks": d.remarks,
			"advance_amount": flt(d.amount),
			"allocated_amount": allocated,
			"ref_exchange_rate": flt(d.exchange_rate),
			"difference_posting_date": inv.posting_date,
		}
		if d.get("paid_from"):
			row["account"] = d.paid_from
		if d.get("paid_to"):
			row["account"] = d.paid_to
		inv.append("advances", row)
		remaining -= allocated
	if inv.get("advances"):
		inv.calculate_taxes_and_totals()
	return flt(limit - remaining, 2)


def submit_if_configured(inv):
	if cint(get_settings().auto_submit_invoices):
		inv.flags.ignore_permissions = True
		inv.submit()


def _existing_invoice(doctype: str, name: str | None) -> bool:
	return bool(name) and frappe.db.get_value(doctype, name, "docstatus") in (0, 1)


def create_ipc_invoice(ipc) -> str | None:
	"""Sales Invoice for the gross value certified this period, one line per BOQ bill."""
	if _existing_invoice("Sales Invoice", ipc.sales_invoice):
		frappe.throw(_("Sales Invoice {0} already exists for {1}.").format(ipc.sales_invoice, ipc.name))
	if flt(ipc.gross_this_period) <= 0:
		frappe.msgprint(_("Nothing to invoice: no new work was certified on {0}.").format(ipc.name))
		return None
	works_item = require_setting("works_item", "Works Billing Item")
	period = "{0} – {1}".format(frappe.format(ipc.period_from, "Date"), frappe.format(ipc.period_to, "Date"))
	by_bill = {}
	for row in ipc.items:
		by_bill[row.bill_no or ""] = by_bill.get(row.bill_no or "", 0) + flt(row.this_period_amount)
	boq = _boq(ipc.construction_project)
	bill_titles = (
		dict(
			frappe.get_all(
				"BOQ Bill",
				filters={"parent": boq, "parenttype": "BOQ"},
				fields=["bill_no", "title"],
				as_list=True,
			)
		)
		if boq
		else {}
	)
	lines = [
		{
			"item_code": works_item,
			"rate": amount,
			"description": _("IPC {0}, Bill {1} {2}: work certified {3}").format(
				ipc.ipc_no, bill, bill_titles.get(bill, ""), period
			),
		}
		for bill, amount in by_bill.items()
		if flt(amount, 2) != 0
	]
	materials = flt(ipc.gross_this_period) - sum(flt(v) for v in by_bill.values())
	if flt(materials, 2) != 0:
		lines.append(
			{
				"item_code": works_item,
				"rate": materials,
				"description": _("IPC {0}: materials on site (change)").format(ipc.ipc_no),
			}
		)
	if any(flt(line["rate"]) < 0 for line in lines):
		lines = [
			{
				"item_code": works_item,
				"rate": flt(ipc.gross_this_period),
				"description": _("Interim Payment Certificate {0}: work certified {1}").format(
					ipc.ipc_no, period
				),
			}
		]
	terms_days = frappe.db.get_value("Construction Project", ipc.construction_project, "payment_terms_days")
	inv, allocated = make_invoice(
		"Sales Invoice",
		ipc.customer,
		ipc.company,
		lines,
		posting_date=ipc.posting_date,
		due_days=terms_days,
		project=ipc.project,
		cost_center=project_cost_center(ipc.construction_project, ipc.company),
		links={"bt_interim_payment_certificate": ipc.name},
		remarks=_("Interim Payment Certificate No. {0} ({1}) for {2}").format(
			ipc.ipc_no, ipc.name, ipc.project_title
		),
		advance_to_recover=ipc.advance_recovery_this_period,
	)
	ipc.db_set({"sales_invoice": inv.name, "advance_allocated": allocated})
	_warn_unallocated(ipc.advance_recovery_this_period, allocated, inv)
	submit_if_configured(inv)
	refresh_certificate_status("Interim Payment Certificate", ipc.name)
	return inv.name


def create_spc_invoice(spc) -> str | None:
	"""Purchase Invoice for the subcontract work certified this period, one line per BOQ item."""
	if _existing_invoice("Purchase Invoice", spc.purchase_invoice):
		frappe.throw(_("Purchase Invoice {0} already exists for {1}.").format(spc.purchase_invoice, spc.name))
	if flt(spc.gross_this_period) <= 0:
		frappe.msgprint(_("Nothing to invoice: no new work was certified on {0}.").format(spc.name))
		return None
	item_code = require_setting("subcontract_item", "Subcontract Works Item")
	lines = [
		{
			"item_code": item_code,
			"qty": 1,
			"rate": row.this_period_amount,
			"description": _("{0} {1}: {2} {3} certified (certificate {4})").format(
				row.item_no,
				(row.description or "")[:120],
				frappe.format(row.this_period_qty, "Float"),
				row.uom or "",
				spc.certificate_no,
			),
			"boq_item": row.boq_item,
			"cost_type": "Subcontract",
		}
		for row in spc.items
		if flt(row.this_period_amount, 2) > 0
	]
	terms_days = frappe.db.get_value("Subcontract", spc.subcontract, "payment_terms_days")
	inv, allocated = make_invoice(
		"Purchase Invoice",
		spc.supplier,
		spc.company,
		lines,
		posting_date=spc.posting_date,
		due_days=terms_days,
		project=spc.project,
		cost_center=project_cost_center(spc.construction_project, spc.company),
		links={"bt_subcontract_payment_certificate": spc.name},
		remarks=_("Subcontract payment certificate No. {0} ({1}) on {2}").format(
			spc.certificate_no, spc.name, spc.subcontract
		),
		advance_to_recover=spc.advance_recovery_this_period,
	)
	spc.db_set({"purchase_invoice": inv.name, "advance_allocated": allocated})
	_warn_unallocated(spc.advance_recovery_this_period, allocated, inv)
	submit_if_configured(inv)
	refresh_certificate_status("Subcontract Payment Certificate", spc.name)
	return inv.name


def _boq(construction_project):
	return frappe.db.get_value("BOQ", {"construction_project": construction_project}, "name")


def _warn_unallocated(recovery, allocated, inv):
	if flt(recovery) - flt(allocated) > 0.01:
		frappe.msgprint(
			_(
				"Advance recovery of {0} was certified, but only {1} of unallocated advance payments was found to set off on {2}. "
				"Record the advance as a Payment Entry (tagged with the project) and use <i>Get Advances</i> on the invoice."
			).format(frappe.format(recovery, "Currency"), frappe.format(allocated, "Currency"), inv.name),
			indicator="orange",
			title=_("Advance Recovery"),
		)


# ---------------------------------------------------------------- retention journals
def _retention_account(is_sales: bool) -> str | None:
	settings = get_settings()
	return settings.retention_receivable_account if is_sales else settings.retention_payable_account


def book_retention(inv, amount, source_doctype: str, source_name: str) -> str | None:
	"""Move retention out of a submitted invoice's outstanding into the retention account."""
	amount = flt(amount, 2)
	if amount <= 0:
		return None
	is_sales = inv.doctype == "Sales Invoice"
	account = _retention_account(is_sales)
	reason = None
	if not account:
		reason = _("no retention account is set in {0}").format(settings_link())
	elif frappe.db.get_value("Account", account, "company") != inv.company:
		reason = _("the retention account {0} belongs to another company").format(account)
	elif inv.get("currency") != company_currency(inv.company) or inv.get("party_account_currency") not in (
		None,
		"",
		company_currency(inv.company),
	):
		reason = _("the invoice is in a foreign currency")
	if reason:
		frappe.msgprint(
			_("Retention of {0} on {1} was left in the invoice's outstanding amount because {2}.").format(
				frappe.format(amount, "Currency"), inv.name, reason
			),
			indicator="orange",
			title=_("Retention"),
		)
		return None
	party_type, party = ("Customer", inv.customer) if is_sales else ("Supplier", inv.supplier)
	party_account = inv.debit_to if is_sales else inv.credit_to
	cost_center = inv.get("cost_center") or frappe.get_cached_value("Company", inv.company, "cost_center")
	common = {
		"party_type": party_type,
		"party": party,
		"project": inv.get("project"),
		"cost_center": cost_center,
	}
	invoice_row = {
		**common,
		"account": party_account,
		"reference_type": inv.doctype,
		"reference_name": inv.name,
		("credit_in_account_currency" if is_sales else "debit_in_account_currency"): amount,
	}
	retention_row = {
		**common,
		"account": account,
		("debit_in_account_currency" if is_sales else "credit_in_account_currency"): amount,
	}
	je = frappe.new_doc("Journal Entry")
	je.voucher_type = "Journal Entry"
	je.company = inv.company
	je.posting_date = inv.posting_date
	je.user_remark = _("Retention held on {0} ({1})").format(source_name, inv.name)
	je.bt_reference_doctype = source_doctype
	je.bt_reference_name = source_name
	je.append("accounts", invoice_row)
	je.append("accounts", retention_row)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	return je.name


def retention_entries(
	release_for: str, construction_project: str, subcontract: str | None = None
) -> list[dict]:
	"""Submitted retention journals that still have a balance to release."""
	if release_for == "Client":
		certificates = frappe.get_all(
			"Interim Payment Certificate",
			filters={
				"construction_project": construction_project,
				"docstatus": 1,
				"retention_journal_entry": ("is", "set"),
			},
			fields=["name", "retention_journal_entry"],
			order_by="ipc_no asc",
		)
		doctype = "Interim Payment Certificate"
	else:
		certificates = frappe.get_all(
			"Subcontract Payment Certificate",
			filters={"subcontract": subcontract, "docstatus": 1, "retention_journal_entry": ("is", "set")},
			fields=["name", "retention_journal_entry"],
			order_by="certificate_no asc",
		)
		doctype = "Subcontract Payment Certificate"
	rows = []
	for c in certificates:
		if frappe.db.get_value("Journal Entry", c.retention_journal_entry, "docstatus") != 1:
			continue
		held = retention_row(c.retention_journal_entry)[1]
		released = released_from(c.retention_journal_entry)
		if held - released > 0.005:
			rows.append(
				{
					"reference_doctype": doctype,
					"reference_name": c.name,
					"retention_journal_entry": c.retention_journal_entry,
					"retention_amount": held,
					"released_before": released,
					"balance": flt(held - released, 2),
				}
			)
	return rows


def retention_row(retention_journal_entry: str) -> tuple[str | None, float]:
	"""(account, amount) of the retention line of a retention journal: the line not settling an invoice.

	Read from the journal itself, so changing the account in the settings later never loses old retention."""
	row = frappe.db.sql(
		"""select account, debit_in_account_currency + credit_in_account_currency
		from `tabJournal Entry Account`
		where parent = %s and (reference_type is null or reference_type = '')
		order by idx limit 1""",
		retention_journal_entry,
	)
	return (row[0][0], flt(row[0][1])) if row else (None, 0.0)


def released_from(retention_journal_entry: str, exclude: str | None = None) -> float:
	return flt(
		frappe.db.sql(
			"""select sum(i.release_amount) from `tabRetention Release Item` i
			join `tabRetention Release` r on r.name = i.parent
			where r.docstatus = 1 and i.retention_journal_entry = %s and r.name != %s""",
			(retention_journal_entry, exclude or ""),
		)[0][0]
	)


def make_release_entry(release) -> str:
	"""Journal Entry releasing retention: settles the retention entries and makes the amount due/payable."""
	from erpnext.accounts.party import get_party_account

	is_client = release.release_for == "Client"
	party_type, party = ("Customer", release.customer) if is_client else ("Supplier", release.supplier)
	party_account = get_party_account(party_type, party, release.company)
	erp_project = frappe.db.get_value("Construction Project", release.construction_project, "project")
	cost_center = project_cost_center(release.construction_project, release.company)
	common = {"party_type": party_type, "party": party, "project": erp_project, "cost_center": cost_center}
	je = frappe.new_doc("Journal Entry")
	je.voucher_type = "Journal Entry"
	je.company = release.company
	je.posting_date = release.posting_date
	je.user_remark = _("Retention released ({0}) on {1}").format(_(release.release_stage), release.name)
	je.bt_reference_doctype = "Retention Release"
	je.bt_reference_name = release.name
	for row in release.items:
		if flt(row.release_amount) <= 0:
			continue
		je.append(
			"accounts",
			{
				**common,
				"account": retention_row(row.retention_journal_entry)[0],
				"reference_type": "Journal Entry",
				"reference_name": row.retention_journal_entry,
				("credit_in_account_currency" if is_client else "debit_in_account_currency"): flt(
					row.release_amount
				),
			},
		)
	je.append(
		"accounts",
		{
			**common,
			"account": party_account,
			("debit_in_account_currency" if is_client else "credit_in_account_currency"): flt(
				release.release_amount
			),
		},
	)
	je.flags.ignore_permissions = True
	je.flags.from_retention_release = True
	je.insert()
	je.submit()
	return je.name


def cancel_journal_entry(name: str | None):
	if name and frappe.db.get_value("Journal Entry", name, "docstatus") == 1:
		je = frappe.get_doc("Journal Entry", name)
		je.flags.ignore_permissions = True
		je.flags.from_buildtrack = True
		je.cancel()


# ---------------------------------------------------------------- certificate status
def refresh_certificate_status(doctype: str, name: str):
	"""Draft / Certified / Invoiced / Paid / Cancelled from the certificate and its invoice."""
	invoice_field = "sales_invoice" if doctype == "Interim Payment Certificate" else "purchase_invoice"
	invoice_doctype = "Sales Invoice" if invoice_field == "sales_invoice" else "Purchase Invoice"
	cert = frappe.db.get_value(doctype, name, ["docstatus", invoice_field], as_dict=True)
	if not cert:
		return
	outstanding = 0.0
	if cert.docstatus == 0:
		status = "Draft"
	elif cert.docstatus == 2:
		status = "Cancelled"
	else:
		status = "Certified"
		invoice = (
			frappe.db.get_value(
				invoice_doctype, cert.get(invoice_field), ["docstatus", "outstanding_amount"], as_dict=True
			)
			if cert.get(invoice_field)
			else None
		)
		if invoice and invoice.docstatus == 1:
			outstanding = flt(invoice.outstanding_amount)
			status = "Paid" if outstanding <= 0.005 else "Invoiced"
	frappe.db.set_value(
		doctype, name, {"status": status, "invoice_outstanding": outstanding}, update_modified=False
	)


def _certificate_of(inv) -> tuple[str, str] | tuple[None, None]:
	if inv.doctype == "Sales Invoice" and inv.get("bt_interim_payment_certificate"):
		return "Interim Payment Certificate", inv.bt_interim_payment_certificate
	if inv.doctype == "Purchase Invoice" and inv.get("bt_subcontract_payment_certificate"):
		return "Subcontract Payment Certificate", inv.bt_subcontract_payment_certificate
	return None, None


def _after_certificate_change(doctype, name):
	refresh_certificate_status(doctype, name)
	project = frappe.db.get_value(doctype, name, "construction_project")
	if doctype == "Subcontract Payment Certificate":
		from build_track.contract_billing.doctype.subcontract.subcontract import refresh_subcontract

		refresh_subcontract(frappe.db.get_value(doctype, name, "subcontract"))
	if project:
		from build_track.utils.progress import update_project_rollup

		update_project_rollup(project)


# ---------------------------------------------------------------- invoice hooks
def on_invoice_submit(doc, method=None):
	doctype, name = _certificate_of(doc)
	if not name or not frappe.db.exists(doctype, name):
		return
	cert = frappe.get_doc(doctype, name)
	if cert.docstatus != 1:
		frappe.throw(_("{0} {1} is not submitted.").format(_(doctype), name))
	if (
		not cert.get("retention_journal_entry")
		or frappe.db.get_value("Journal Entry", cert.retention_journal_entry, "docstatus") != 1
	):
		je = book_retention(doc, cert.retention_this_period, doctype, name)
		cert.db_set("retention_journal_entry", je)
	invoice_field = "sales_invoice" if doctype == "Interim Payment Certificate" else "purchase_invoice"
	if cert.get(invoice_field) != doc.name:
		cert.db_set(invoice_field, doc.name)
	_after_certificate_change(doctype, name)


def before_invoice_cancel(doc, method=None):
	doctype, name = _certificate_of(doc)
	if not name:
		return
	je = frappe.db.get_value(doctype, name, "retention_journal_entry")
	release = je and frappe.db.sql(
		"""select r.name from `tabRetention Release Item` i join `tabRetention Release` r on r.name = i.parent
		where r.docstatus = 1 and i.retention_journal_entry = %s limit 1""",
		je,
	)
	if release:
		frappe.throw(
			_("Retention booked on this invoice has been released by {0}. Cancel that release first.").format(
				frappe.bold(release[0][0])
			)
		)


def on_invoice_cancel(doc, method=None):
	# ERPNext resets ignore_linked_doctypes in its own on_cancel; extend it so the submitted certificate /
	# equipment hire pointing at this invoice does not block the cancellation. Links are cleared below.
	doc.ignore_linked_doctypes = (*tuple(doc.get("ignore_linked_doctypes") or ()), *LINKED_DOCTYPES)
	doctype, name = _certificate_of(doc)
	if name:
		cancel_journal_entry(frappe.db.get_value(doctype, name, "retention_journal_entry"))
	_unlink_invoice(doc)


def on_invoice_trash(doc, method=None):
	_unlink_invoice(doc)


def _unlink_invoice(doc):
	doctype, name = _certificate_of(doc)
	if name and frappe.db.exists(doctype, name):
		field = "sales_invoice" if doctype == "Interim Payment Certificate" else "purchase_invoice"
		if frappe.db.get_value(doctype, name, field) == doc.name:
			frappe.db.set_value(
				doctype,
				name,
				{field: None, "retention_journal_entry": None, "advance_allocated": 0},
				update_modified=False,
			)
		_after_certificate_change(doctype, name)
	if doc.doctype == "Purchase Invoice" and doc.get("bt_equipment_hire"):
		from build_track.site_operations.doctype.equipment_hire.equipment_hire import remove_billing

		remove_billing(doc.bt_equipment_hire, doc.name)


# ---------------------------------------------------------------- journal entry hooks
def before_journal_entry_cancel(doc, method=None):
	if doc.flags.get("from_buildtrack") or doc.flags.get("from_retention_release"):
		return
	if (
		doc.get("bt_reference_doctype") == "Retention Release"
		and frappe.db.get_value("Retention Release", doc.bt_reference_name, "docstatus") == 1
	):
		frappe.throw(
			_("This entry belongs to {0}. Cancel the Retention Release instead.").format(
				frappe.bold(doc.bt_reference_name)
			)
		)
	release = frappe.db.sql(
		"""select r.name from `tabRetention Release Item` i join `tabRetention Release` r on r.name = i.parent
		where r.docstatus = 1 and i.retention_journal_entry = %s limit 1""",
		doc.name,
	)
	if release:
		frappe.throw(
			_("Retention from this entry has been released by {0}. Cancel that release first.").format(
				frappe.bold(release[0][0])
			)
		)


def on_journal_entry_cancel(doc, method=None):
	doc.ignore_linked_doctypes = (*tuple(doc.get("ignore_linked_doctypes") or ()), *LINKED_DOCTYPES)
	for doctype in CERTIFICATES:
		for name in frappe.get_all(doctype, filters={"retention_journal_entry": doc.name}, pluck="name"):
			frappe.db.set_value(doctype, name, "retention_journal_entry", None, update_modified=False)
			if not doc.flags.get("from_buildtrack"):
				_after_certificate_change(doctype, name)


# ---------------------------------------------------------------- payments
def on_payment_entry_change(doc, method=None):
	"""A payment against a certificate's invoice changes the certificate's status (Invoiced → Paid)."""
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice":
			cert = frappe.db.get_value("Sales Invoice", ref.reference_name, "bt_interim_payment_certificate")
			if cert:
				_after_certificate_change("Interim Payment Certificate", cert)
		elif ref.reference_doctype == "Purchase Invoice":
			cert = frappe.db.get_value(
				"Purchase Invoice", ref.reference_name, "bt_subcontract_payment_certificate"
			)
			if cert:
				refresh_certificate_status("Subcontract Payment Certificate", cert)
	if doc.get("project"):
		project = frappe.db.get_value("Construction Project", {"project": doc.project}, "name")
		if project:
			from build_track.utils.progress import update_project_rollup

			update_project_rollup(project)


# ---------------------------------------------------------------- setup
DEFAULT_ACCOUNTS = {
	# settings field: (account name, account type, company field of the sibling account)
	"retention_receivable_account": ("Retention Receivable", "Receivable", "default_receivable_account"),
	"retention_payable_account": ("Retention Payable", "Payable", "default_payable_account"),
}


def create_default_accounts(settings, company: str) -> list[str]:
	"""Retention Receivable / Payable ledgers next to the company's debtors / creditors accounts."""
	created = []
	for field, (account_name, account_type, sibling_field) in DEFAULT_ACCOUNTS.items():
		if settings.get(field) and frappe.db.get_value("Account", settings.get(field), "company") == company:
			continue
		account = frappe.db.get_value(
			"Account", {"company": company, "account_name": account_name, "is_group": 0}, "name"
		)
		if not account:
			sibling = frappe.get_cached_value("Company", company, sibling_field)
			parent = frappe.db.get_value("Account", sibling, "parent_account") if sibling else None
			if not parent:
				continue
			account = (
				frappe.get_doc(
					{
						"doctype": "Account",
						"account_name": account_name,
						"parent_account": parent,
						"company": company,
						"account_type": account_type,
						"is_group": 0,
						"account_currency": company_currency(company),
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
			created.append(_("Account {0}").format(account))
		settings.set(field, account)
	return created
