<div align="center">

<img src="build_track/public/images/buildtrack-logo.svg" width="72" alt="BuildTrack logo">

# BuildTrack

**Construction project costing and progress billing on ERPNext**

Bills of Quantities with Cost Build-ups · Variation Orders · Site Diaries with Photos · Equipment Hire · Interim Payment Certificates with Retention & Advance Recovery · Subcontractor Certificates · Earned Value & S-Curves · Client Portal

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-v14%20%7C%20v15%20%7C%20v16-2F9E44)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

BuildTrack runs the commercial and site side of a contractor's projects:
- the **Bill of Quantities** the contract is priced on, with a cost build-up behind every rate
- **what happens on site** every day: labour, plant, work done and photos
- **what the client is billed**: monthly interim payment certificates with retention held back and the mobilisation advance recovered
- **what subcontractors are paid**, on the same rules
- and, at any moment, **whether each piece of work is making or losing money**: budget against actual cost, earned value, forecasts and S-curves

It is built on **ERPNext**:
- every construction project gets its own ERPNext **Project** (and cost center), so purchases, stock issues, timesheets and journals land on it
- certificates become real **Sales / Purchase Invoices**, retention moves through **Journal Entries**, and advances are set off with ERPNext's own advance allocation
- actual cost is read from the **General Ledger** and from purchase, stock and journal lines tagged with a BOQ item

## Table of contents

