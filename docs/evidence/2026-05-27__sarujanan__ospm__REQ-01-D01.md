---
date: 2026-05-27
developer: sarujanan
project: LEDs One Stock Dashboard
project_code: ledsone-stock
phase: Phase 2 — Fix & Stabilise
requirement_id: REQ-01
deliverable_id: D01
status: COMPLETE
evidence_location: /opt/openclaw/stock_level/scripts/
blos_keys_used:
  - STOCK.VELOCITY.WATERFALL
  - STOCK.STATUS.TIERS
  - STOCK.PH.MAPPING
  - STOCK.CRON.SCHEDULE
hardcoded_thresholds: YES
  - CRITICAL threshold: 7 days
  - LOW threshold: 21 days
  - HEALTHY threshold: 22-90 days
  - OVERSTOCKED threshold: >90 days
  - Velocity minimum sample: 7 units before window is trusted
three_am_standard: PASS
llm_queryable: YES
company_knowledge_candidate: YES
domain: marketplace, inventory, stock monitoring
---

# FIX-01-D01 — Stock Dashboard Database Connection Fix + System Migration

## 1. SYSTEM STATE

### Before Fix
- dashboard_server.py running from /opt/dashboard_server.py (old path)
- Total SKUs showing: 42,505 (incorrect — inflated by wrong data source)
- Platforms showing: amazon, ebay, shopify mixed (wrong — should be single source)
- PH holder mapping: loaded from Excel file (unreliable, file not found errors)
- Stock data source: order_management.inv_final_stock (wrong table)
- Order item columns: oii_itm_real_sku, oii_itm_real_qty (columns do not exist)
- System cron: empty (not used)
- OpenClaw cron: error status (wrong path in message)
- Config location: /etc/openclaw/stock_dashboard.yaml

### After Fix
- dashboard_server.py running from /opt/openclaw/stock_level/scripts/dashboard_server.py
- Total SKUs showing: 3,588 (correct — matches leader dashboard)
- Platform: amazon only per listing source
- PH holder mapping: loaded from MySQL ph_cate_products table (reliable)
- Stock data source: centralizer.location_wise_inv_stock (correct table)
- Order item columns: oii_item_sku, oii_item_quantity (correct columns)
- System cron: empty — confirmed not used
- OpenClaw cron: dc75e7ef — every 20 min, slack:C0AV1DS5TR8 delivery
- Config location: /opt/openclaw/stock_level/config/stock_dashboard.yaml

---

## 2. WHAT CHANGED TODAY

### File Migration
All project files moved from scattered locations into clean single project folder.

| File | Old Location | New Location |
|---|---|---|
| dashboard_server.py | /opt/dashboard_server.py | /opt/openclaw/stock_level/scripts/ |
| db_sync.py | /opt/db_sync.py | /opt/openclaw/stock_level/scripts/ |
| stock_dashboard_writer.py | /opt/openclaw/skills/stock-dashboard/scripts/ | /opt/openclaw/stock_level/scripts/ |
| stock_dashboard.yaml | /etc/openclaw/ | /opt/openclaw/stock_level/config/ |
| PH ID For 2026.xlsx | /etc/openclaw/ | /opt/openclaw/stock_level/config/ |
| google_service_account.json | /etc/openclaw/ | /opt/openclaw/stock_level/config/ |

### Code Fixes Applied

**db_sync.py — 3 fixes**

Fix 1 — Wrong stock table.
Was: SELECT sku, warehouse, stock FROM order_management.inv_final_stock
Now: SELECT sku, location, stock FROM centralizer.location_wise_inv_stock
Reason: inv_final_stock contains all raw SKU records (297,499 rows) causing inflation.
location_wise_inv_stock contains the correct aggregated stock per location.

Fix 2 — Wrong column names in order_item_info.
Was: oii_itm_real_sku, oii_itm_real_qty
Now: oii_item_sku, oii_item_quantity
Reason: Columns oii_itm_real_sku and oii_itm_real_qty do not exist in the MySQL table.
The correct columns confirmed from leader's working code.

Fix 3 — PH mapping source changed.
Was: Load from Excel file (PH_ID_2026.xlsx) — file not found errors, silent failures
Now: Query MySQL ph_cate_products joined to ph_categories, user, ebay_products
Reason: Excel file is a manual export and can be out of date or missing.
MySQL table is always current and consistent.

**dashboard_server.py — 3 fixes**

