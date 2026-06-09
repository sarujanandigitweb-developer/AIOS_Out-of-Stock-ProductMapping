---
date: 2026-05-28
developer: Sarujanan
project: LEDs One Stock Level Dashboard + Remap Automation
project_code: ledsone-stock
phase: Phase 3 — Remap Engine + Data Quality
requirement_id: REMAP-01
deliverable_id: D02
status: COMPLETE
evidence_location: /opt/openclaw/stock_level/scripts/
blos_keys_used:
  - STOCK.VELOCITY.WATERFALL
  - STOCK.STATUS.TIERS
  - STOCK.NODATA.LOGIC
  - REMAP.OOS.THRESHOLD
  - REMAP.ALT.THRESHOLD
  - REMAP.SINGLE.BEST.MATCH
  - REMAP.PARENT.SKU.GROUPING
  - DB.TRIM.CHAR.PADDING
  - DB.DEDUP.ROW_NUMBER
hardcoded_thresholds: YES
  - Out-of-stock risk threshold: stock <= 5
  - Alternative minimum stock: > 10
  - Velocity minimum sample: 7 units before window is trusted
  - CRITICAL threshold: days_remaining <= 7
  - LOW threshold: days_remaining 8-21
  - HEALTHY threshold: days_remaining 22-90
  - OVERSTOCKED threshold: days_remaining > 90
  - NO DATA: avg_per_day == 0 (sold < 7 in all windows)
three_am_standard: PASS
llm_queryable: YES
company_knowledge_candidate: YES
domain: marketplace, inventory, remap automation, amazon
---

# REMAP-01-D02 — Remap Suggestions Page + Data Duplication Fixes

## 1. SYSTEM STATE

### Before Today
- No remap suggestions functionality existed
- amazon_variants table did not exist in PostgreSQL
- Dashboard showing 3,597 SKUs (correct range)
- No route at /remap
- No ASIN columns in any view
- db_sync.py had no amazon_variants sync
- product_info CTE had no DISTINCT ON — risk of duplicate rows if ebay_products had dirty data

### After Today
- New remap page live at http://192.168.18.94:8080/remap
- amazon_variants table created and synced every 20 min
- remap_server.py created as separate module (imported by dashboard_server.py)
- dashboard_server.py — only 2 small proxy routes added (/remap + /api/remap-suggestions)
- db_sync.py — sync_amazon_variants() function added
- Duplicate root cause found and fixed in product_info CTE
- NO DATA logic fully documented and analysed
- NO DATA breakdown confirmed: 310 zero-stock + 2,596 has-stock-but-slow

---

## 2. WHAT CHANGED TODAY

### New File Created

remap_server.py at /opt/openclaw/stock_level/scripts/remap_server.py. Contains all remap logic, REMAP_QUERY, API function, and full HTML page. Imported by dashboard_server.py on demand — does not run standalone.

### dashboard_server.py — 2 small additions only

Addition 1: /remap route — calls get_remap_html() from remap_server.py
Addition 2: /api/remap-suggestions route — calls remap_suggestions() from remap_server.py
Addition 3: Remap button added to main dashboard header (green, links to /remap)
Addition 4: product_info CTE fixed with DISTINCT ON to prevent duplicate rows

### db_sync.py — 1 new function added

sync_amazon_variants() — new function syncing amazon_variants table. Called at end of main() after existing sync functions.

Key design decision: stores ONE row per mapped_sku (not one per ASIN). This prevents remap query from multiplying output rows per ASIN variant.

### remap_server.py — new file, full content

Thresholds: OUT_OF_STOCK_THRESHOLD = 5, MIN_ALT_STOCK = 10
REMAP_QUERY uses 5 CTEs:
  loc_stock     → stock per SKU for selected location only
  av_deduped    → one row per mapped_sku from amazon_variants
  oos           → DISTINCT ON sku — one out-of-stock record per SKU
  siblings      → other SKUs under same parent_sku with stock > 10
  best_sibling  → DISTINCT ON parent_sku ORDER BY sibling_stock DESC → strictly one best replacement per product family

---

## 3. POSTGRESQL / DATABASE FINDING

### New Table: amazon_variants

```
amazon_variants (
    mapped_sku  TEXT,      -- one row per mapped_sku (deduplicated)
    parent_sku  TEXT,      -- product family grouper (from ebay_products.parent_sku)
    asin        TEXT,      -- Amazon item_id
    color       TEXT,      -- extracted from selected_variations JSON
    synced_at   TIMESTAMPTZ
)
INDEX: idx_av_mapped_sku ON amazon_variants(mapped_sku)
INDEX: idx_av_parent_sku ON amazon_variants(parent_sku)
```

### Data Source for amazon_variants

MySQL: listing_management.ebay_products
Filter: which_channel = 'amazon', is_deleted = 0, is_ended = 0
Color: extracted from selected_variations JSON column in Python
Dedup: Python dict keyed by mapped_sku — one entry per SKU, prefers row with color

