# Santhigiri Restaurant Management System (RMS) — Odoo 19

Customised Restaurant Management System for **Santhigiri Veg Restaurant**, built on
**Odoo 19 Community** (no Enterprise modules). Phase 1 covers Stores, Kitchen, Dining/POS,
Juice, Bakery and Accounting, all running on one Odoo database.

> **This file is the project tracker.** Update the status tables and the
> [Progress Log](#8-progress-log) every time a task is started, finished or blocked,
> so anyone (or any new session) can pick up from where work stopped.

---

## 1. Quick Start — Resuming Work

1. Read [§5 Status Dashboard](#5-status-dashboard) to see which area is active.
2. Open the matching task list in [§6 Task Breakdown](#6-task-breakdown) and pick the first
   unchecked item.
3. Check [§7 Open Questions](#7-open-questions--pending-decisions) — some tasks are blocked
   on BRS decisions.
4. When done, tick the box, update the dashboard, and add a line to [§8 Progress Log](#8-progress-log).

Status legend: ✅ Done · 🟡 In progress · ⏳ Not started · ⛔ Blocked · 🧪 Built, awaiting test/UAT

---

## 2. Environment

| Item | Value |
|---|---|
| Odoo version | 19.0 **Community** |
| Odoo source | `/home/fisel/odoo19/odoo` (addons in `/home/fisel/odoo19/odoo/addons`) |
| Custom addons path | `/home/fisel/odoo19/santhigiri` |
| Not to be used | `/home/fisel/odoo19/odoo-19.0+e.20250922` (Enterprise — reference only) |
| Requirement docs | `~/Documents/santhigiri/Santhigiri_Veg and Restaurant_BRS_V2.pdf`, `~/Documents/santhigiri/RMS_Phase1_Strategic_Plan.docx` |
| Localisation | India (`l10n_in`, GST) |
| Module author / license | Oskloud · LGPL-3 |

### Ground rules
- **Community only.** Before adding a dependency, confirm it exists in `odoo/addons`.
  Enterprise-only features must be built in-module or taken from OCA:
  | Enterprise feature | Community replacement |
  |---|---|
  | `approvals` | Custom approval matrix (done in `santhigiri_stores`) |
  | `pos_preparation_display` (KDS) | Custom KDS module (Kitchen / Juice) |
  | `account_reports` (P&L, Balance Sheet) | OCA `account_financial_report` or custom reports |
  | `quality_control` | Accepted / rejected qty on receipts (done in stores) |
  | `pos_iot` | Browser / network printers via standard POS |
- Write fresh v19 code; older modules (e.g. `mamalla_stores`, Odoo 18) are **reference only**,
  not to be ported mechanically.

### Running
```bash
# install / upgrade a module
python3 /home/fisel/odoo19/odoo/odoo-bin -c <your.conf> -d <db> -u santhigiri_stores --stop-after-init

# run module tests
python3 /home/fisel/odoo19/odoo/odoo-bin -c <your.conf> -d <test_db> -i santhigiri_stores \
    --test-tags /santhigiri_stores --stop-after-init
```

---

## 3. Repository Layout

| Folder | Purpose | Status |
|---|---|---|
| `santhigiri_stores/` | Phase 1 §2.1 — Store Management (requisition, indent, PO, receipt, issue) | 🧪 |
| `mamalla_stores/` | Odoo 18 stores module — **reference only**, do not install | — |
| `iza_web_theme`, `iza_web_colors`, `iza_web_appsbar`, `iza_web_chatter`, `iza_web_dialog` | Backend UI theme / UX add-ons | Third-party |
| `iza_attendance`, `iza_hr_holidays` | HR add-ons | Third-party (out of Phase 1 scope) |
| `../sasv_crm_sales/` | SASV CRM, Sales & Marketing (separate BRS) — **outside this repo** at `/home/fisel/odoo19/sasv_crm_sales`, not in git, not on the running server's addons path. See §6.8 | 🧪 |
| `santhigiri_sales/` | BRS 6 Sales controls: price basis Sales Price / MRP, price lists per customer type, discount approval. See §6.0c | 🧪 |
| `santhigiri_kitchen/` | **Single kitchen module**: kitchen items, versioned recipes, Cooking Entries, Ready Food stock; later the Kitchen/Juice display and POS made-to-order consumption. See §6.3 | 🟡 |
| `santhigiri_pos/` | BRS 7 POS controls for every counter: reasons for discounts / complimentary / price overrides / refunds / voids + control log, Card / UPI settlement reference, credit limit on Customer Account, one sales journal per counter. See §6.0d | 🧪 |
| *(planned)* `santhigiri_accounting` | GST, journals, reports, reconciliation | ⏳ |

---

## 4. Phase 1 Requirements (Summary)

Full text: Phase 1 Requirements document / BRS V2. Detailed workflows, approval levels,
stock-consumption rules, billing policies and reports are finalised at BRS approval.

| # | Area | Goal |
|---|---|---|
| 1 | **Store Management** | Department material requests → stock check → indent for shortfall → approval → PO → receipt → internal issue. Track requested / approved / issued / pending qty. |
| 2 | **Kitchen (KDS)** | Receive food orders from Dining POS automatically; show order no., table, items, qty, notes; statuses New → Preparing → Ready; notify Dining; handle modifications/cancellations; track prep time. **No separate billing.** |
| 3 | **Dining (POS + QR)** | Tables, waiter POS, customer QR ordering; route food → Kitchen, beverages → Juice; add-on orders; one consolidated bill; payments, invoices, refunds, GST. |
| 4 | **Juice Section** | Display beverage orders from Dining (prep only, no duplicate sale) + separate takeaway POS billing; stock by finished goods or ingredients. |
| 5 | **Bakery** | Dedicated POS: products by category, barcode, taxes/discounts, receipts, refunds; stock update; separate session & sales reports. |
| 6 | **Accounting** | Invoices, vendor bills, credit notes; cash/UPI/card reconciliation; GST & journals; stock valuation & ingredient consumption; P&L, Balance Sheet; POS session closing; audit trail. |

**Core principle:** one central sales transaction per customer order — preparation
departments (Kitchen, Juice) never create duplicate sales.

---

## 5. Status Dashboard

_Last updated: 2026-11-05_

| # | Area | Module(s) | Status | Progress | Next step |
|---|---|---|---|---|---|
| 1 | Store Management | `santhigiri_stores` | 🧪 Built, awaiting UAT | ~90% | Master data load, approval matrix config, UAT with stores team |
| 2 | Kitchen | `santhigiri_kitchen` (custom) | 🟡 Recipes, cooking, POS stock link, Kitchen/Juice displays, day close built | ~80% | UAT; client to set "Leftover Goes To" per dish |
| 3 | Dining (POS + QR) | `pos_restaurant`, `pos_self_order` + `santhigiri_kitchen` | 🟡 Waiter POS + PIN login + table QR ordering + bill split built | ~75% | Real staff names / PINs |
| 3b | POS Controls (BRS 7, all counters) | `santhigiri_pos` | 🧪 Built: reasons + control log, Card / UPI reference, credit check, journal per counter | ~90% | Client: reasons list, discount limit, credit limits; UAT at both counters |
| 4 | Juice Section | `santhigiri_kitchen` (Juice = preparation station) + Restaurant POS | 🟡 Juice Counter display + juice recipes built; billed on the Restaurant POS (no separate POS) | ~80% | UAT with the restaurant; juice sales report |
| 5 | Bakery | `santhigiri_bakery` (own app) + Kitchen engine + Supermarket counter | 🟡 Built: recipes, baking batches with expiry, send to Supermarket | ~70% | UAT; bulk / advance orders later (Sales phase) |
| 7 | Supermarket (Retail + Veg/Fruit, one counter) | `santhigiri_supermarket` + `santhigiri_stores` | 🟡 BRS 10 / 11 built: counter (barcode + weight labels, batches by expiry, cashier PIN, prices managers only, MRP cap, promotions), expiry alerts, Slow / Non-Moving, Batch Audit, damage, batch margin, stock count with approval, profitability | ~90% | Confirm hex label code with ONION / CARROT labels; switch price updates to Export to Scale; test labels at the counter; real cashier names / PINs, MRPs, promotions; then full UAT |
| 6 | Accounting | `l10n_in`, `l10n_in_pos`, `stock_account`, OCA reports | ⏳ Not started | 0% | Chart of accounts, GST, journals, payment methods |
| — | **SASV CRM & Sales** (separate BRS) | `sasv_crm_sales` | 🧪 Milestone 1 built | M1 of 8 | UAT of lead → active customer; then M2 Quotation / SO |

---

## 6. Task Breakdown

### 6.0 Master Data — `santhigiri_masters` (BRS 4) 🧪
- [x] Vendor master: category, delivery schedule, approved / blocked with reason, quality & delivery ratings, price and rejection history
- [x] Customer master: type, approval for institutional / Ashram customers, credit-limit approval on Sales Orders
- [x] Item master: last purchase price (pre-fills RFQ), storage condition, MRP (Supermarket), shelf life / batches (Stores), recipes (Kitchen)
- [x] Governance: duplicate GSTIN / internal reference blocked, name / phone warned, change history
- [x] Real product master (1,144 items) and opening stock imported from Tally
- [ ] Client to fix the 170 items in `Product_Import_Issues.xlsx` (rates, GST, MRP)
- [ ] Recipes for the 401 made-in-house dishes
- [ ] Vendor and customer masters from Tally
- [ ] Authorised-roles review for master data changes (config, UAT)

### 6.0b Purchase — BRS 5 ✅
- [x] P-01 Indent reason + cost centre (analytic) to PO lines
- [x] P-03 / P-04 Alternative RFQs from the indent, comparison and Comparative Statement PDF
- [x] P-07 3-way match with tolerances and exception approval
- [x] P-08 Vendor Performance report
- [x] PO numbering as per BRS: PO-YYYYMMDD-XXXX from creation (no RFQ number)
- [ ] Client: set cost centres on departments

### 6.0c Sales — `santhigiri_sales` (BRS 6) 🧪
- [x] 6.1–6.4 Quotation (S00XXX, expiry date) -> Sales Order -> Delivery -> Invoice: Odoo standard
- [x] Price basis on the order (BRS 4.4): Sales Price (price list) or MRP (GST included; items without MRP keep the sales price)
- [x] Price lists per customer type (Institutional, Staff, Ashram ...) unless the customer has its own; bulk pricing = minimum quantity rules
- [x] Discount approval: line Disc.% above the limit (Sales settings, default 10%) needs a Sales Manager; changed discounts ask again
- [x] Credit and customer approval (from Master Data)
- [x] Live: ran `santhigiri_sales/scripts/setup_sales.py` (turns on line discounts + price lists)
- [ ] Client: price lists / rates per customer type, discount limit, sales teams (channels)

### 6.0d POS Controls — `santhigiri_pos` (BRS 7) 🧪
- [x] 7.1 / 7.2 / 7.3 POS configuration and session flow (opening cash, cash count, closing, posting): Odoo standard; Restaurant and Supermarket each have their own cash journal and payment methods
- [x] 7.1 Sales journal per outlet: `santhigiri_pos/scripts/setup_pos_controls.py` ("Restaurant Sales" / "Supermarket Sales")
- [x] 7.4 Reasons (client: **reason only**, no manager PIN): discount above the counter's limit, complimentary (100%), changed price -> asked at Payment; refund -> asked when it starts; items already sent to the kitchen cancelled -> asked at Send / Release table / delete order
- [x] 7.4 Control log: Point of Sale > Reporting > Discounts, Refunds & Voids (list / pivot by type, reason, counter, cashier, day)
- [x] 7.4 Payment reconciliation: *Ask Reference* on Card / UPI methods, reference on the order's payments and the Payments list
- [x] 7.4 Institutional / Ashram credit: Customer Account needs an approved customer within the credit limit (posted + open-session credit)
- [x] Live: installed, `setup_pos_controls.py` run (Restaurant Sales RESPS / Supermarket Sales SUPPS, Ask Reference on Card / UPI)
- [ ] Check the reasons list with the client
- [ ] Client: reasons list, discount limit per counter (default 0 = every discount needs a reason), credit limits per customer

### 6.1 Store Management — `santhigiri_stores` 🧪

**Built** (code present in module):
- [x] Main Store + department stock locations (Kitchen, Juice, Bakery, …); dept. users see own department only
- [x] Material Requisition: Draft → Submitted → Approved → Partially Issued / Issued (+ Rejected, Cancelled)
- [x] Stock check before procurement; partial issue; short close
- [x] One-click Indent for the shortfall quantity
- [x] Indent approval matrix (amount / department / item category, multi-level); cannot approve own indent
- [x] Indent states: Draft → Submitted → Approved → Partial PO / PO Created (+ Rejected, Cancelled)
- [x] Multiple Indents → one PO, same item merged onto one PO line
- [x] PO: Direct / Local purchase type, reject & revise with reasons, Local-purchase bill-date check
- [x] Receipts with accepted / rejected qty; over-receipt blocked
- [x] Issue to departments via internal transfers
- [x] Department returns; wastage with reason codes
- [x] Batches with expiry dates on kitchen raw materials: auto batch name + expiry at receipt, FEFO issue, expired stock blocked from issue / cooking / POS counts, Expiry Dates report
- [ ] Client to confirm shelf life (days) per raw item and correct OPENING batch dates
- [x] Reordering rules that raise Indents
- [x] Financial-year document numbering
- [x] Tracking of requested / approved / issued / pending qty; due-date status
- [x] Stock Register report + Item Ledger dashboard (OWL)
- [x] Stock Ageing report (0-30 / 31-60 / 61-90 / 91-180 / 180+ days, FIFO from receipts, with value):
      Stores ▸ Reports ▸ Stock Ageing opens the list directly (on screen only, no PDF); also the **Stock Ageing** smart button on the item form and the Action menu on the item list; list / pivot views, Excel export
- [x] Automated tests: 15 flow tests + 1 UI test (`tests/`)

**Remaining:**
- [x] Test suite run on `stores_test` DB (2026-10-26): 14 flow tests passed, 0 failed; UI test skipped (`websocket-client` not installed in venv)
- [ ] Install `websocket-client` in the venv and run the UI test
- [ ] Load master data: departments/locations, product categories, items (HSN, UoM), vendors
- [ ] Configure approval matrix levels as per BRS
- [ ] Configure user access groups per department
- [ ] UAT with Stores team; capture feedback
- [ ] Fix UAT issues & sign-off

### 6.2 Dining — POS, QR Ordering, Billing ⏳
- [x] `pos_restaurant` (Main Floor / Patio, 12 tables each), `pos_self_order`, `l10n_in_pos` installed; Restaurant POS set to QR menu + ordering, table service, pay after the meal
- [x] Waiter PIN login (`pos_hr`): sample staff Waiter 1–3 (minimal: no refunds), Cashier 1 (basic), Administrator (manager); kitchen tickets show the logged-in waiter (`scripts/setup_waiter_pins.py`)
- [ ] Replace sample staff with the real waiters; each sets their own PIN
- [x] Bill split (Odoo's Split, on): dishes moved to a split bill - or between merged / unmerged tables - stay sent; kitchen tickets follow them (`kitchen.ticket.line.order_id`, `pos.order.kitchen_lines_moved`), so nothing is cooked twice or struck through
- [x] Table QR ordering: QR orders go straight to the Kitchen / Juice displays (waiter shown as "QR order"), the waiter gets an alert, sold-out dishes show Sold out on the QR menu and are refused by the server; waiter and QR orders on the same table never reach the kitchen twice
- [x] Table QR Codes PDF made on our server (POS ▸ Tables ▸ Get QR Codes, or Point of Sale config ▸ Print ▸ Table QR Codes), 4 per page; Odoo's own button posted the tables to odoo.com's QR stand shop (and got rate-limited)
- [ ] Product categories split into Food vs Beverage for routing
- [x] Route dishes → Kitchen display, juice → Juice Counter display (by the dish's "Prepared At" station)
- [x] Add-on orders for existing table orders (each Send makes a new ticket)
- [ ] Consolidated bill per table/order; bill split if required by BRS
- [x] Payment methods: Cash, Card, UPI, Customer Account - final for Dining (client, 2026-11-02)
- [x] GST on restaurant dishes: 5% (CGST 2.5% + SGST 2.5%) included in the menu price, SAC 996331 (`santhigiri_kitchen/scripts/setup_restaurant_gst.py`)
- [ ] Invoices, receipts, refunds (GSTIN still to be entered on the company)
- [x] Order Ready shown back to the waiter (POS alert + bell); Served step not built

### 6.3 Kitchen — `santhigiri_kitchen` (custom, Community) 🟡

Flow agreed 2026-10-29: Main Store → **Material Requisition** → Kitchen → **Cooking Entry** (recipe) →
**Ready Food** → table order (POS) → kitchen marks Ready → waiter serves → add more / close bill.
Juice counter is part of the restaurant; Bakery belongs to the supermarket (out of scope for now).

**Built — recipes & cooking** (2026-10-29, installed on `SANTHIGIRI_28OCT`, depends on `mrp`):
- [x] Kitchen item type on product: Raw Material / Semi-finished / Dish; dish preparation Batch Cooked / Made to Order; station Kitchen / Juice Counter; shelf life, storage
- [x] Recipes on the BoM: version, effective date, approval (Kitchen Manager), standard yield, portion size, cook time, expected wastage %, allergens, method, batch & unit cost; approved recipe locked → "New Version"
- [x] Multi-level recipes: semi-finished items (batter, sambar, chutney, masala) cooked into the Kitchen and used by dishes
- [x] Cooking Board (tablet kanban: Ready / In Kitchen qty, big Cook button) and Cooking Entry (COOK/26-27/0001) posting through a Manufacturing Order
- [x] Yield & ingredient variance; reason required beyond expected wastage; blocks when Kitchen stock is short (→ raise MR); meal session; cost per unit from valued moves (AVCO)
- [x] Ready Food location + Cooking operation type per company ("Kitchen ▸ Configuration ▸ Set Up Kitchen")
- [x] Sample data script `santhigiri_kitchen/scripts/load_sample_data.py` (18 raw, 4 semi-finished, 6 dishes, 10 recipes, opening Main Store stock; AVCO on kitchen categories) — loaded for company 3
- [x] Tests: 11 passed (`kitchen_test` DB); Stores tests still 16 passed
- [ ] Client review of the flow on sample data; replace samples with the real menu / categories

**Next — POS link & kitchen display:**
- [x] Made-to-order dishes: consume recipe ingredients from Kitchen/Juice at POS sale; batch-cooked dishes sold from Ready Food (operation type Restaurant Orders, Kit ingredients routed to the dish's station; approved recipe version in force)
- [x] Show dishes left on POS cards ("N left" / "Sold out"), net of open table orders; adding a sold-out dish is blocked; live push on cooking, issue, sale and order sync + 60 s refresh
- [x] POS menu sections Meals / Tiffin / Juice on the Restaurant POS (sample data); UPI payment added when no session is open
- [x] End-of-day close (Kitchen ▸ Day Close): counting sheet of Ready Food dishes + semi-finished items in Kitchen / Juice (opening, cooked, sold / used, system qty); counted → wastage / Ashram / carry forward; count difference posted as inventory adjustment; blocked while tables are unpaid; Kitchen Manager closes; one close per day
- [x] Leftover Report (Kitchen ▸ Reporting): cooked / sold / wasted / Ashram / short per item and day, with cost
- [x] Per-item "Leftover Goes To" (carry forward / Ashram / wastage) proposes the split
- [x] Data model: `kitchen.ticket` / `kitchen.ticket.line` per order and station, lines keyed by the POS line uuid (no sale duplication)
- [x] Preparation stations Kitchen / Juice Counter, from the dish's station; batch dishes shown as "Serve" items
- [x] Displays (Kitchen ▸ Displays): OWL, bus push + 30 s refresh, sound on new ticket; table, order no., waiter, items, qty, notes, minutes waiting (amber 10, red 20)
- [x] Statuses New → Preparing → Ready, Recall from the Done list (Served not built)
- [x] Notify the Restaurant POS when ready (sticky alert with table and items)
- [x] Cancellations before Ready struck through; whole ticket cancelled leaves the board; note changes update the open ticket
- [x] Sent / Started / Ready times on each ticket; Kitchen Tickets history list (Kitchen ▸ Displays)
- [ ] Optional: kitchen ticket printing

### 6.4 Juice Section 🟡
- [x] Juice Counter display receiving juice lines from the Restaurant POS (prep only)
- [x] ~~Separate Juice POS~~ - not needed: juices are billed on the Restaurant POS (client, 2026-11-02)
- [x] Inventory method: juices are Made to Order dishes on the Juice station; their recipe (Kit) consumes the ingredients at sale
- [ ] Juice session & sales reports

### 6.5 Bakery ⏳
- [ ] Dedicated Bakery POS config & session
- [ ] Product categories, barcodes, pricing / pricelists
- [ ] Taxes & discounts (`pos_discount`)
- [ ] Receipts, payments, refunds
- [ ] Stock update (finished goods or recipe method)
- [ ] Separate Bakery session & sales reports

### 6.6 Accounting ⏳
- [ ] Indian chart of accounts & GST taxes (`l10n_in`)
- [ ] Journals: sales per POS, purchase, cash, bank, UPI, card
- [ ] Customer invoices, vendor bills, credit notes
- [ ] Payment reconciliation (cash / UPI / card)
- [ ] POS session closing & cash control
- [ ] Stock valuation (`stock_account`) & ingredient consumption accounting
- [ ] Expense tracking
- [ ] P&L, Balance Sheet, GST reports (OCA `account_financial_report` or custom)
- [ ] Audit trail for financial transactions

### 6.7 Cross-cutting ⏳
- [ ] Company setup, users & access rights matrix
- [ ] Backend theme (`iza_web_*`) compatibility check on Odoo 19
- [ ] End-to-end UAT: Indent → PO → Receipt → Issue → POS order → KDS → Bill → Accounting
- [ ] Data migration / opening stock
- [ ] Staff training & go-live checklist

---

### 6.8 SASV CRM, Sales & Marketing — `sasv_crm_sales` 🧪

Source: `~/Documents/santhigiri/SASV_CRM_Sales_Marketing_BRS_V2.pdf`. One module at `/home/fisel/odoo19/sasv_crm_sales` (checked 2026-11-07: **not installed on any database** - `SANTHIGIRI_OCT23` no longer exists; on `SANTHIGIRI_28OCT` it is listed as uninstalled), was installed on `SANTHIGIRI_OCT23`
(same DB as the restaurant). Approval data lives on the **customer master** (`res.partner`) and is edited
from the lead form through related fields.

**Milestone 1 — Lead → 6-level approval → Active customer** (built 2026-10-26)
- [x] Lead: Monthly Sales Potential, automatic A/B/C/(D) category (slabs in CRM Settings), Expected Conversion Date, filters/group-by
- [x] Pipeline: New Lead → Executive Visit → Party Data Collection → ASM → RSM → DGM → Finance → GSM → Active; drag only between New Lead and Executive Visit
- [x] Buttons: Log Visit, Start Data Collection (creates Draft customer), Submit, Approve / Return / Lost with remarks; approval history; to-do activity for the next approver; "Awaiting My Approval" filter
- [x] Mandatory data checked per step (PAN/Aadhaar/Region/doctor; ASM area data; RSM type & credit); PAN and Aadhaar format checks
- [x] Customer Types (10 from BRS) pre-fill discount, credit, return policy; RSM changes need Commercial Remarks
- [x] RSM approval report (PDF) attached and sent to DGM
- [x] Outside Kerala ends at the stage marked "Final for Outside Kerala" (Finance by default)
- [x] Activation: Customer ID, Active, payment term from credit period, credit limit, pricelist; lead Won
- [x] Draft / Lost customers blocked on quotations and sales orders
- [x] Roles: Executive, ASM, RSM, DGM, Finance, GSM, Sales Admin; ASM/RSM named per sales team
- [x] Tests: 8 passed (`stores_test` DB)
- [ ] Set up users, sales teams (ASM/RSM), and test the full flow in the UI (UAT)
- [ ] Customer ID format, Students discount type, discount structures for Hospital/Institution/etc. (from SASV)

**Next milestones:** M2 Quotation & SO (type discount, IK/OK/Calicut stock, shortage alerts) · M3 Delivery (packing, Store In-Charge approval) ·
M4 Invoice (bill verification, payment alerts) · M5 Agency (certificate, cancellation) · M6 Targets · M7 Tour / activities / samples · M8 WhatsApp & reports

## 7. Open Questions / Pending Decisions

To be resolved at BRS approval. Move items to the Decisions table once answered.

| # | Question | Affects | Status |
|---|---|---|---|
| Q1 | Approval levels and amount thresholds for Indents / POs | Stores | Open |
| Q2 | Juice stock method: finished beverage vs ingredient (recipe/BoM) | Juice, Accounting | Open |
| Q3 | Bakery stock method: finished goods vs recipe | Bakery, Accounting | Open |
| Q4 | Kitchen ingredient consumption: auto via recipe on sale vs department issue only | Kitchen, Stores, Accounting | **Decided 2026-10-29**: both — batch-cooked via Cooking Entry, made-to-order at POS sale |
| Q5 | Bill splitting / service charge / tips policy for Dining | Dining | Open |
| Q6 | QR ordering: pay-at-table online or pay at counter | Dining, Accounting | Set up as pay after the meal through the waiter POS (2026-10-29, Odoo default) - confirm with client; online payment later if wanted |
| Q7 | Payment methods & UPI provider (e.g. Razorpay / Pine Labs) | Dining, Juice, Bakery, Accounting | **Decided 2026-11-02** for Dining: Cash, Card, UPI, Customer Account - no payment-provider integration |
| Q8 | Required financial / GST reports list | Accounting | Open |

| Q9 | SASV: is "GM level" for Outside Kerala the Finance step (current default) or another approver? | SASV CRM | Open |
| Q10 | SASV: approve by role only, or by the team's own ASM/RSM (built: team's own when named on the team) | SASV CRM | Open |

### Decisions made

| Date | Decision |
|---|---|
| 2026-10-23 | Build on **Odoo 19 Community only**; no Enterprise dependencies. |
| 2026-10-23 | Stores module first; `mamalla_stores` (Odoo 18) used as reference, rewritten fresh for v19. |
| 2026-10-23 | One Main Store receives all vendor deliveries; departments are internal locations filled only by issues. |
| 2026-10-29 | One kitchen module `santhigiri_kitchen` (recipes, cooking, ready food, later KDS + POS link). Dishes are Batch Cooked or Made to Order; semi-finished items supported; cooking on a tablet; Juice in restaurant scope, Bakery out. Kitchen categories use Average Cost. |
| 2026-11-02 | **No separate Juice POS**: juices are ordered and billed on the Restaurant POS and prepared at the Juice Counter display. Dining payment methods are final: Cash, Card, UPI, Customer Account. |
| 2026-11-04 | **POS controls (BRS 7.4): reason only.** Discounts, complimentary items, price overrides, refunds and voids need a reason from the cashier and are logged; no manager PIN (Odoo's manager-only price change on the Supermarket counter stays). |
| 2026-10-29 | Tea and coffee are **not** part of the restaurant: they will run on a separate POS later. The Juice Counter stays in the restaurant. |
| 2026-10-29 | Stock tracking follows preparation: raw materials, semi-finished items and Batch Cooked dishes are tracked; **Made to Order dishes are not tracked** and their recipe is a **Kit** (ingredients consumed from the counter at sale, no Cooking Entry). |

---

## 8. Progress Log

Newest first. One line per meaningful change: date — area — what was done — next.

| Date | Area | Update |
|---|---|---|
| 2026-11-05 | Supermarket | Export to Scale: button on Today's Rates (menu removed) and **Save to Folder** field (`res.company.supermarket_scale_folder`, remembered): Odoo also writes the file into that folder on the Odoo server - e.g. a network folder shared from the JHMA PC; checks it exists and is writable; download kept. Browsers cannot save into a chosen PC folder themselves. Live upgraded. Tests 15 passed. |
| 2026-11-05 | Supermarket | User test: a rate changed on Tally's '7 UP' (no scale code) did not reach Export to Scale - correct, the scale item is '7 UP 750 ML- 40' (PLU 652), but Today's Rates mixed both lists (1,542 items). Today's Rates now opens on **On the Scales** (1,134 items with a PLU); filters Not on the Scales / Price Changed, search by PLU, group by section. Live upgraded (server restart needed). Open: 408 Tally items (bakery, soft drinks, ice creams ...) are also on the Supermarket counter and may duplicate Total Mart scale items - client to decide which list stays. |
| 2026-11-06 | Stores | **Bill before the GRN is validated**: a PO line is billable for what is on its GRNs - received + accepted qty on open GRNs (`qty_to_invoice`), so *Create Bill* shows as soon as a GRN exists (ordered 10, GRN 6 -> bill 6). If the GRN is then validated short (5), the line shows -1 to bill: a credit note is due. Items set to bill on ordered quantities keep Odoo's rule. Live upgraded and billable quantities recomputed: PO-20261106-0009 (5 x 7 UP, GRN REC/26-27/0015 open) and PO-20261104-0008 (10 x ICING CAKE, REC/26-27/0014 open) now To Bill. Tests 130 passed. |
| 2026-11-06 | Kitchen | **Import Recipes** (Kitchen > Recipes > Import Recipes, Kitchen Manager; `kitchen.recipe.import`): *Download Template* gives `Recipe_Import_Template.xlsx` (sheets Recipes / Example / How to Fill / Units; copy in `~/Downloads`). One row per ingredient: Dish / Item, Batch Yield, Yield Unit, Portion Size, Cook Time (min), Expected Wastage %, Ingredient, Quantity, Unit, Method; recipe columns on the item's first row. Items and ingredients matched by Internal Reference or name (case / spacing ignored); units by name or usual spellings (kgs, gm, ltr, nos, pcs ...), checked against the item's unit. All recipes come in as Draft (Made to Order dishes as Kit recipes): a draft is replaced, an approved recipe gets a new version. Any error row -> nothing imported, every row reported. Live: 401 dishes, 0 semi-finished items, 1 recipe - semi-finished items (sambar, batters, gravies) still to be created before their recipes. Kitchen tests 52 passed. |
| 2026-11-07 | Project | **BRS development tracking sheet** `~/Downloads/Santhigiri_BRS_Tracker.xlsx` (script kept in the session scratchpad): every development point of BRS V2 (sections 4-23, plus Accounting and go-live) - 188 points with BRS ref, class, module, status (Done / In Progress / Not Started / Waiting on Client / Changed), what is built, next action, owner, completed date, UAT. Summary sheet counts by area with formulas: 102 done, 16 in progress, 50 not started, 17 waiting on the client, 3 changed by client decision (55% done). Reworked to the client's layout: first sheet **Progress** (one row per module - Requirement Gathering status / %, BRS Stage, Development status / Dev %, UAT, Go-Live, Current Stage, Remarks - plus Open Tasks for the client); Dev % and Current Stage are formulas over the **BRS Points** sheet. |
| 2026-12-01 | Project | **Pending list and client dependencies** `~/Downloads/Santhigiri_Pending_and_Client_Dependencies.xlsx`, taken from the BRS Points sheet (status as of 07-Nov). Sheet **Client Dependencies** (38 items, grouped: 19 data to share, 14 decisions, 5 scope to confirm) has the item needed, what it blocks, and Requested On / Received On columns to track follow-up. Sheet **Pending Development** (55 items: 43 not started, 12 in progress) is grouped by BRS area with a Needs Client Input flag. Pet Pooja migration and Tally push are included. Same content also as a Word document `~/Documents/Santhigiri_Pending_and_Client_Dependencies.docx` (landscape, summary + both lists). |
| 2026-12-09 | Project | **UAT database `santhigiri_uat`** (new, live untouched; run with addons path `odoo/addons,santhigiri`, port 8071). One company *Santhigiri Restaurant & Total Mart* (Kerala, INR, l10n_in), no demo, no Hospital / College (`santhigiri_company_scope` not installed); masters, stores, pos, kitchen, supermarket, bakery, sales + iza theme. Restaurant counter made by hand (AC Hall 101-112, Non-AC Hall 1-12; Cash (own journal *Cash Restaurant* CSHR) / Card / UPI / Customer Account; QR mobile ordering; PIN login); Set Up Kitchen / Supermarket run. Real masters: Tally master 1,144 items (+ opening stock 114 raw), restaurant GST on 401 dishes, raw-material batches / expiry, full scale file `Downloads/plu_20261105 101658.txt` (the `Documents/plu_20261106 110009.txt` export holds only 1 changed item) - 53 veg / fruit with real PLU and rate, 80 vegetables on the counter. Samples: supermarket (10 packed items; sample Carrot / Banana dropped, their codes clash with real PLUs), kitchen, bakery, waiter / cashier PINs, POS journals, sales price lists, 5 vendors, 5 customers (Ashram Guest House left To Approve). Sample transactions: Kitchen requisition issued, Juice requisition + Supermarket request + dairy indent submitted, indent -> PO -> GRN with 2 kg tomato rejected, 1 RFQ, veg PO received into SMKT, closed Supermarket session (3 bills incl. 2.17 kg tomato), damage report in draft, cooking Sambar + Veg Meals (40 plates), closed Restaurant session (3 table bills). Scripts in the session scratchpad (`uat_tx_*.py`). UAT test document `~/Documents/Santhigiri_UAT_Test_Cases.docx`: logins / PINs, sample data list, 48 test cases (Masters 6, Stores 10, Restaurant 12, Supermarket 14, Bakery 4, End-to-end 2) with steps, expected result, Pass / Fail, Remarks, and a sign-off page. |
| 2026-12-11 | Kitchen | **Order types on the restaurant POS** (Odoo presets): Dine In (default), **Takeaway** (asks the customer's name, no pickup slot), **Swiggy / Zomato** (ask the platform order no. `pos.order.online_order_ref`, put the platform on the bill as customer, offer only their own Customer-Account payment method - not offered on other types; no invoice). Odoo's Delivery type taken off. *Kitchen > Configuration > Set Up Order Types* (`res.company._kitchen_order_types_setup`, re-runnable; needs the POS session closed) and *Order Types*. **Parcel charges**: *Parcel Charge* on each dish (Kitchen tab); on Takeaway one 'Parcel Charges' line (service PARCEL, dish GST, hidden from the grid) = sum of charge x qty, kept in step with every change. Counter orders go to the kitchen at Payment without Odoo's 'send?' question, and are sent after payment if still unsent. Kitchen tickets labelled TAKEAWAY / SWIGGY (+ order no.); receipt shows type, order no. and token. **Order Status screen** (*Kitchen > Displays > Order Status (Counter / TV)*): tokens Preparing -> Ready to Collect (all stations ready; chime + blink) until *Picked Up* (`kitchen_picked_up`, Undo); ready tokens drop off after 2 h. **Sales by Order Type** (Kitchen > Reporting; `report.pos.order.preset_id`). Tests: 9 + 1 tour (POS + status screen); kitchen / pos / supermarket suites 85 passed. UAT: upgraded, Restaurant/00005 closed (3 empty drafts cancelled), set up, sample parcel charges Rs 10 food (322) / Rs 5 drinks (84); UAT document now 52 cases (R-13..R-16). Live not upgraded. Open: client's real parcel charges; Swiggy/Zomato order import is manual (Odoo's connector is Enterprise). |
| 2026-12-11 | Kitchen / POS | **Customer by phone + points scheme** (restaurant). Takeaway asks *Phone number* + *Name* (popup `CustomerPhonePopup`) instead of Odoo's name-only popup; the restaurant *Customer* button opens the same popup (*Customer List* link to Odoo's search). A known number (last 10 digits, spaces / +91 / 0 ignored: `res.partner.kitchen_lookup_customer`) shows name + points; a new number + name registers the customer (`kitchen_find_or_create_customer`, POS users only, type Registered - created with sudo since cashiers cannot create contacts). No phone = name only, no points. **Points** on Odoo loyalty (`pos_loyalty`, now a dependency of santhigiri_pos and santhigiri_kitchen): program *Santhigiri Points* made by *Set Up Order Types & Points* (`_kitchen_points_setup`, once; later rate edits kept) - 1 point per Rs 100 (money rule 0.01), Restaurant POS only, not in Sales. New generic fields (santhigiri_pos): program *Whole Points Only* (round down) and *No Points For* order types (Swiggy, Zomato: earn and use nothing); reward *Minimum Bill* (Rs 699, taxes incl., before the reward; reward dropped if the bill falls below) and *Once per Bill*. Reward: 100 points = Rs 100 off (Rs 699 -> Rs 599). Tests: 3 + tour (lookup, Rs 640 no reward, Rs 720 reward once, new customer, Swiggy no points; balances 150-100+7=57); kitchen / pos / supermarket 89 passed. UAT upgraded + set up; sample customer *Meera (UAT sample)* 9847012345 with 150 points; UAT document 54 cases (R-17, R-18). Live not upgraded. |
| 2026-12-11 | All | **Clean-up before the first push to Git.** Removed two empty curl cookie files left in `iza_web_appsbar` / `iza_web_theme` static folders, unused `api` imports (5 iza modules) and `Form` (stores test), dead `pos.config.action_kitchen_table_qr` (the Table QR report prints from the Print menu) and the unused `clearStatusFilter` in the Item Ledger. Checked: no debug prints / console.log, every view and asset file loaded by its manifest, no passwords or keys; setup/import scripts kept (documented here). Tests: bakery, kitchen, masters, pos, sales, stores, supermarket - 144 passed. |
| 2026-12-11 | Theme | **Company form error on the test server fixed** (`iza_web_chatter`): *"xpath //button[@t-if='showsAttachmentPopout'] cannot be located"* - the server runs another Odoo 19 build whose chatter template differs, so the template xpath broke every form with a chatter. Replaced by a JS patch of `Chatter.showsAttachmentPopout` (popout only when the chatter is beside the form; new `chatter_popout.js`), which works on any build. Checked in the browser (company form + chatter). Note: the server's Odoo build differs from the local one (also seen: IAP settings button, `res.company.tz`). |
| 2026-11-06 | Kitchen | Sample recipe file `~/Downloads/Recipe_Import_Sample.xlsx`: 10 recipes / 47 ingredient rows with live item names (COFFEE, BLACK TEA [3], CHAPATHI [21], MASALA DOSA, APPAM, IDIYAPPAM, LIME JUICE, JUICE - PINEAPPLE, FRIED RICE, KAPPA; CHAPATHI / BLACK TEA by Internal Reference as their names are duplicated). Live dry run (rolled back): all 10 imported as Draft Kit recipes, MASALA DOSA as version 2. Quantities illustrative - kitchen to give real figures. |
| 2026-11-06 | Stores | **GRN from the Purchase Order**: no receipt is created any more when an order is confirmed / approved or a line quantity changes. *Create GRN* (PO form, Store Keeper / Purchase users, shown while goods are pending) opens a wizard: product, demand, received, pending, quantity (default: all pending; 0 = not arrived). Confirm creates the receipt (REC/26-27/xxxx) for exactly that, quantities filled, ready for the Store Keeper to check (expiry, rejected qty, bill no) and validate. Never more than pending across open GRNs. Validating a short GRN makes no backorder: the balance stays pending on the PO for the next GRN. Also *Create Bill* / *Create Bills* buttons on the PO form and RFQ list (Odoo 19 had only Upload Bill there). Tests: 129 passed (Stores, Supermarket, Masters, Kitchen, Bakery, Sales, POS, Company Scope; tests now receive through GRNs). Live upgraded; PO-20261104-0008 keeps its earlier auto receipt REC/26-27/0014. |
| 2026-11-06 | Supermarket | **Repacking** (Supermarket > Stock > Repacking, `supermarket.repack`): bulk stock packed into smaller packs kept as their own items (5 kg Honey -> 19 x Honey 250 g). Pack item set up on its form (Inventory tab: *Repacked From* + *Bulk per Pack*); choosing the bulk item lists its packs. Post: bulk leaves the Supermarket stock (oldest expiry first, refused if short), optional packing material too, packs come in with batch = entry reference (RP/2026/0001) expiring with the bulk (or sooner by the pack's own shelf life). Cost per pack = (bulk used x bulk cost + packing material) / packs, loss included, shared by bulk held -> the pack's Latest Cost, so its rates follow its margins; batch purchase rate set for Batch Margin. Loss and loss % per entry. *Print Labels*: A4 sheet, one sticker per pack (name, rate, MRP, packed on, best before, batch, barcode). Tests: Supermarket 17, Stores / Bakery / Sales / POS 53 passed. Live upgraded. Client to confirm: items repacked and pack sizes, label printer / sticker size, packing material costed or not. |
| 2026-11-06 | Supermarket | **Rates follow cost + margin** (Today's Rates): *Latest Cost* and the three *Margin %* are typed; *Retail (with GST)*, *Wholesale*, *Shop* are read-only = cost x (1 + margin %) + GST, **rounded to the rupee, capped at the MRP** (margin then shows what is left). Changing the cost reprices all three, a margin only its own rate; Retail changes mark Price Changed for the scales. **Purchase receipts set Latest Cost** (PO rate without GST, item unit) and reprice - Supermarket-counter items only, Restaurant / Food Court rates untouched. First cost on an item keeps its rates and works out the margins from them; a rate set on the item form (or GST changed) recalculates its margin. Latest Cost is now stored (`supermarket_last_cost`, was computed); migration 19.0.1.1.0 kept the old value (batch / last PO / item cost): on live 32 of 1,542 counter items have a cost (Tally item costs), margins derived, no rate changed. Tests: Supermarket 16, Stores / Bakery / Sales / POS 53 passed. |
| 2026-11-06 | Supermarket | **Today's Rates laid out like the old Price List (Advanced)**: Item Name, PLU No, Latest Cost (batch, else last purchase, else cost), GST %, Retail (with GST) + Margin %, **Wholesale** + Margin %, **Shop** + Margin % (stored as fixed prices in price lists *Wholesale* / *Shop*), Price Changed (row yellow until exported); filter *On the Scales* by default. **Scale file folder saved as soon as it is set** on Export to Scale (*Save Folder* button, or making the file), kept on the company and offered on every export until changed there; a folder that does not exist / is not writable is refused. Open: the old screen's PLU No differs from the scale file's PLU (JUICE GRAPES 29 vs 92, KACHIL 30 vs 20) - which one the scale labels use decides the hex question. Live upgraded; Supermarket tests 16 passed. |
| 2026-11-05 | Supermarket | **Export to Scale sends only changed items** (like the old software's PriceChanged column): new field *Price Changed* (`supermarket_scale_changed`, column on Today's Rates) is set when the rate, name, scale code, barcode, GST, unit or 'can be sold' really changes (saving the same rate is no change); the export sends only those and clears them; *All Items* tick sends everything (new / reset scale). Import fix: column 3 of the scale file is the item's barcode, also when it is the PLU number itself - 45 piece items (RICE MAVU 619, CAKE PIECE 205 ...) got that barcode on live. Live upgraded; all items start unmarked (scales hold the old software's rates); dry run (rolled back): TOMATO 42 -> 45 gave a file with one line `54,54,,TOMATO,45.00,1,30,2,0`. Supermarket tests 15 passed. |
| 2026-11-05 | Supermarket | **Scale price file + Total Mart items.** Today the old POS software (Price List (Adv.) > Upload) writes `plu_YYYYMMDD HHMMSS.txt` and the **JHMA** software loads it into the 3 Yes Weigh scales (192.168.0.210-212:33581). Format (CSV, CRLF): PLU, item code, barcode, name, rate with GST, 1 = weight / 2 = piece, 30, 2, GST x 100. **Export to Scale** (button on Supermarket > Items > Today's Rates since 2026-11-05 evening, managers; `supermarket.scale.export`) writes the same file from Odoo: on live 1,130 of 1,134 lines identical to the old file (differences: VAZHAKOOMBU kg vs piece, APPY FIZZ / CHEESE SLICE Food Court rate, BROCOLI capitals; barcode column left empty when no real barcode). **Scale codes:** *Scale Item Code (PLU)* is now the scale's PLU number (TOMATO 54). The scale writes it in its label as a **hex** number (PLU 54 -> label `0000084`): system parameter `santhigiri_supermarket.scale_label_code` = hex (or decimal; then `_supermarket_refresh_scale_barcodes()`), to confirm with ONION (37 -> 0000055) and CARROT (8 -> 0000008) labels. Only items sold by weight get the label barcode; packed goods keep theirs. Counter fix: barcodes starting with 10 (Santhigiri pickles 1086xxx) were read as batch numbers and did nothing; now scanned as the item. **Import on live** (`scripts/import_scale_plu.py`, dry run unless COMMIT=1): 1,134 items with PLU - 1,078 new (127 by weight, 951 by piece, 279 of them without barcode; categories Total Mart / Loose (by Weight) and Packed Goods, counter sections of the same name, GST S (Incl.) taxes), 56 existing linked (Tally vegetables, by name or barcode). 9 Restaurant / Food Court items of the same name (CHAPATHI, SAMOOSA, ...) kept separate. 181 weighed items carry label barcodes (TOMATO `0000084#00000` = the real label). Open: APPY FIZZ 250ML (Odoo 12.80 / scale 20) and CHEESE SLICE 100GM (70 / 100) are one item for Food Court and Total Mart - which rate?; VAZHAKOOMBU unit. Tests: Supermarket 15 (incl. tour: real TOMATO label, pickle 1086040), Stores / Bakery / Sales / POS 53. |
| 2026-11-05 | Supermarket | Product master check: all 1,144 Excel items are already on live (imported 2026-11-02, gaps left blank). The 80 *Raw Materials / Vegetables* were kitchen ingredients only; `santhigiri_supermarket/scripts/setup_vegetable_stall.py` (rerunnable) put all 80 on sale at the Supermarket counter, section Fruits & Vegetables (kitchen use unchanged; not on the Restaurant POS). Still blank, waiting for the client: rate per kg (79 of 80), scale code / PLU (all 80), no GST (fresh produce). Units: 75 kg, 5 Units (VAZHAYILA, CHOLAM, VEG. KIT, Rasakathali Pazham, THAIRU MULAKU). Other gaps in the Excel: resale items 286 without barcode / 414 without MRP / 68 without rate; Total Mart's grocery range seems not to be in this Tally export (Food Services company) - to confirm. |
| 2026-11-05 | Supermarket | **Weighing scale (Yes Weigh label scale, Interweighing Cochin, 30 kg)** connected the label way: staff weigh, type the item code, the scale prints a Code 128 label `0000084#02170` (item code 84 # 2.170 kg; decoded from the real TOMATO label: Rs 42/kg, label Rs 91.00). Odoo now reads that format: barcode rule *Weighing Scale Labels (Yes Weigh)* (`.......#{NNDDD}`, weight, sequence 10) in the Default Nomenclature; *Scale Item Code (PLU)* is the scale's code typed as on the scale (84), kept as 7 digits, and gives the item the barcode `0000084#00000`. Replaces the earlier assumed `21` + 5 digits EAN-13. No cable from scale to Odoo is needed for billing (USB scanner reads the label); Ethernet / USB on the scale only matter for loading items and rates. Odoo bills weight x its own rate: 2.170 x 42 = Rs 91.14 vs Rs 91.00 on the label (scale rounds the line) - rounding rule and rate sync to confirm. Tests on `kitchen_test`: Supermarket 14 passed incl. browser tour scanning the real label string (TOMATO 2.17 kg Rs 91.14, total 586.14); Stores / Bakery / Sales 47 passed. **Upgraded on live `SANTHIGIRI_28OCT`** (no backup, per user); dry run rolled back: TOMATO code 84 at Rs 42 -> label `0000084#02170` = 2.17 kg, Rs 91.14; packed barcodes still read as products. Next: set scale codes on loose items, test real labels at the counter. |
| 2026-11-04 | Theme | Discuss / chat message box showed a second, dark border inside its own focus border: the global keyboard-focus ring (`.o_web_client :focus-visible`) also matched the composer text box. `iza_web_theme/static/src/scss/layout.scss` now leaves the ring off text boxes inside `.o-mail-Composer`; Odoo's own focus border stays. Verified by screenshot on `scope_test`. Live picks it up on restart. |
| 2026-11-04 | POS (BRS 7) | New module **`santhigiri_pos`** (depends `point_of_sale`, `pos_hr`, `santhigiri_masters`; `santhigiri_kitchen` now depends on it). Client chose **reason only** (no manager PIN). At **Payment** the cashier picks a reason for lines with a discount above the counter's limit (setting *Reasons for Discounts*, default 0 = every discount), complimentary items (100%) and changed prices; a changed discount / price needs its reason again. **Refund** asks its reason when it starts. **Cancelling items already sent to the kitchen** asks at Send, at Release table and when an order holding them is deleted, before the kitchen is told. **Control log** `pos.control.log` (Point of Sale > Reporting > Discounts, Refunds & Voids; list / pivot): type, counter, session, order, cashier, item, qty, original / charged price, value given away (with tax), reason, note; discounts / overrides / refunds logged when the order is paid, voids at once. Reasons in Point of Sale > Configuration > Control Reasons (9 starters, per type, "Other" needs a note). **Ask Reference** on payment methods: Card / UPI take the slip / UPI reference before validating (shown on the order's payments and the Payments list). **Customer Account**: Institutional / Ashram customers must be approved; posted + open-session credit + this sale must stay within the credit limit. `scripts/setup_pos_controls.py`: one sales journal per counter. Tests: santhigiri_pos 6 (incl. tour discount reason + Bank reference), kitchen tour for both cancel flows (stable 3/3); all our suites pass on `scope_test` (Stores 52, Kitchen 61, Supermarket 20, Masters 9, Sales 6, Bakery 7, Company Scope 7) and `pos_hr` 28. `pos_restaurant`: 10 of 65 core tours now fail on `scope_test`. Screenshots of 4 (test_01, 05, 08, 15) show our reason popups (core tours change prices, refund, delete orders with sent items - expected); 3 more (07, no_ghost_floor, tip_after_payment) stop at the same Pay / Send steps; 2 partner-list tours show "No customers found" (not related to the popups) and test_devices_synchronization is unexplained - neither checked against a baseline without santhigiri_pos. Live `SANTHIGIRI_28OCT`: installed (backup `backups/SANTHIGIRI_28OCT_before_pos_controls_2026-11-04.dump`), set-up run (Restaurant Sales RESPS, Supermarket Sales SUPPS; Card / UPI ask reference); dry run rolled back: Restaurant session, 2 x TEA at 20% with reason -> discount log Rs 4.80, Card ref SLIP-4411 kept, refund of 1 logged with its reason, void logged, credit over a Rs 100 limit refused, counter bundle loads the new JS. |
| 2026-11-03 | Sales (BRS 6) | New module **`santhigiri_sales`** (depends `santhigiri_masters`, `santhigiri_supermarket`). **Price Basis** on the Sales Order (Sales Price / MRP, BRS 4.4): with MRP each line is priced so the customer pays the item's MRP with GST (price-included tax: MRP as is; tax on top: taken out of the MRP); items without an MRP keep the sales price; switching the basis reprices the lines. **Price lists per customer type**: price list field *For Customer Type*; customers of that type without their own price list get it; such price lists are never Odoo's fallback for other customers. Bulk pricing = Odoo's minimum-quantity rules. **Discount approval** on Odoo's standard line Disc.% (user: use the base discount field): above the limit in Sales settings (*Discount Approval*, default 10%) the order cannot be confirmed until a Sales Manager approves (Request Discount Approval -> To-Do to managers -> Approve Discount); a changed discount needs approval again. `scripts/setup_sales.py` switches on line discounts and price lists (Odoo then gives each company a default price list with no rules). Tests: 4 new; all suites 123 passed on `scope_test` (copy of live with Hospital / College modules). Installed on `SANTHIGIRI_28OCT` (backup `backups/SANTHIGIRI_28OCT_before_sales_2026-11-03.dump`); `setup_sales.py` run on live: line discounts and price lists on, a rule-less "Default" price list per company (Hospital, College, Restaurant), prices unchanged. |
| 2026-11-02 | Purchase (BRS 5.2) | Purchase numbering as per the BRS, **PO only**: every order is `PO-YYYYMMDD-XXXX` from its creation (order date) and keeps that number when confirmed - no separate RFQ number (client, 2026-11-02). The 4-digit count runs on (no daily restart). Replaces the financial-year `PO/DIR/26-27/0001` / `PO/LOC/...`; Direct / Local stays as the Purchase Type field. Upgraded on live, RFQ sequence removed, PO counter starts at 0001. Tests: 114 passed. |
| 2026-11-02 | Purchase (BRS 5) | **Section 5 completed** and upgraded on `SANTHIGIRI_28OCT` (backup `backups/SANTHIGIRI_28OCT_before_brs5_2026-11-02.dump`). **P-03 / P-04**: `santhigiri_stores` depends on Odoo Community `purchase_requisition` (alternative RFQs + Compare Product Lines); the indent's Create Purchase Order wizard has *Also Ask Quotes From* (one alternative RFQ per vendor); **Comparative Statement** PDF on the PO (items x vendors, rate per item unit, lowest highlighted, totals, payment terms, delivery). Indent links follow the vendor chosen: a line cleared by *Choose* or a cancelled alternative hands its allocations to the alternative still ordering the item, so the Indent is not re-opened. **P-07**: 3-way match on vendor bills - billed qty (all bills) vs received, bill rate vs PO rate, tolerances in Stores settings (rate 2 %, qty 0 % by default); exceptions block posting until a Purchase or Accounting Manager approves them with a reason (re-approval if the bill changes). **P-08**: Vendor Performance report (Purchase > Reporting, Stores > Reports): orders, value, price vs market, accepted / rejected / short, on-time %, lead time, payment terms, quality / delivery / service ratings (service set on the vendor). **P-01**: Indent *Reason* (required to submit; filled automatically on shortfall and reordering indents) and *Cost Centre* (analytic account, default from the department) carried to PO lines as an analytic split by quantity. Conflict found with the Hospital module: its PO confirm dropped the alternatives question, so Confirm did nothing on a PO with open alternatives -> fixed in `santhigiri_company_scope`. Tests: 114 on the clean test DB, 118 on the live copy with every module.  |
| 2026-11-02 | Platform | Hospital CSS fixes moved into our repo: `santhigiri_company_scope` now ships `static/src/css/hospital/pharmacy_dashboard.css` and `reception_dashboard.css` (the Hospital's files with the `.card` / `select` / date-input / `.container` / scroll rules limited to `.oh_dashboards`) and swaps them in with asset `replace` directives. The local edits in `hms_19` were reverted, so that repo matches its remote (only `company_wise_menu/controllers/main.py` remains modified, not ours). Verified on live: the backend bundle loads our copies in the same place, no backend-wide `.card` rule left. If the Hospital team changes those two files, copy their change into ours (or they adopt the scoping upstream and we drop the replace). |
| 2026-11-02 | Platform | **Conflict check with the other teams' modules** (Hospital `hms_19`, College `Ashram_santhigiri_18`). Our suites run on a copy of live with every module installed (`scope_test`): 5 failed + 11 errors at first, now **110 passed**; clean test DB 106 passed. Fixed: (1) **POS counters did not open for cashiers** on live: the Hospital's employee fields (doctor, consultancy, RMO, therapist, ...) are private but were fetched with any employee field, so Odoo refused the read when the counter loaded its cashier list -> `santhigiri_company_scope` stops prefetching them (all companies; Hospital screens still read them); (2) **PO Reject failed** on live: Stores and the Hospital both define `purchase.order.action_reject` and the Hospital's (no reason, cancels) won -> Stores methods renamed `action_stores_reject` / `action_stores_revise`, the reason wizard calls them; (3) Supermarket set-up reuses an archived `SMKT` warehouse instead of clashing on the code (the Hospital company holds an archived empty `SMKT` from the 30-10 set-up); (4) tests switch off the Hospital receipt QC / PO approval for the test company (`santhigiri_stores/tests/common.py`). Checked: no module-name or field-name clashes; shared overrides (`button_confirm`, `_compute_required_level`, `res.partner.create`) chain correctly. Git: repo `sathyaodoo/Ashram_vegstall` aligned to `origin/main` (fast-forward, only README differs from the remote placeholder), `.gitignore` added; nothing committed or pushed yet. Our uncommitted edits in `hms_19` (2 CSS files) have no upstream conflict; `Ashram_santhigiri_18` could not be fetched (no credentials). |
| 2026-11-02 | Platform | **`santhigiri_company_scope`** installed on `SANTHIGIRI_28OCT`: company setting *Hide hospital / college fields* (on for Restaurant & Total Mart). While that company is active, the forms leave out what the Hospital (`base_hospital_management`, `santhigiri_hms`) and College (`openeducat_core`, `openeducat_exam`, `academic_asset_management`) modules add: item Vaccine / Medicine / Brand / Pharmacy / Is Procedure; contact Is a Parent / Is a Student / Is Venue; employee Santhigiri Roles; user Children / Multi Departments; company Signature / Institute Detail; PO Requesting Department / Approval Status / Approve / Reject; transfer QC buttons / QC tab / Academic Consumable. Behaviour fixed for that company: receipts no longer blocked by the Hospital QC (`santhigiri_hms` required QC on every incoming receipt in every company) and POs not routed through the Hospital approval levels (searched without company). Hospital / College modules untouched; menus per company stay with `company_wise_menu`. Tests: 3 passed on a copy of live (`scope_test`). Noted: Enterprise modules `account_accountant`, `account_reports`, `accountant` are installed in this database (not by us). |
| 2026-11-02 | Master Data | **Real product master imported** on `SANTHIGIRI_28OCT` (company 3) from `~/Documents/santhigiri/Product_Master_Raw_and_Finished.xlsx` with `santhigiri_masters/scripts/import_product_master.py`. First the test data was removed (clean slate, backup `/home/fisel/odoo19/backups/SANTHIGIRI_28OCT_before_product_master_2026-11-02.dump`): the 47 sample items, 15 recipes and all company-3 test transactions (POS orders / sessions, kitchen tickets, cooking, MOs, transfers, stock, batches, POs, indents, requisitions, POS accounting entries); staff, counters, locations, taxes and settings kept. Imported 1,144 items: 311 raw materials (295 marked Kitchen raw materials), 401 Made-to-Order dishes (Prepared Food, Juices -> Juice Counter; not stocked, SAC 996331), 432 resale items (Bakery, Ice Creams, Soft Drinks, Other Resale -> Supermarket counter; Ice Creams + Soft Drinks also Restaurant; Food Court -> Restaurant). Prices stored **with GST included** (Tally rate x (1 + GST), e.g. 19.05 -> 20.00) on the `X% GST S (Incl.)` taxes (28% / 40% created), purchase GST on raw and resale items; categories Raw Materials / ... and Finished Products / ... (Average cost); 393 barcodes (file + Supermarket in-store); MRP on 66 items. Opening stock Rs 4.66 lakh: 86 items Main Store, 27 Supermarket, 1 Ready Food. Old sample sections / categories removed. 170 issues for the client in `~/Documents/santhigiri/Product_Import_Issues.xlsx`: 87 no selling rate, 65 no GST rate, 10 price above MRP, 7 cess 12% not applied (accounting step), 1 second barcode. |
| 2026-11-02 | Master Data | **`santhigiri_masters`** (BRS 4) built and installed on `SANTHIGIRI_28OCT`: vendor category, delivery schedule, Approved / Blocked (reason, Purchase Manager; blocked vendors refused on RFQ / PO), quality rating (accepted vs rejected at receipt) and delivery rating (on-time rate), Price History and Rejection History (rejected / short) smart buttons; customer type (walk-in / registered / institutional / staff / Ashram department), institutional and Ashram customers approved by a Sales Manager before a Sales Order; credit limit over-run needs Sales Manager credit approval (re-approval if the order grows); last purchase price / date / vendor on items and the vendor's price kept at the last price paid (next RFQ pre-filled); storage condition; duplicate GSTIN / internal reference refused, duplicate name / phone warned; change history on key item and contact fields. Supermarket MRP check now compares the price **with GST**. Tests: masters 8, all custom suites pass; Odoo purchase post-install failures identical to the baseline without the module. |
| 2026-11-02 | Dining / Juice | Client decisions: no separate Juice POS (juices billed on the Restaurant POS, prepared at the Juice Counter display); Dining payment methods final as Cash, Card, UPI, Customer Account. Tracker updated (Juice ~80%, Q7 decided for Dining). |
| 2026-11-02 | Supermarket | Price control and promotions (BRS 10.5). The counter now uses PIN login (`pos_hr`) with **Restrict Price Modifications to Managers**: cashiers (basic) cannot change a price; a manager's PIN overrides. Setting a cashier to minimal access also blocks discounts and refunds. **MRP** field on items (item form + Today's Rates): the selling rate can never be above it (0 = no MRP). **Promotions** (Items > Promotions) use Odoo Community's Discount & Loyalty for POS (`pos_loyalty`, now a dependency): promotions, buy X get Y, discount codes and loyalty cards, created for the Supermarket counter only. Sample cashiers on live (`scripts/setup_supermarket_cashiers.py`): Supermarket Cashier 1 / 2 (PIN 5555 / 6666, basic), Administrator manager (9999). The counter browser test now logs in as a cashier and checks that the Price button is disabled. |
| 2026-11-02 | Stores / Supermarket | **Stock Count** (BRS 10.5 cycle count and variance), `stores.stock.count` CNT/26-27/0001, in Stores > Stock (replaces the plain "Physical Count" menu) and Supermarket > Stock. A full count of a location, or a cycle count of some categories / items. Load Count Sheet (system quantity per shelf and batch) → print a blind count sheet (PDF) → enter Counted Qty (tick Counted for zero; items not on the sheet can be added) → each difference needs a reason → Submit → Approve (Stores Manager; Supermarket Manager for the Supermarket) / Reject / Recount. On approval the stock is corrected **by the difference** (inventory-adjustment moves tagged with the count), so sales made while the count waits are not lost twice. Shortage / excess / net value at cost. Reports > Count Variance (pivot / list by location, item, category, reason, month). |
| 2026-11-02 | Supermarket | **Profitability** report (BRS 10.5), Reports > Profitability (managers): counter sales without tax, cost of sales (Odoo's POS line cost; the item's current cost while the session is still open), gross margin, wastage (scraps from the Supermarket, damage included), count variance (approved counts), **net profit**. Pivot / graph / list by category, section, item, day or month. Live dry run (rolled back): count of 14 lines, 1 ghee short = -Rs 340 shown at once as count variance. Tests: 179 passed (Stores 41, Supermarket 20, Kitchen 60, Bakery 7, `pos_restaurant` 65 incl. tours, `pos_hr` 28); `pos_loyalty`'s own 92 tests pass too. Upgraded on `SANTHIGIRI_28OCT` (installs `pos_loyalty`). |
| 2026-10-28 | Platform | POS "Choose your store" cards squashed to ~167px. Cause: `base_hospital_management` CSS loaded in the whole backend with unscoped `.card { width: 42% }` (pharmacy), `.container`, `select`, `textarea`, `[type=…]`, `html .o_web_client { overflow }` (reception). Scoped those selectors to `.oh_dashboards` (hospital dashboards), removed stray HTML pasted into `reception_dashboard.css`. Originals backed up in the session scratchpad. Verified in headless Chrome: card fills its column (397px). |
| 2026-10-28 | Stores | Stock Dashboard filter row misaligned (From / To 48px vs 34px). Cause: `base_hospital_management/static/src/css/reception_dashboard.css` styled **every** `input[type=date]` / `input[type=tel]` in the backend (`min-height: 3rem; margin-bottom: 10px`). Scoped those two selectors to `.oh_dashboards` (the hospital dashboards). Verified in headless Chrome against the real CSS bundle: all filters 34px on one row. |
| 2026-10-28 | Stores | New company **Santhigiri Restaurant & Total Mart** (id 3, `SANTHIGIRI_28OCT`) set up for Stores: warehouse `SRTM`, Main Store `SRTM/Stock`, Departments → Kitchen / Juice / Bakery / Dining, Store Issues + Department Returns op types, own document sequences (MR / IND / PO / REC restart per company). Smoke test (rolled back): MR/26-27/0001 → approve → IND/26-27/0001 in company 3. Open: Hospital (company 1) still holds the module's original department locations; restrict Stores app to company 3?; assign users to company 3. |
| 2026-10-28 | Platform | Server now runs from the venv `/home/fisel/odoo19/python/odoo19_venv` (packages in `~/.local` are not visible there). 500 on every page: venv had the wrong `barcode` package (NGS tool, 1.0.4) → replaced with `python-barcode`; also installed `pypdf`, `decorator`, `pydot`, `pdfminer.six`, `rl-renderPM` into the venv. Login verified (200) on both DBs. |
| 2026-10-28 | Platform | Kanban crash ("reading 'type'") on Contacts: `base_hospital_management`, `santhigiri_hms`, `company_wise_menu` were installed but not on the addons path. Added `/home/fisel/odoo19/hms_19` as the **last** addons path entry (so the duplicate Enterprise copies in `Ashram_santhigiri_18` keep priority) and installed `python-barcode`. Both 28OCT / OCT28 DBs load cleanly; all 110 kanban views verified. |
| 2026-10-29 | Kitchen | `santhigiri_kitchen` built & installed on `SANTHIGIRI_28OCT` (+ `mrp`): kitchen items, versioned recipes, Cooking Board / Cooking Entry via MO, Ready Food, variance & AVCO cost. Sample data loaded for company 3. E2E (rolled back): MR → issue → cook Sambar 10 L (₹27.89/L) → cook Sambar Rice 39 plates (₹10.44/plate) → Ready Food. Tests: 11 passed; Stores 16 passed. |
| 2026-10-29 | Kitchen | Item lists (Raw / Semi / Dishes) now show **In Kitchen** (Kitchen + Juice departments) and **Ready Food** instead of the warehouse-wide On Hand; Main Store stock no longer shown there. Tests: 12 passed. |
| 2026-10-29 | Kitchen | Item lists hide columns that do not apply: Raw Materials hide Preparation / Prepared At / Ready Food; Semi-finished hide Preparation / Ready Food. |
| 2026-10-29 | Kitchen | Tea removed from restaurant scope: sample Tea dish, its recipe and Tea Powder archived on `SANTHIGIRI_28OCT` (no sales or cooking used them; 3 kg sample stock counted out) and dropped from `load_sample_data.py`. Milk and Sugar kept. |
| 2026-10-29 | Kitchen | Material Requisition item picker no longer offers kitchen-cooked items (semi-finished, dishes); submitting one is blocked ("cooked in the kitchen, not issued by the Stores"). Purchase Indent already excluded them (not purchasable). Tests: kitchen 13 passed, Stores 16 passed. |
| 2026-10-29 | Kitchen | Made to Order dishes no longer "Track Inventory"; their recipes became Kits (Masala Dosa, Plain Dosa, Orange Juice on `SANTHIGIRI_28OCT`). Enforced on save: changing Preparation switches tracking and recipe type. Verified a dosa sale consumes its sambar from the Kitchen. Tests: kitchen 16 passed, Stores 16 passed. |
| 2026-10-29 | Stores | Indent "Waiting for approval by" banner showed the technical id (`stores.indent.approval,1`); approval steps now display the approver group (e.g. "Purchase Officer"). Tests: Stores 16 passed. |
| 2026-10-29 | Stores | Vendor pickers (Create Purchase Order from Indent, Purchase Order form) list only vendors (supplier rank > 0), not patients or other contacts. Tests: Stores 16 passed. |
| 2026-10-29 | Theme | Read-only radio/checkbox choices (e.g. Meal Session on a cooked entry) showed an empty ring: the theme's disabled-input grey covered the checked fill. Checked choices now keep the blue fill at full strength (`iza_web_theme` form/fields.scss); verified in headless Chrome against the dark bundle. |
| 2026-10-29 | Kitchen | Test & user guide written: "Stores to Kitchen: User Guide & Test Cases" (menu guide, ST-01..10, KT-01..12, NG-01..12, dev run results, sign-off). Saved to ~/Documents/santhigiri (.docx) and as a Claude doc. |
| 2026-10-30 | Dining | QR scan gave "No database is selected": the server hosts several databases and phones have no session. Run the server with `--db-filter=^SANTHIGIRI_28OCT$` (one database per server / domain, as in production); verified the QR link opens the menu on a filtered server. |
| 2026-10-30 | Dining | Live floors: Odoo's sample "Patio" (tables 101–112) renamed **AC Hall** (second dining hall, numbers kept so they never clash with Main Floor 1–12, renamed **Non-AC Hall**); unused floor "Santhigiri Restaurant & Total Mart" archived. |
| 2026-10-30 | Kitchen | End-of-day close built: `kitchen.day.close` + lines, Kitchen Wastage / Ashram Consumption virtual locations, Leftover Report; 10 new tests (kitchen suite 43 passed); upgraded on SANTHIGIRI_28OCT, dry run on live data OK (rolled back). |
| 2026-10-30 | Dining | Waiter PIN login: `santhigiri_kitchen` depends on `pos_hr`; sample staff created on SANTHIGIRI_28OCT with temporary PINs (Waiter 1–3: 1111/2222/3333, Cashier 1: 4444, Administrator: 9999); PIN login on the Restaurant POS. Kitchen suite 44 passed. |
| 2026-10-30 | Stores | `TestItemLedgerUi` fixed: the test's ready check returned the row element, but Odoo only accepts exactly `true` (now `!!document.querySelector(...)`); it now logs in as a Store Keeper instead of admin (admin gets onboarding tours on a non-demo DB). Dashboard itself was fine. Stores + Kitchen: 60 tests passed. |
| 2026-10-30 | Dining | Bill split: kitchen ticket lines now record the bill they count for; the POS reports dishes moved by Split / table merge / unmerge (`kitchen_lines_moved`). Without it a split bill re-sent its dishes (test proved: 2 dosa + meals cooked again). Tour tests now run without Odoo's fake 127.0.0.1 kitchen printer (a failed print left orders marked unsent in tests only; live POS has no printer). pos_restaurant + kitchen: 106 passed. Upgraded on SANTHIGIRI_28OCT. |
| 2026-10-30 | Plan | Order agreed: supermarket (Total Mart) before accounting. BRS outlets: Retail Shop (POS 4), Vegetable Stall (POS 3), Bakery (POS 2), all in company 3. Proposed order: Retail Shop -> Vegetable Stall -> Bakery -> Accounting last. Scale: direct scale-to-POS needs the Enterprise IoT app -> Community route = label-printing scale with weight/price barcodes (to confirm the scale model). |
| 2026-10-30 | Stores / Kitchen | Expiry dates on raw materials (user chose raw only; cooked food stays with the day close): `santhigiri_stores` depends on `product_expiry`; receipts name a batch after the receipt when none is typed and date it receipt + shelf life; issues and cooking take the nearest expiry first (FEFO on the raw categories), expired batches are never issued / cooked / counted on the POS, with a clear error; Stores > Reports > Expiry Dates (expired, 3 / 7 / 15 days). Live: 17 raw items tracked, stock moved to an OPENING batch per item dated today + sample shelf life (`scripts/setup_raw_material_expiry.py`; shelf lives to confirm with client). Stores + Kitchen: 70 tests passed. |
| 2026-10-30 | Stores | Receipt lines show an editable **Expiry Date** for expiry-tracked items: proposed as receipt date + shelf life, or typed from the pack; the batch expires at the end of that day. One item in two batches: split the line's details, each batch keeps its own date. Live OPENING batches moved to end of day, with their removal / alert dates (Odoo does not shift those when the expiry is written from code). Stores + Kitchen: 71 tests passed. |
| 2026-10-30 | Stores | Expiry date is required on receipt lines of expiry-tracked items and follows the batch everywhere: issues, department returns and transfers show **Batch (Expiry)** per line; Return to Store now picks batches (it used to fill quantities without one, which would fail for tracked items) and may return expired batches for write-off / vendor return. Test follows one typed date receipt -> Kitchen -> back to store. Stores + Kitchen: 73 passed. Upgraded on SANTHIGIRI_28OCT. |
| 2026-10-30 | Theme | Pale grey text across the backend (Stock Dashboard, read-only form labels, dropdown paths, status steps, placeholders): `iza_web_colors` light tokens one shade darker - text-muted neutral-500 -> 600 (#98A2B3 ~2.5:1 -> #667085 ~4.8:1 on white), text-secondary 600 -> 700; dark mode unchanged. `iza_web_theme`: read-only / empty form labels no longer also faded to 66% by Odoo. Dashboard zero-count chips less faded. |
| 2026-10-30 | Supermarket | Step 1: new module `santhigiri_supermarket` (Community). Flow from client sketch: PO -> Main Store or Supermarket warehouse (SMKT, PO Deliver To) -> requisition from Main Store -> one counter (POS) -> stock out. SMKT/Stock is a Stores department (dept SMK, FEFO). Counter: own cash + Card / UPI, own sections, batches sold nearest expiry without prompting (POS operation type with no lot prompts), expired never sold. Weighed items: Scale Item Code (PLU) -> barcode 21+PLU+00000; scale labels 21+PLU+grams read by Odoo's Weight Barcodes rule (client chose label-printing scale, weight in barcode). Sample: 12 items (10 packed, in-store barcodes 20..., MRP incl. 5/12/18% GST; Carrot 00011, Banana 00012 per kg, no GST), opening batches incl. Ghee expiring in 5 days and an expired Biscuits batch. Install hook first also set up the Hospital company: hook removed (set-up by menu/script only), Hospital counter/cash deleted, its SMKT warehouse archived. Tests: 139 passed (Stores, Kitchen, Supermarket incl. on-screen scan-and-pay, pos_restaurant). |
| 2026-10-31 | Stores / Supermarket | Step 2 retail stock control (in `santhigiri_stores`, covers Supermarket and Kitchen): expiry alerts as To-Dos at 15 / 7 / 3 days and on the expiry day (thresholds and recipients in Stores > Settings; empty = Store Keepers), run by the daily stock scheduler, each threshold once, late batches get only the nearest; Odoo's single 'Alert Date Reached' kept for batches outside Stores locations. Days Left on Expiry Dates. New reports: Slow / Non-Moving Stock (last sold to a customer, days since, status 30 / 90 days / never, value locked) and Batch Audit (received / sold / used / written off / returned / on hand / variance per batch, by month received). Live: alert recipient = Administrator (no Store Keeper users yet); dry run: 35 slow-moving rows, 32 batches, 0 variance, 10 batches due an alert. Tests: 83 passed. |
| 2026-10-31 | Supermarket | Supermarket is now its own **app** (orange cart icon) so staff are not sent through Stores / Point of Sale: Counter (open register, sales), Purchase Orders (Deliver To pre-set), Stock (on hand, request from Main Store, transfers in, receipts, wastage), Items, Reports (Expiry Dates, Slow / Non-Moving, Batch Audit, Sales Analysis), Configuration (counter, sections, expiry alerts, set up). Roles Supermarket User (counter staff: POS user + requests) / Manager (+ Store Keeper, Purchase Officer, POS manager); record rules let staff see the Supermarket's requests without being Stores department users; locations flagged `is_supermarket`. Stores reports take an optional location filter. 'Set Up Supermarket' moved from Stores > Configuration into the app. Tests: Supermarket + Stores 34 passed; every app menu opened on live. |
| 2026-10-31 | Theme | List view totals row stopped mid-row (e.g. Indents: grey band ended after Estimated Value). Cause: Odoo only renders footer cells up to the last column with a sum; its footer is transparent so it never shows, but `iza_web_theme` colours the footer. Fix: template extension `iza_web_theme/static/src/views/list/list_renderer.xml` adds one empty cell spanning the remaining columns (Odoo's own `getGroupPagerCellColspan`). Verified by screenshot on a temporary server; the live server picks it up on restart. |
| 2026-10-31 | Stores / Supermarket | Damage handling (BRS 10.4 / 11.4): `stores.damage` (DMG/26-27/0001) - Reported (anyone in the location) -> Assessed (Store Keeper picks a route per line) -> Approved / Rejected (Stores Manager; Supermarket Manager for Supermarket damage) -> Done. Routes: Scrap (stock.scrap with the reason as scrap tag = loss), Return to Vendor (outgoing transfer to the supplier location, vendor from the batch's receipt), Send to Production (internal transfer to Kitchen / Bakery, cost moves with it); the exact damaged batch moves (expired allowed). Damage Analysis (pivot/list) by route, reason, location, item, month with value. In Stores > Stock / Reports and in the Supermarket app (staff can report, rules by location). Tests: 88 passed; live dry run (rolled back) sent a Coconut Oil batch to Departments/Kitchen. |
| 2026-10-31 | Supermarket | Fresh-produce batch costing (BRS 11.3 / 11.5): each batch locks its purchase date and rate at receipt (PO price in stock unit, else move / standard cost; opening batches backfilled - 32 on live); selling-rate changes logged in Rate History (who, when, old -> new); Items > Today's Rates edits all Supermarket rates in one list beside the latest batch cost (red when cost > rate); Reports > Batch Margin per batch: purchase rate, sold, avg selling rate (from the POS bills), margin / unit, margin, days held, on hand, margin at today's rate. BRS example tested (Rs 10 -> Rs 40, Rs 30/kg, 2 days). Tests: 89 passed. |
| 2026-10-31 | Bakery | New module `santhigiri_bakery` (own app, loaf icon). User chose: made in-house, sold only at the Supermarket counter, bulk orders later. Bakery Items (`kitchen_item_type` 'bakery') with versioned recipes approved by the Bakery Manager; Baking Entries reuse the Kitchen's Cooking Entry (yield, variance, AVCO cost) on the Bakery department (now a preparation dept, FEFO) - each baking gives a batch named after the entry, expiring after the item's shelf life (Kitchen got two hooks: `_kitchen_can_approve`, `_kitchen_before_done`). Send to Supermarket wizard: unexpired stock, oldest batch first, one validated transfer to SMKT. Bakery items cannot be requisitioned. Roles Baker / Bakery Manager; bakers see Bakery baking and requests only (Kitchen users still see all). Samples: Maida / Butter / Yeast + 4 items (Bread 3 d, Veg Puff 1 d, Cookies 30 d, Plum Cake 15 d) with approved recipes, section 'Bakery' on the Supermarket counter. Live dry run: baked 20 loaves (Rs 15.58 each) and sent them to SMKT. Tests: 152 passed (Stores, Kitchen, Supermarket, Bakery, pos_restaurant). |
| 2026-10-31 | Supermarket / Bakery | Barcode generation: items sold at the Supermarket counter or baked for it get an in-store EAN-13 automatically when created without one (20 + running number from sequence `supermarket.instore.barcode`, starting at 1000, checked unique; scale items keep 21+PLU); **Generate Barcode** button on the item form and Action > Generate Barcodes on lists for existing items. Shelf / price labels: Odoo's standard Print Labels. Bakery: **Print Labels** on a finished baking entry (report `santhigiri_bakery.report_bakery_labels`): one label per item baked - name, MRP incl. taxes, barcode, baked date, use-by, batch; 3 across on A4. Tests: Supermarket + Bakery 16 passed; label PDF checked on live (rolled back). |
| 2026-10-29 | Dining | "Get QR Codes" replaced on the kitchen POS: it sent the table list + QR zip to odoo.com (rate-limit page "Keep calm and browse slowly"). Now prints report `santhigiri_kitchen.report_table_qr` (floor, table, QR, URL; 4 per A4). Kitchen tests 33 passed. |
| 2026-10-29 | Dining / Kitchen | Table QR ordering: Restaurant POS set to QR menu + ordering, table service, pay after the meal (QR presets Dine In / Takeout). QR orders go straight to the station displays (controller override of `/pos-self-order/process-order`), are marked sent so the waiter POS does not resend, alert the waiter (bell), and are refused when a dish is short; QR menu shows Sold out. Waiter Send now works out what to send on the server from the saved order vs tickets sent (no double sends between waiter and QR). Depends on `pos_self_order`. Tests: 206 passed (kitchen 40 incl. QR browser tour, `pos_restaurant` 60, `pos_self_order` 150). Note: web.base.url is localhost - open Odoo as admin via the network address before printing QR codes. |
| 2026-10-29 | Kitchen / Accounting | Restaurant GST: created tax "5% GST S (Incl.)" (CGST 2.5% + SGST 2.5% Incl., accounts 112330 / 112320, GST tags) for company 3 and set it with SAC 996331 on all dishes; Rs 80 plate = 76.20 + 1.90 + 1.90. Script `scripts/setup_restaurant_gst.py` (safe to rerun). ABHAYARISHTAM (2 products, no company) assigned to the Hospital. Hospital's Kitchen / Juice / Ready Food locations: kitchen role removed (locations kept). Open: company GSTIN missing. |
| 2026-10-29 | Kitchen / POS | Display fixes: dish name without code, same dish+note merged on one row, quantity and Serve tag no longer wrap/cut, larger buttons and counters. Plate / Glass / Bowl units set to "Group Products in POS" (repeated taps were creating separate 1-qty lines). Kitchen tests all pass. |
| 2026-10-29 | Kitchen / POS | POS milestone 2: Kitchen and Juice Counter displays. The restaurant POS "Send" button (shown without a printer on a kitchen POS) creates `kitchen.ticket`s per station; batch dishes appear as Serve items; cancellations struck through; New → Preparing → Ready with Recall; Ready sends a sticky alert + bell to the POS. Menus Kitchen ▸ Displays ▸ Kitchen Display / Juice Counter Display / Kitchen Tickets. Dishes need a POS category to be sendable. Tests: kitchen all passed incl. 2 new browser tours (send, display); `pos_restaurant` 60 tests passed. Upgraded on `SANTHIGIRI_28OCT`. |
| 2026-10-29 | Kitchen / POS | POS milestone 1: Restaurant POS (company 3) linked to the kitchen: sales post on new operation type **Restaurant Orders** from Ready Food; Made to Order Kit ingredients leave the dish's station (Kitchen / Juice); Kit lookup uses the approved recipe version in force. POS cards show dishes left / Sold out (stock minus open table orders) and block sold-out dishes. Menu sections Meals / Tiffin / Juice. Tests: kitchen 27 passed incl. a POS browser tour; `pos_restaurant` sync tours still pass. Installed `websocket-client` in the venv for browser tests. Note: Stores UI test `TestItemLedgerUi` had always been skipped (no websocket-client) and now fails in the test DB - to investigate. UPI added after Restaurant/00001 was closed (payments now Card, Customer Account, Cash, UPI). |
| 2026-10-28 | Helpdesk | `dev_all_in_one_helpdesk` dashboard (in `Ashram_santhigiri_18`) now takes its colors from the `iza_web_colors` theme tokens (page, header tiles, tables, stat boxes, chart labels / grid), so it follows light and dark mode. |
| 2026-10-28 | Platform | Odoo source updated to latest `19.0` (`76c419dbd`, previous `dc0755503`; old local edits kept in `git stash`). Installed missing Python libs (`cbor2`, `asn1crypto`, `pdfminer.six`, `openpyxl`, `rl-renderPM`) to `~/.local`. `iza_web_chatter` chatter template updated for the new core (pop-out attachment button is now `showsAttachmentPopout`; post check is `canPostMessage`). |
| 2026-10-28 | Helpdesk | Status and stage now stay in sync both ways: the backend status buttons move the stage, and dragging a ticket to another stage sets its status. The portal list and ticket page show the exact status (e.g. "Clarification Required") instead of the stage. Tests: 5 passed. |
| 2026-10-26 | SASV | `sasv_crm_sales` Milestone 1 built and installed on `SANTHIGIRI_OCT23` (lead → 6-level approval → active customer). Tests: 8 passed. |
| 2026-10-26 | SASV | Lead ↔ Contacts two-way sync: Party Data editable from New Lead, typing on the lead creates/updates the contact, contact edits show on the lead. Tests: 10 passed. |
| 2026-10-26 | Stores | Fixed "Missing required value Quantity" in Create Purchase Order wizard (unticked lines / RFQ header were readonly and not saved by the client → `force_save`). New Form-based test. Tests: 15 passed. |
| 2026-10-26 | Stores | Stock Ageing changed to an on-screen list / pivot that opens straight from the menu; PDF and filter pop-up removed. Tests: 14 passed. |
| 2026-10-26 | Stores | Added Stock Ageing report (wizard + list/pivot + PDF, product form smart button, item list action). Tests: 14 passed, UI test skipped. |
| 2026-10-26 | Project | Created this README / tracker from the Phase 1 requirements. |
| 2026-10-23 | Stores | `santhigiri_stores` v19.0.1.0.0 built: requisition, indent + approval matrix, PO merge, receipts, issues, returns, reorder → indent, FY numbering, Stock Register, Item Ledger, tests. Next: test run + UAT. |