- [Features](#features)
- [How a project flows](#how-a-project-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Payment certificates: the maths](#payment-certificates-the-maths)
- [Accounting entries](#accounting-entries)
- [Cost control and earned value](#cost-control-and-earned-value)
- [Equipment hire billing](#equipment-hire-billing)
- [Roles and permissions](#roles-and-permissions)
- [Client portal](#client-portal)
- [Reports, cockpit and dashboard](#reports-cockpit-and-dashboard)
- [Automation](#automation)
- [ERPNext integration](#erpnext-integration)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)

## Features

### Projects
- Contract details, client, engineer, site, dates, team, milestones and the contract terms (retention, advance, defects liability, payment days).
- Status flow: **Planning → In Progress ⇄ On Hold → Practical Completion → Closed**. Practical completion starts the defects liability period, and its end date is calculated.
- Creating a project also creates its **ERPNext Project**, a **cost center** (optional) and a draft **BOQ**. Name, client, dates, status and % complete stay in step with the ERPNext Project.

### Bill of Quantities
- Bills (trades or stages) and **BOQ items** with item number, description, unit, quantity and contract rate. Items can be imported with Frappe's Data Import.
- A **cost build-up** under every item: material, labour, equipment, subcontract and other resources per unit, with wastage. It gives the budget rate, the budget, the planned margin and the budget by cost type.
- **Approving** the BOQ freezes quantities and rates. From then on they change only through Variation Orders, while the cost build-up and the planned dates stay editable.
- **Material Requests** straight from an item's material resources, for whatever has not been requested yet.

### Variation Orders
- Add new items or change quantities (negative to omit) at contract rates, with a reason, client reference and **time extension**.
- On approval (submit): new BOQ items are created, quantities change, the revised contract value and the revised completion date update. Cancelling reverts everything, and an item is never omitted below what has already been certified.

### Site daily reports
- Weather and its impact, work summary, **labour by trade** (own or subcontractor, with overtime and cost), **equipment hours** (worked / idle / breakdown / fuel), **quantities done against BOQ items**, **photos** with captions, safety (toolbox talk, incidents, near misses) and the site log.
- Submitting updates each BOQ item's executed quantity and % complete. Progress above the BOQ quantity is refused unless allowed in settings. One report per project, date and shift.
- Tools: copy the last report's labour and equipment, and turn attached images into the photo gallery.

### Equipment hire
- Hired or own-fleet plant, rate per hour / day / week / month, minimum billable hours, mobilisation and demobilisation charges.
- Usage and utilisation come from the site reports. Off-hiring is checked against the last day the machine was used.
- **Hire invoices** for any period: a preview first, then an ERPNext Purchase Invoice. Billed periods are tracked so nothing is invoiced twice.

### Interim Payment Certificates (client)
- Pre-filled from site progress and the previous certificate. Quantities are cumulative to date, plus materials on site.
- **Retention** with a cap, and **advance recovery** with a start threshold, a rate and a full-recovery deadline (FIDIC 14.2 style). A three-column statement shows previous, this certificate and to date.
- Numbered in sequence per project and cancelled in reverse order. Lump-sum contracts cannot be measured above the BOQ quantity, but remeasurement contracts can.
- On submit: a **Sales Invoice** for the gross value certified this period (one line per bill), with the advance recovery set off against the client's advance payments. When the invoice is posted, a **Journal Entry** moves the retention to *Retention Receivable*. Status follows the invoice: Certified → Invoiced → **Paid**.

### Subcontracts
- Subcontract BOQ items at subcontract rates (the client rate is shown alongside), with retention and advance terms. Committed cost is tracked per BOQ item.
- **Subcontractor payment certificates** use the same maths. They become **Purchase Invoices** with one line per BOQ item tagged as *Subcontract* cost, with retention moved to *Retention Payable*.

### Retention release
- Lists every retention entry still held, for the client or for a subcontractor. Release a percentage at practical completion or at the end of the defects liability period (amounts can be edited per entry).
- One Journal Entry settles the original retention entries and makes the amount due (client) or payable (subcontractor).

### Cost control
- Actual cost per BOQ item from tagged ERPNext lines; the project's total from the General Ledger; open commitments from purchase orders and subcontracts.
- Earned value per item and per project: **EV, CV, CPI, SPI, EAC, VAC**, a forecast margin, and a **planned vs actual S-curve**.

## How a project flows

1. **Set up the project.** This creates the ERPNext Project, a cost center and a draft BOQ.
2. **Build the BOQ**: bills, then items with cost build-ups. Approve it.
3. **Start Works.** Site engineers file **daily reports** with labour, plant, quantities done and photos.
4. Purchases, stock issues and journals are **tagged with BOQ items**. Plant is hired with **Equipment Hire**, and packages are let as **Subcontracts**.
5. Each month the QS raises an **Interim Payment Certificate**, which produces the Sales Invoice, the retention journal and the advance set-off. Subcontractors get **Subcontract Payment Certificates**.
6. Client changes go through **Variation Orders**: new items, changed quantities and time extensions.
7. The **Construction Cockpit** and the reports show progress against plan, cost against budget and the forecast margin every day.
8. **Practical Completion** starts the defects liability period. **Retention Releases** recover retention from the client and pay it back to subcontractors. Then **Close Project**.

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **Construction Setup** | BuildTrack Settings (single), Labour Trade |
| **Construction Projects** | Construction Project (+ Team, Milestone), BOQ (+ BOQ Bill), BOQ Item (+ BOQ Item Resource), Variation Order (+ Item) |
| **Site Operations** | Site Daily Report (+ Labour, Equipment, Progress, Photo), Equipment Hire (+ Billing) |
| **Contract Billing** | Interim Payment Certificate (+ Item), Subcontract (+ Item), Subcontract Payment Certificate (+ Item), Retention Release (+ Item) |

That is 26 DocTypes: 12 main and 14 child tables. Variation orders, site reports, equipment hire, both kinds of certificate, subcontracts and retention releases are submittable.

## Installation

Use the branch that matches your bench:

| Branch | Frappe and ERPNext | Python |
|---|---|---|
| [`version-16`](https://github.com/usama425/build_track-/tree/version-16) | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/build_track-/tree/version-15) | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/build_track-/tree/version-14) | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-16      # if not installed yet
bench get-app https://github.com/usama425/build_track- --branch version-16

bench --site your-site.local install-app erpnext build_track
bench --site your-site.local migrate
```

Requirements: Frappe and ERPNext, v14, v15 or v16 (the same version for both).

On install, BuildTrack adds:
- **Roles**: Construction Manager, Quantity Surveyor and Site Engineer. Clients use ERPNext's **Customer** role in the portal.
- **Read access** for those roles to the ERPNext masters they pick from (Customer, Supplier, Item, UOM, Project, Company, Cost Center, Account, Warehouse). These are added as Custom DocPerms, and nothing is removed. ERPNext checks Item and Account permissions for the logged-in user even on system-made invoices, so this is what lets a QS submit a certificate.
- **Starter data**: 12 labour trades (Mason, Carpenter, Steel Fixer, Electrician...) and an ERPNext **Project Type** "Construction".
- **Custom fields**:
  - *BOQ Item* + *Cost Type* on Material Request, Purchase Order, Purchase Receipt, Purchase Invoice, Stock Entry and Journal Entry lines. These carry over when ERPNext maps one document to the next.
  - links from Sales/Purchase Invoices and Journal Entries back to their certificate, and from ERPNext's Project to its Construction Project.
- **Settings**: if ERPNext is already set up, the company is filled in and the billing items (`BT-WORKS`, `BT-SUBCONTRACT`, `BT-EQUIPMENT-HIRE`) and the *Retention Receivable / Retention Payable* accounts are created next to the company's debtors and creditors. Before the setup wizard, the install still succeeds. Use **BuildTrack Settings → Create Default Accounts and Items** afterwards.

## Getting started

1. Open **BuildTrack Settings**:
   1. check the company and the default contract terms
   2. click **Create Default Accounts and Items** if anything is missing
   3. optionally pick tax templates and decide whether invoices are submitted automatically (they are drafts by default)
2. Set hourly cost rates on the **Labour Trades** you use.
3. Create a **Construction Project**, open its **BOQ**, add bills and items (or import them) with their cost build-up, then **Approve BOQ**.
4. **Start Works** on the project. Site engineers record **Site Daily Reports**. Add the project team so they only see their own projects.
5. Record the client's advance as a **Payment Entry** tagged with the project (button on the project: *Create → Advance Receipt*).
6. Raise an **Interim Payment Certificate** at the end of each month. Save it to pre-fill, review the quantities, then submit.
7. Watch the **Construction Cockpit** (`/desk/construction-cockpit`) and the **BuildTrack** workspace.

## Payment certificates: the maths

Everything is cumulative. Each certificate values the work **to date**, and the amount due is the difference from the previous certificate, so rounding never drifts and corrections are automatic.

| | Previous | This certificate | To date |
|---|---|---|---|
| Work done (+ materials on site) | G₀ | G − G₀ | **G** |
| Less retention | R₀ | R − R₀ | **R** = min(G × r%, limit% × contract value) |
| Less advance recovered | A₀ | A − A₀ | **A** (see below) |
| **Net** | N₀ | **amount due** = N − N₀ | **N** = G − R − A |

**Advance recovery** (FIDIC 14.2 style):
- nothing until certified work passes the start threshold (e.g. 10% of the contract)
- then the recovery rate (e.g. 25%) of everything certified above the threshold; with no rate, the advance is recovered in proportion to the remaining contract value
- the whole advance by the full-recovery point (e.g. 80% certified)

The recovery on one certificate never exceeds what that certificate leaves after retention, so the amount due is never negative. Any shortfall carries over to the next certificate.

> Contract 1,000,000 · retention 10% capped at 5% · advance 100,000 at 25% from 10% to 80%
> IPC 1 at 300,000: retention 30,000, advance 50,000, **due 220,000**
> IPC 2 at 600,000: retention +20,000 (capped at 50,000), advance +50,000 (now fully recovered), **due 230,000**

These rules live in `utils/calculations.py` as pure functions and are unit tested.

## Accounting entries

| Event | ERPNext document | Effect |
|---|---|---|
| Client advance received | Payment Entry (Receive, tagged with the project) | Unallocated credit for the client |
| IPC submitted | **Sales Invoice** (draft, or submitted per settings) | Revenue for the gross value this period. The advance recovery is allocated against the advance payment in the invoice's *Advances* table |
| Sales Invoice submitted | **Journal Entry** | Dr *Retention Receivable* (client) / Cr Debtors against the invoice. The invoice now shows the net due |
| Subcontractor certificate | **Purchase Invoice** with BOQ-tagged lines, then a **Journal Entry** | Subcontract cost per BOQ item; Dr Creditors / Cr *Retention Payable* |
| Equipment hire invoice | **Purchase Invoice** | Hire cost on the project; the billed period is recorded on the hire |
| Retention release | **Journal Entry** | Settles the original retention entries and makes the amount due again on the client's (or subcontractor's) normal account |

Integrity rules:
- A certificate can't be cancelled while its invoice is submitted. A draft invoice is deleted with its certificate.
- Cancelling an invoice cancels its retention entry and frees the certificate to be invoiced again, unless that retention has already been released.
- Certificates are cancelled in reverse order.

## Cost control and earned value

- **Budget (BAC)** comes from the cost build-ups (quantity × budget rate).
- **Earned value (EV)** = budget × % complete, where % complete is executed quantity ÷ quantity.
- **Actual cost (AC)**:
  - per BOQ item, from tagged ERPNext lines: purchase invoice lines booked to expense accounts, Material Issues (less Material Receipts back), and journal lines on expense accounts
  - for the project, every expense posted to the ERPNext Project in the General Ledger. The difference is shown as *not charged to a BOQ item* (overheads, plant, wages)
- **Committed**: unbilled purchase order lines plus the uncertified balance of active subcontracts.
- **CV = EV − AC**, **CPI = EV ÷ AC**, **SPI = EV ÷ PV**, **EAC = AC + (BAC − EV) ÷ CPI**, **VAC = BAC − EAC**.
- **Planned value (PV)** spreads each item's budget evenly between its planned start and finish (or over the whole project when no dates are set).
- **S-curve**, month by month or week by week, all cumulative:
  - planned % and work done % (from the site reports) of the contract value
  - certified % (from the IPCs)
  - actual cost % of the budget

## Equipment hire billing

| Rate basis | Billable units for a period |
|---|---|
| Per Hour | Worked + standby hours per day, at least the minimum billable hours on every day the machine was used or on standby. Breakdown hours are never billed |
| Per Day | Calendar days on hire, less days lost entirely to breakdown |
| Per Week | Billable days ÷ 7 |
| Per Month | Calendar months, pro rata by the length of each month |

Mobilisation is billed once, on the first invoice. Demobilisation is billed on the invoice that covers the off-hire date.

## Roles and permissions

| Role | Can do |
|---|---|
| **Construction Manager** | Everything: approve BOQs, approve (submit) variation orders, certificates and releases, close projects |
| **Quantity Surveyor** | BOQs, cost build-ups, variation orders (draft), payment certificates, subcontracts, hire invoices |
| **Site Engineer** | Site daily reports and equipment hire for **their own projects only**: as project manager, site engineer or team member (row-level security on projects, BOQs, items, reports, equipment and subcontracts) |
| **Accounts User / Manager** | Read certificates and subcontracts; Accounts Manager can submit retention releases |
| **Customer** (portal) | Their own projects in the client portal |

## Client portal

`/construction-projects` lists the client's projects. A login belongs to a client through a Contact linked to the Customer, or (v15 and later) through the Customer's *Portal Users*.

Each project page shows:
- work done against planned, the contract value with variations, the amount certified and the retention held, and the revised completion date
- an **S-curve**, drawn server-side as an inline SVG with no chart library
- milestones and approved variations
- every payment certificate with a **PDF download**
- the **site photos** the team chose to share

Costs, budgets and margins are never exposed. Photos and PDFs are served through permission-checked endpoints (`build_track.api.site_photo` and `certificate_pdf`), so private files stay private.

## Reports, cockpit and dashboard

| Report | What it answers |
|---|---|
| **BOQ Cost Variance** | Budget, earned value, actual, committed, CPI and forecast per BOQ item and bill (chart + summary) |
| **Construction Project Summary** | Portfolio view: contract, certified, progress against plan, cost, forecast margin, CPI/SPI, retention |
| **Construction S-Curve** | Cumulative planned / work done / certified / cost per period (line chart) |
| **Construction IPC Register** | Every certificate with deductions, invoice, outstanding and status (monthly chart) |
| **Construction Retention Register** | Retention held by clients and from subcontractors, released, balance, and anything not yet booked |
| **Construction Subcontract Liability** | Committed, certified, still to certify, retention, advance balance and unpaid invoices per subcontract |
| **Equipment Hire Utilisation** | Worked / idle / breakdown hours, utilisation, hire cost and cost per worked hour |
| **Site Manpower Summary** | Worker-days, average headcount, man-hours, overtime share and labour cost by trade, day, project or workforce |

**Construction Cockpit** (`/desk/construction-cockpit`) shows one project on one screen:
- KPI tiles and the S-curve
- what needs attention: draft BOQ, a missing site report, draft certificates, plant past its off-hire date, a CPI or SPI warning, retention due
- budget vs actual by cost type, and progress by bill
- recent site reports, plant on hire and the latest photos

The **BuildTrack workspace** has seven number cards, four charts, shortcuts and module cards.

## Automation

Daily jobs:
- **Refresh active projects**: re-read ERPNext costs, then recompute earned value, forecasts and planned progress.
- **Certificate status**: certificates paid through journals or reconciliation move to *Paid*.
- **Missing site report reminder**: on working days (the company holiday list is respected), sent to the project manager, site engineer and foremen. Desk notification, plus email when an outgoing account exists.
- **Plant past its expected off-hire date**: a weekly reminder.
- **Defects liability ending**: 30 days ahead, 7 days ahead and on the day, while retention is still held.

Each record is processed and committed on its own, so one failure never stops the rest.

## ERPNext integration

| ERPNext | How it is used |
|---|---|
| **Project, Project Type, Cost Center** | One per construction project; dates, status, % complete and estimate kept in step |
| **Customer, Supplier** | Clients, subcontractors and hire companies; their dashboards gain a *Construction* section |
| **Item, UOM, Warehouse** | Cost build-up resources, billing items, material requests |
| **Material Request → PO → PR → PI, Stock Entry, Journal Entry** | Lines tagged with a BOQ item and cost type; BuildTrack sets the line's project from the BOQ item |
| **Sales / Purchase Invoice** | Certificates and hire invoices, taxes copied from a template, advances allocated |
| **Payment Entry** | Advances and payments; payments move certificates to *Paid* |
| **Journal Entry** | Retention booking and release (party-wise, project-tagged) |
| **General Ledger** | The project's actual cost and the S-curve cost line |

## Running tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app build_track
```

The suite covers:
- **`tests/test_calculations.py`** (27 tests): retention caps, advance recovery (threshold, rate, deadline, proportional), cumulative certificates and the never-negative rule, cost build-ups, earned value, labour cost, planned value and S-curves, hire units for every rate basis, item numbering and the project status flow. These are pure functions, with no database needed.
- **Construction Project**: the ERPNext Project and BOQ created, defaults from settings, the status flow kept in step with ERPNext.
- **BOQ**: cost build-up and totals, bill checks, the approval lock.
- **Variation Order**: new items, quantity changes, time extension and full reversal on cancel; never below certified.
- **Site Daily Report**: progress to the BOQ and project %, the over-execution guard, one report per shift, labour cost.
- **Equipment Hire**: daily billing with mobilisation, hourly billing with minimum hours from site reports, the off-hire check.
- **Interim Payment Certificate**: two cumulative certificates with retention cap and advance recovery, Sales Invoice drafts, reverse-order cancellation, the lump-sum quantity guard.

Integration tests need a site where the ERPNext setup wizard has run, and skip themselves otherwise.

## Project structure

```
build_track/
├── build_track/
│   ├── hooks.py                    # ERPNext doc events, permissions, dashboards, portal, scheduler, jinja
│   ├── install.py                  # roles, read access, trades, custom fields, settings + defaults
│   ├── api.py                      # cockpit data, client portal photo and PDF endpoints
│   ├── tasks.py                    # daily refresh, certificate status, reminders
│   ├── utils/
│   │   ├── calculations.py         # pure maths: certificates, EVM, S-curve, hire units (unit tested)
│   │   ├── certificates.py         # shared IPC / subcontract certificate logic
│   │   ├── accounting.py           # invoices, advance allocation, retention journals, invoice/JE/payment hooks
│   │   ├── costing.py              # actual and committed cost from ERPNext
│   │   ├── progress.py             # project roll-up, ERPNext Project sync, S-curve data
│   │   ├── boq.py                  # BOQ totals and progress quantities
│   │   ├── tagging.py              # BOQ tags on ERPNext lines
│   │   ├── permissions.py          # site engineer and client portal access
│   │   ├── portal.py               # portal context + SVG S-curve
│   │   └── notify.py, settings.py, jinja.py
│   ├── construction_setup/         # settings, labour trades
│   ├── construction_projects/      # projects, BOQ, variations, cockpit page, workspace, 3 reports
│   ├── site_operations/            # site daily reports, equipment hire, 2 reports
│   ├── contract_billing/           # certificates, subcontracts, retention, 3 reports
│   ├── overrides/dashboards.py     # Project / Customer / Supplier dashboards
│   ├── public/                     # desk + portal CSS, shared JS, BOQ pickers for ERPNext forms
│   ├── templates/emails/           # site report reminder
│   ├── www/                        # /construction-projects, /construction-project
│   └── tests/
├── pyproject.toml
└── README.md
```

## Technical highlights

- **Contract maths as pure functions**: cumulative certificates, capped retention, FIDIC-style advance recovery with carry-over, earned value and S-curves are all unit tested without a database.
- **Native ERPNext accounting**, not a parallel ledger:
  - invoices built with ERPNext's own `set_missing_values`, totals and advance allocation
  - retention reclassified with Journal Entries and released by settling them, so ERPNext's receivable and payable reports stay right
  - hooks that extend ERPNext's `ignore_linked_doctypes` instead of fighting its cancel flow
- **Cost by BOQ item across ERPNext**: tag fields carried through Material Request → Purchase Order → Purchase Receipt → Purchase Invoice by ERPNext's own mapping, validated so every tagged line lands on the right project in the General Ledger.
- **Quantities are always recomputed from source documents**, never incremented, so cancelling and amending can't drift them.
- **Row-level security** for site engineers, and a client portal whose files go through permission-checked endpoints.
- **Version-checked**: DocType, module and report names and every ERPNext API used were verified against ERPNext and HRMS v14, v15 and v16 source.
- **Works on first install**:
  - installs before ERPNext's setup wizard
  - email is optional
  - an invoicing problem never undoes a certificate
  - every scheduled job commits per record

## Roadmap

- [ ] Gantt view of BOQ item schedules with drag-to-replan
- [ ] Mobile site diary with offline photos and GPS
- [ ] Contra charges (back-charges) on subcontractor certificates
- [ ] Price escalation / fluctuation clauses on certificates
- [ ] Multi-currency contracts

## Screenshots

_Add screenshots of the Construction Cockpit, a BOQ with its cost build-up, an Interim Payment Certificate PDF, a site diary with photos and the client portal here._

## License

MIT. See [license.txt](license.txt).