### Duplicate Root Cause Found

Problem: amazon_variants had one row per ASIN, not per mapped_sku. One mapped_sku (e.g. ENC5693) had 8 ASINs under same parent. When OOS query joined loc_stock → amazon_variants on mapped_sku, it got 8 matching rows for ENC5693 → 8 output rows for one SKU.

Confirmed by: ENC5693 appearing 8 times in remap page screenshot.

Fix 1 — db_sync.py sync_amazon_variants(): Python dict deduplication: best[mapped_sku] = one best entry. Prefers entry with non-empty color. Result: one row per mapped_sku.

Fix 2 — remap_server.py REMAP_QUERY: av_deduped CTE: DISTINCT ON (mapped_sku) on amazon_variants. oos CTE: DISTINCT ON (ls.sku) on the OOS join result. Both together guarantee one output row per out-of-stock SKU.

Fix 3 — dashboard_server.py product_info CTE: Was: SELECT TRIM(mapped_sku) AS sku, title ... FROM ebay_products. Now: SELECT DISTINCT ON (TRIM(mapped_sku)) — prevents inflation if ebay_products has two rows with same TRIM'd mapped_sku.

Fix 4 — db_sync.py sync_ebay_products(): Was: PARTITION BY mapped_sku (before TRIM). Now: PARTITION BY TRIM(mapped_sku) — dirty rows with leading whitespace are now treated as the same SKU and deduplicated before insert.

### NO DATA Analysis Results (UK)

Query run to analyse 2,906 NO DATA SKUs:
  zero_stock_nodata    = 310   (stock=0 AND sold<7 — genuinely dead)
  has_stock_but_nodata = 2,596 (has stock but sold<7 in 30 days)
  large_stock_nodata   = 1,404 (stock>100 but still NO DATA)

Key finding: 1,404 SKUs have more than 100 units stock but show NO DATA because they sold fewer than 7 units in 30 days. These are slow movers sitting in the warehouse. Not a code bug — correct behaviour per current logic.

---

## 4. GAP FOUND

GAP-01: amazon_variants initially stored one row per ASIN. One mapped_sku with 22 ASINs (e.g. parent BP-4W04-OWNS) created 22 rows. OOS join multiplied output: UK showed 1,673 OOS rows, US showed 13,287. Fix: Deduplicate to one row per mapped_sku in both db_sync and query CTEs.

GAP-02: 89,124 Amazon listing rows have no mapped_sku in MySQL. These cannot be matched to stock data or the remap engine. Root cause: Amazon variant rows that were never mapped in the system. Current impact: Only 43,708 mapped SKUs participate in remap logic. Resolution: Data entry problem — requires manual mapping by operations team.

GAP-03: selected_variations color field is inconsistent. Some rows use color for wattage: {"name":"color","value":"12V - 100W"}. Some rows use size for actual size: {"name":"size","value":"100W"}. Impact: color column in amazon_variants is unreliable for some SKUs. Mitigation: Color shown as informational only — remap decision uses stock, not color.

GAP-04: ASIN columns exist in remap query results but not shown in UI table. current_asin and suggested_asin are fetched but not rendered in HTML. Impact: Holders cannot see the Amazon listing link for manual verification. Resolution: Add ASIN columns and Amazon listing links to remap table HTML. Status: Identified today — pending implementation.

GAP-05: 105 SKUs in ph_mapping have no stock record in location_wise_inv_stock. Root cause: MySQL centralizer uses CHAR column for sku — pads with trailing spaces. "IMWW" stored as "IMWW " (5 chars). TRIM() in SELECT fixes at query level. All CTEs now use TRIM(sku) to handle this.

---

## 5. VALIDATION RULE ADDED OR CHANGED

### Remap Selection Rules (NEW)

One replacement only per out-of-stock SKU — strictly enforced. Selection priority:

1. Same parent_sku (product family — guaranteed by JOIN)
2. Different mapped_sku (not the same product)
3. Stock > 10 in the same location (location-specific)
4. Highest stock wins (ORDER BY sibling_stock DESC)
5. DISTINCT ON parent_sku enforces single selection
6. Never multiple replacements — one best match only

### NO DATA Rule (confirmed correct — no change needed)

A SKU gets NO DATA when avg_per_day = 0. avg_per_day = 0 when all three windows fail minimum sample check: sold_7d < 7 AND sold_14d < 7 AND sold_30d < 7 → avg = 0.0 → NO DATA.

Minimum 7 units rule exists to prevent single-sale distortion: 1 sale in 7 days → avg = 0.14/day → days = 500/0.14 = 3,571 → wrong OVERSTOCKED. 7+ sales required before window is trusted for velocity calculation.

### Location-wise Stock Checking

Remap page checks stock per location independently. UK OOS uses UK stock only. US OOS uses US stock only. Germany uses Germany stock only. Combined stock is NOT used for remap decisions. This matches business requirement: remap is per-marketplace.