Fix 1 — Direct MySQL connection added.
Was: Read from PostgreSQL only (after db_sync.py runs)
Now: Connects directly to MySQL for live data (same approach as leader's code)
Reason: Removes dependency on PostgreSQL sync cycle for web dashboard accuracy.

Fix 2 — SKU inflation from product info join.
Was: Joined ebay_products UNION shopify_products — created duplicate SKU rows
Now: Uses only ebay_products with GROUP BY mapped_sku
Reason: One SKU can have multiple listings across platforms. Union without dedup multiplies rows.

Fix 3 — UNASSIGNED holders included.
Was: Showed all SKUs including those with no holder assigned
Now: Skips SKUs where holder = UNASSIGNED
Reason: Leader dashboard behaviour — only show managed inventory.

**stock_dashboard_writer.py — 2 fixes**

Fix 1 — SQL query updated to use location_wise_inv_stock and ph_mapping table.

Fix 2 — WHERE clause added to filter only SKUs with listing and assigned holder.

### systemd Service Fix
ExecStart changed from /opt/dashboard_server.py to /opt/openclaw/stock_level/scripts/dashboard_server.py
Environment variable DASHBOARD_CONFIG updated from /etc/openclaw/ to /opt/openclaw/stock_level/config/

### OpenClaw Cron Fix
Old cron (aad690bc) removed — was pointing to wrong run_dashboard.sh path, error status.
New cron (dc75e7ef) created with correct command and Slack delivery.

Correct openclaw cron add syntax discovered:
  --channel slack (not slack:CHANNEL_ID)
  --to C0AV1DS5TR8 (channel ID goes here separately)

---

## 3. POSTGRESQL / DATABASE FINDING

### Critical Table Mapping Discovery

| Purpose | Wrong Table Used | Correct Table |
|---|---|---|
| Stock levels | order_management.inv_final_stock | centralizer.location_wise_inv_stock |
| Order items | oii_itm_real_sku column | oii_item_sku column |
| PH mapping | Excel file | order_management.ph_cate_products |

### PostgreSQL DB Name
Config was pointing to dbname: openclaw
Correct name is: stock_level
Both confirmed to exist. stock_level is the correct target for this project.

### Row Count Before vs After Fix

| Table | Before (wrong source) | After (correct source) |
|---|---|---|
| Stock records | 297,499 rows | correct via location_wise_inv_stock |
| SKUs on dashboard | 42,505 | ~3,588 |
| Holders shown | many UNASSIGNED | named holders only |

---

## 4. GAP FOUND

GAP-01: Excel PH mapping file had wrong filename.
Config expected: PH_ID_2026.xlsx
Actual file on disk: PH ID For 2026.xlsx (spaces in name)
Fix: Copy with correct name. Long term: remove Excel dependency, use MySQL exclusively.

GAP-02: db_sync.py log path was pointing to /var/log/openclaw/ which may not exist.
Fix: Updated to /opt/openclaw/stock_level/logs/ which is inside the project folder.

GAP-03: OpenClaw cron --channel parameter does not accept channel ID directly.
channel must be the platform name only (slack).
channel ID goes into --to parameter separately.
This caused multiple failed cron creation attempts.

GAP-04: SOUL.md and SKILL.md still referenced old table names (inv_final_stock, openclaw db).
These need to be updated to reflect stock_level db and new table structure.

---

## 5. VALIDATION RULE ADDED OR CHANGED

### Velocity Waterfall Rule (unchanged — confirmed correct)
Priority 1: Use 7-day sales if sold_7d >= 7 units → avg = sold_7d / 7
Priority 2: Use 14-day sales if sold_14d >= 7 units → avg = sold_14d / 14
Priority 3: Use 30-day sales if sold_30d >= 7 units → avg = sold_30d / 30
Fallback: avg = 0.0 → status = NO DATA

Minimum threshold of 7 units before a window is trusted prevents distortion from
single-sale days being treated as representative velocity.

### Status Classification Rule (unchanged — confirmed correct)
CRITICAL:    days_remaining <= 7
LOW:         days_remaining 8-21
HEALTHY:     days_remaining 22-90
OVERSTOCKED: days_remaining > 90
NO DATA:     avg_per_day == 0 (no qualifying sales in any window)

### Holder Name Normalisation Rules
These mappings must be maintained consistently across all files:
  Tharsika(Jaffna) → Tharsika
  Tharsiga(Nell)   → Tharshika - Nelliady
  Thuwaraga        → Thuwaraha
  Illakkiya        → Ilakkiya

---

## 6. FAILURE MODE OR EDGE CASE

FAILURE-01: Using inv_final_stock instead of location_wise_inv_stock.
inv_final_stock has 297,499 rows — one row per SKU per warehouse.
Without SUM + GROUP BY per warehouse, stock counts are multiplied by warehouse count.
Result: SKU count inflated from ~3,500 correct to 42,505 displayed.
Detection: Total SKU count on dashboard far exceeds known catalogue size.
Recovery: Use location_wise_inv_stock with SUM(stock) GROUP BY sku.

FAILURE-02: Excel PH mapping file not found.
Silent failure — PH map returns empty, all SKUs show UNASSIGNED.
Detection: All holders show UNASSIGNED in dashboard.
Recovery: Use MySQL ph_cate_products as primary source, not Excel.

FAILURE-03: OpenClaw cron agent sends repeated monitoring messages to Slack.
When cron message is a shell command path, agent receives it, runs it, then
continues monitoring and sending status messages every cycle.
Detection: Multiple "script is running" messages in Slack channel.
Recovery: Change cron message to "run stock dashboard" and update SOUL.md
to specify: run once, send only completion alert, stop.

FAILURE-04: wrong column names oii_itm_real_sku cause db_sync to fail silently or error.
Detection: order_item_info table is empty after sync.
Recovery: Use oii_item_sku and oii_item_quantity confirmed from leader's code.

---

## 7. DECISIONS MADE TODAY

DECISION-01: Direct MySQL connection in dashboard_server.py.
Rather than reading from PostgreSQL (which requires db_sync to have run recently),
dashboard_server.py now connects directly to MySQL for live accurate data.
This matches the leader's architecture.

DECISION-02: Skip UNASSIGNED holders in dashboard display.
Unassigned SKUs are not managed inventory. Showing them inflates counts and
confuses the holder-based view. Decision: filter them out, matching leader behaviour.

DECISION-03: Remove system cron entirely, use OpenClaw cron only.
System cron was already empty. Confirmed: all scheduling goes through OpenClaw cron.
Benefit: schedule is visible in openclaw cron list, not hidden in crontab.

DECISION-04: All project files in /opt/openclaw/stock_level/ as standalone project.
Not inside /skills/ folder. SKILL.md for OpenClaw agent stays in ~/.openclaw/workspace/skills/.

---

## 8. COMPANY KNOWLEDGE EXTRACT

### Stock Data Architecture — LEDs One

The correct data flow for stock monitoring is:

  MySQL centralizer.location_wise_inv_stock
    → SUM(stock) GROUP BY sku
    → gives total stock across all warehouse locations

  MySQL order_management.order_item_info (columns: oii_item_sku, oii_item_quantity)
    JOIN order_management.order (column: order, order_date)
    → gives sales velocity per SKU per time window

  MySQL listing_management.ebay_products
    → product name and platform per SKU
    → filter is_deleted=0, is_ended=0
    → GROUP BY mapped_sku to deduplicate

  MySQL order_management.ph_cate_products
    JOIN ph_categories, user, ebay_products
    → gives holder name per mapped_sku
    → which_channel = 1 filters to eBay/Amazon only

The PostgreSQL database (stock_level) stores synced copies of the above.
The web dashboard reads directly from MySQL for accuracy.
The Google Sheets writer reads from PostgreSQL after db_sync completes.

### OpenClaw Cron Syntax for Slack Delivery
openclaw cron add
  --name "Job Name"
  --cron "*/20 * * * *"
  --tz "Asia/Kolkata"
  --session isolated
  --announce
  --channel slack
  --to "C0AV1DS5TR8"
  --message "run stock dashboard"

Key: --channel accepts only the platform name (slack).
Key: --to accepts the Slack channel ID.

### Slack Channel
Stock alerts channel ID: C0AV1DS5TR8
Never use channel name. Always use ID.

---

## 9. LLM STANDARD CHECK

Can an LLM reconstruct the correct db_sync.py from this file?
YES — correct table names, column names, and join conditions are documented above.

Can an LLM identify why 42,505 SKUs appeared instead of 3,588?
YES — FAILURE-01 documents the exact cause and fix.

Can an LLM recreate the OpenClaw cron job from this file?
YES — exact command and parameter syntax documented in section 8.

Can an LLM identify the correct holder normalisation mappings?
YES — all four mappings documented in section 5.

---

## Final Folder Structure

```
/opt/openclaw/stock_level/
├── run_dashboard.sh
├── scripts/
│   ├── db_sync.py
│   ├── stock_dashboard_writer.py
│   └── dashboard_server.py
├── config/
│   ├── stock_dashboard.yaml
│   ├── PH_ID_2026.xlsx
│   └── google_service_account.json
└── logs/
    ├── db_sync.log
    └── stock_dashboard.log

~/.openclaw/workspace/
├── SOUL.md
└── skills/
    └── stock_dashboard/
        └── SKILL.md

/etc/systemd/system/
└── stock-dashboard-web.service
```

---

Prepared by: G. Sarujanan
Date: 27 May 2026