---

## 6. FAILURE MODE OR EDGE CASE

FAILURE-01: amazon_variants one-row-per-ASIN caused OOS row multiplication. Detection: Remap page showed ENC5693 eight times in UK view. Recovery: Deduplicate to one row per mapped_sku in sync and query.

FAILURE-02: US remap showed 13,287 rows (expected ~200-300). Root cause: US location_wise_inv_stock has near-zero stock for most SKUs. Combined with inflated amazon_variants, almost every SKU matched as OOS. Recovery: Both deduplication fixes together resolved the inflation.

FAILURE-03: def main(): declaration missing from db_sync.py after edit. NameError: name 'main' is not defined raised on server. Detection: Running db_sync.py manually showed traceback. Recovery: Added def main(): line — the function body existed, only declaration was missing.

FAILURE-04: NO DATA SKUs with large stock (1,404 SKUs with >100 units). These are slow movers — correct behaviour per current velocity logic. Not a bug. Possible future enhancement: classify as SLOW MOVER sub-status. Current decision: keep NO DATA as is, monitor via separate query if needed.

FAILURE-05: remap_server.py import fails if not in same directory as dashboard_server.py. Both files must be in /opt/openclaw/stock_level/scripts/. Detection: /remap page returns 500 error. Recovery: Confirm both files in same directory.

---

## 7. DECISIONS MADE TODAY

DECISION-01: Remap logic in separate file (remap_server.py). Not added directly to dashboard_server.py. Reason: Easier to debug independently. Code stays clean and separated. dashboard_server.py imports remap_server.py on demand — no startup cost.

DECISION-02: One row per mapped_sku in amazon_variants. Not one row per ASIN. Reason: Remap engine needs SKU-level data, not ASIN-level. One mapped_sku can have multiple ASINs — storing all creates multiplication.

DECISION-03: Location-wise stock checking for remap. UK remap checks UK stock only. Not combined. Reason: Remapping a UK listing with US stock makes no operational sense. Each marketplace has its own fulfilment and stock.

DECISION-04: DISTINCT ON at both sync level and query level. Sync: Python dict dedup in sync_amazon_variants(). Query: DISTINCT ON in av_deduped CTE and oos CTE. Reason: Defence in depth — if sync has any edge case, query also protects.

DECISION-05: Keep NO DATA logic unchanged. 1,404 large-stock slow-mover SKUs stay as NO DATA for now. Reason: Changing the threshold would show misleading velocity numbers. Future option: add SLOW MOVER status — not implemented today.

---

## 8. COMPANY KNOWLEDGE EXTRACT

### amazon_variants Table Purpose

Groups Amazon SKUs by product family using parent_sku. parent_sku is the grouping key in listing_management.ebay_products. All color/size variants of the same product share the same parent_sku. Example: BP-4W04-OWNS groups 22 ASINs but 6 mapped_skus.

### Remap Engine Logic

Step 1: Find out-of-stock SKUs per location (stock <= 5)
Step 2: Find parent_sku for each OOS SKU from amazon_variants
Step 3: Find sibling SKUs (same parent, different mapped_sku) with stock > 10
Step 4: Select sibling with highest stock — single best replacement
Step 5: Return suggestion — never multiple replacements

### MySQL ebay_products Key Fields for Remap

mapped_sku        → TEXT identifier used in stock system
parent_sku        → product family grouper (all variants share same parent)
item_id           → Amazon ASIN
which_channel     → 'amazon' / 'ebay' / 'shopify'
selected_variations → JSON with color and size info
is_deleted        → 0 = active, 1 = deleted
is_ended          → 0 = active, 1 = ended

### NO DATA Breakdown for UK

Total NO DATA SKUs: 2,906
Zero stock AND slow sales: 310
Has stock BUT slow sales: 2,596
Has >100 stock but slow: 1,404
These are not errors — they are slow-moving products with insufficient sales history.

### File Responsibilities

dashboard_server.py   → main stock dashboard + proxy routes to remap
remap_server.py       → all remap logic, query, API function, HTML page
db_sync.py            → MySQL to PostgreSQL sync (now includes amazon_variants)
stock_dashboard_writer.py → PostgreSQL to Google Sheets

---

## 9. LLM STANDARD CHECK

Can an LLM understand why ENC5693 appeared 8 times on the remap page? YES — GAP-01 and FAILURE-01 document the exact cause (one row per ASIN).

Can an LLM reconstruct the remap selection logic? YES — DECISION-02 and section 5 document the full priority order.

Can an LLM explain the NO DATA classification? YES — section 5 documents the velocity waterfall and minimum 7 unit rule.

Can an LLM identify what amazon_variants contains and why? YES — section 3 documents the schema, source, and deduplication logic.

Can an LLM know which file to edit for remap changes? YES — DECISION-01 documents remap_server.py as the single file for all remap code.

---

Prepared by: G. Sarujanan
Date: 28 May 2026
