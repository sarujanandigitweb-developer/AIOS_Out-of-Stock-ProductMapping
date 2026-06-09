---
date: 2026-05-29
developer: sarujanan
project: LEDs One Stock Level Dashboard + Remap Automation
project_code: ledsone-stock
phase: Phase 4 — Product Detail Card + Full Data Sync
requirement_id: DETAIL-01
deliverable_id: D03
status: COMPLETE
evidence_location: /opt/openclaw/stock_level/scripts/
blos_keys_used:
  - REMAP.DETAIL.CARD.SEPARATE.FILE
  - REMAP.LOCATION.WISE.FILTER
  - REMAP.SINGLE.TAB.NAVIGATION
  - REMAP.UI.UNIQUE.DESIGN
  - DB.EBAY_PRODUCTS.EXTENDED.SYNC
  - DB.BULLET_POINTS.SYNC
  - DB.SUB_IMAGES.SYNC
  - DB.POSTGRES.ONLY.READ
  - DB.MYSQL.LINK.EBAY_ID.EQUALS.PRODUCT_ID
  - REMAP.ALL.MARKETS.HIDE.OPTION
hardcoded_thresholds: YES
  - Out-of-stock risk threshold: stock <= 5
  - Alternative minimum stock: > 10
  - Description truncation: 1000 chars max for display
  - Velocity window: 7 days and 30 days
  - Thumbnail size: 40x40px
  - Main image display: 148x148px
three_am_standard: PASS
llm_queryable: YES
company_knowledge_candidate: YES
domain: marketplace, inventory, remap automation, amazon, product detail
---

# DETAIL-01-D03 — Product Detail Card + Full PostgreSQL Data Sync

## 1. SYSTEM STATE

### Before Today
- ebay_products table in PostgreSQL had only 4 columns: mapped_sku, title, which_channel, item_id
- No product image, price, description, or listing_url in PostgreSQL
- product_detail API was reading directly from MySQL (wrong — should use PostgreSQL)
- bullet_points table not synced to PostgreSQL (link unknown before today)
- sub_images table not synced to PostgreSQL (link unknown before today)
- Details modal opened as popup inside remap page
- Dashboard Remap button opened /remap in a new browser tab
- All Markets card showed remap suggestions (wrong — remap is location-specific)
- Remap page UI visually identical to dashboard — same design tokens, fonts, layout
- No landscape comparison view existed

### After Today
- ebay_products PostgreSQL table extended to 12 columns (full product detail)
- Two new PostgreSQL tables: product_bullet_points, product_sub_images
- product_detail API reads from PostgreSQL only — no direct MySQL calls
- New separate file product_detail_card.py serving /product-detail-card
- Detail view is a full landscape page — same tab, back button returns to remap
- Dashboard Remap button navigates same tab to /product-detail-card
- All Markets card shows a clear "select a location" message — remap hidden
- Remap page uses completely different UI: Inter font, sidebar layout, card rows
- Two-column landscape comparison: current SKU left, suggested SKU right

---

## 2. WHAT CHANGED TODAY

### New File: product_detail_card.py
Location: /opt/openclaw/stock_level/scripts/product_detail_card.py
Served at: /product-detail-card?sku=X&compare=Y&location=UK&back=/remap
All data read from PostgreSQL stock_level db only.
Landscape layout: two product cards side by side.
Left column of each card: product image (148x148) + thumbnail gallery + price + channel.
Right column: full title, stock by location grid, sales velocity, ASIN, holder,
              variations tags, bullet points list, description, listing link.
Checklist at bottom in 2-column grid.
Back button returns to calling page (remap or dashboard).

### db_sync.py — 3 changes

Change 1: ebay_products DDL extended — 8 new columns added:
  main_image_url, price, currency, listing_url, status,
  product_description, selected_variations
  IMPORTANT: Run DROP TABLE IF EXISTS ebay_products before first sync
  to recreate with new schema.

Change 2: sync_ebay_products() extended MySQL query — now fetches all 12 fields.
  Same deduplication logic (ROW_NUMBER, PARTITION BY TRIM(mapped_sku)).

Change 3: Two new sync functions added:
  sync_bullet_points() — syncs listing_management.bullet_points
  sync_sub_images()    — syncs listing_management.sub_images
  Both called in main() after existing syncs.

### remap_server.py — 4 changes

Change 1: Removed pymysql import and _mysql_conn() — no longer needed.
  All data now read from PostgreSQL.

Change 2: product_detail() API now reads from PostgreSQL ebay_products,
  product_bullet_points, and product_sub_images tables.
  Returns bullet_points[] and sub_images[] arrays in response.

Change 3: selectLoc() — when "ALL" is selected, shows informational message
  instead of loading data. Remap is location-specific — ALL MARKETS not supported.

Change 4: Details button calls goDetail(sku, compareSku) which navigates
  same tab to /product-detail-card instead of opening modal.

### dashboard_server.py — 2 changes

Change 1: /product-detail-card proxy route added.
  Imports and calls product_detail_card.get_detail_card_html().

Change 2: Remap column button changed from target="_blank" to same-tab
  navigation via /product-detail-card?sku=X&location=UK&back=/.

---

## 3. POSTGRESQL / DATABASE FINDING

### MySQL Link Confirmed: ebay_products.id = bullet_points.product_id
Tested with ENC5693:
  ebay_products: id = 454671, mapped_sku = 'ENC5693'
  bullet_points: product_id = 454671 → 5 bullet point rows found
  sub_images:    product_id = 454671 → multiple image URLs found

This was the missing link. The products table (which also has product_id) is
not accessible with current DB user permissions. However ebay_products.id
directly equals bullet_points.product_id — no products table needed.

### New Tables in PostgreSQL

```
product_bullet_points (
    mapped_sku  TEXT,      -- from TRIM(ebay_products.mapped_sku)
    point_text  TEXT,      -- bullet point content
    view_order  INTEGER,   -- display order
    synced_at   TIMESTAMPTZ
)
INDEX: idx_bp_mapped_sku ON product_bullet_points(mapped_sku)

product_sub_images (
    mapped_sku  TEXT,      -- from TRIM(ebay_products.mapped_sku)
    image_url   TEXT,      -- full image URL
    view_order  INTEGER,   -- display order
    synced_at   TIMESTAMPTZ
)
INDEX: idx_si_mapped_sku ON product_sub_images(mapped_sku)
```

### Extended ebay_products Table (PostgreSQL)

```
ebay_products (
    mapped_sku          TEXT,        -- one row per SKU (deduplicated)
    title               TEXT,        -- full title (no truncation)
    which_channel       TEXT,        -- amazon / ebay / shopify
    item_id             TEXT,        -- Amazon ASIN or eBay item ID
    main_image_url      TEXT,  NEW   -- primary product image URL
    price               NUMERIC,     -- listing price
    currency            TEXT,        -- GBP / USD / EUR
    listing_url         TEXT,        -- Amazon / eBay listing URL
    status              TEXT,        -- Active / Inactive / Ended
    product_description TEXT,        -- full HTML description (stripped in Python)
    selected_variations TEXT,        -- JSON: [{"name":"color","value":"Black"}]
    synced_at           TIMESTAMPTZ
)
```

### Data Flow Confirmed (All PostgreSQL, No Direct MySQL)
```
MySQL listing_management.ebay_products
    → db_sync.py sync_ebay_products()
PostgreSQL ebay_products (12 columns)

MySQL listing_management.bullet_points  (JOIN ON ebay_products.id)
    → db_sync.py sync_bullet_points()
PostgreSQL product_bullet_points

MySQL listing_management.sub_images     (JOIN ON ebay_products.id)
    → db_sync.py sync_sub_images()
PostgreSQL product_sub_images

PostgreSQL → product_detail_card.py reads all three tables
         → remap_server.py product_detail() reads all three tables
```

---

## 4. GAP FOUND

GAP-01: ebay_products PostgreSQL table was missing 8 key columns.
Root cause: Original db_sync.py only synced 4 columns needed for dashboard.
Detection: product_detail API returned empty image_url for all SKUs.
Fix: Extended DDL + sync query. Requires DROP TABLE + re-sync on first deploy.

GAP-02: bullet_points and sub_images link was unknown.
Root cause: Assumed link was through products table (inaccessible).
Detection: Direct JOIN test showed ebay_products.id = bullet_points.product_id.
Fix: Added sync_bullet_points() and sync_sub_images() using direct id JOIN.

GAP-03: sub_images has duplicate rows for same SKU across multiple product_id values.
Example: ENC5693 appears in sub_images with 8 different product_id values (all same image).
Root cause: Same product listed under multiple product_id entries in MySQL.
Fix: Python dedup using (mapped_sku, image_url) as unique key before insert.
Result: Only unique image URLs stored per mapped_sku.

GAP-04: All Markets remap was loading data incorrectly.
Root cause: selectLoc() called loadData() for all locations including ALL.
Fix: Added early return with informational message when loc === 'ALL'.
Result: Users see clear instruction to select UK/US/Germany.

GAP-05: Remap UI was visually identical to dashboard.
Root cause: Same CSS design tokens, same fonts, same card layout copied.
Fix: Complete UI redesign — Inter + JetBrains Mono fonts, sidebar layout,
     horizontal metrics strip, card-row product list instead of HTML table.

---

## 5. VALIDATION RULE ADDED OR CHANGED

### Data Source Rule (NEW)
All reads must come from PostgreSQL stock_level database.
Direct MySQL reads are only allowed in db_sync.py sync functions.
dashboard_server.py, remap_server.py, product_detail_card.py must never
import pymysql or connect to MySQL directly.

### Bullet Points Deduplication Rule
Key: (mapped_sku, view_order) — only first occurrence per order kept.
Reason: Same product can appear in MySQL with multiple ebay_products rows.
Without dedup, same bullet point could appear multiple times per SKU.

### Sub Images Deduplication Rule
Key: (mapped_sku, image_url) — unique image per SKU only.
Reason: ENC5693 has 8 different product_id rows in MySQL sub_images,
all pointing to the same image URL. Without dedup, 8 identical images shown.

### All Markets Remap Rule
Remap suggestions cannot be shown for ALL locations combined.
Reason: OOS threshold (stock <= 5) is location-specific.
A SKU with 0 stock in UK but 100 stock in US is not OOS for US.
Showing combined would give wrong remap decisions.

---

## 6. FAILURE MODE OR EDGE CASE

FAILURE-01: ebay_products DROP TABLE required before first deploy.
Risk: If old table (4 columns) is not dropped, new sync inserts wrong column count.
Detection: psycopg2 INSERT error — too many values.
Recovery: DROP TABLE IF EXISTS ebay_products; then run db_sync.py.

FAILURE-02: product_detail API returns 404 for SKUs not in PostgreSQL.
Root cause: Only active (is_deleted=0, is_ended=0) rows are synced.
Inactive or ended SKUs will return {"error": "No product found for SKU: X"}.
Expected behaviour — not a bug.

FAILURE-03: sub_images JOIN returns many duplicate rows.
Root cause: One mapped_sku can have multiple ebay_products rows with
different product_id values, each with the same sub_image URLs.
Detection: ENC5693 returned 8 identical image rows from sub_images JOIN.
Recovery: Python set deduplication on (mapped_sku, image_url).

FAILURE-04: product_detail_card.py import fails if render_template_string
is not imported from flask. File imports directly from flask.
Recovery: Confirm flask is installed in venv — it is, since dashboard uses it.

FAILURE-05: Thumbnail click JS (swapMain) uses element id which includes
the sku string. If sku contains characters like '+' or spaces, the id could
break querySelector. Handled by esc() function which HTML-encodes the id value.

---

## 7. DECISIONS MADE TODAY

DECISION-01: All data from PostgreSQL — no direct MySQL reads in web layer.
Reason: PostgreSQL is localhost, MySQL is remote. Direct MySQL reads from
web layer add latency per request and put load on production DB.
Only db_sync.py (runs every 20 min, not per request) reads MySQL.

DECISION-02: Product detail card as separate file, not inline in remap_server.py.
Reason: Detail page is a full HTML page with complex layout and JS.
Mixing it into remap_server.py would make both files unmanageable.
product_detail_card.py is self-contained with its own _fetch_product() function.

DECISION-03: Same-tab navigation instead of new tab.
Reason: Opening in new tab is not user-friendly for a workflow tool.
Users need to complete the checklist, then return to remap — back button works naturally.
URL params carry context: sku, compare, location, back.

DECISION-04: Landscape two-column layout for detail card.
Reason: Comparing two products side by side is the primary use case.
Vertical stacking would require too much scrolling for comparison.
Both cards visible simultaneously enables faster decision making.

DECISION-05: Thumbnail gallery in left column of detail card.
Reason: Sub images are important for verifying the replacement product
is the correct color variant before executing the remap.
Gallery uses click-to-swap pattern — main image updates on thumbnail click.

DECISION-06: bullet_points and sub_images synced to PostgreSQL via direct JOIN.
products table is inaccessible (permission denied) but ebay_products.id
directly equals bullet_points.product_id — no products table needed.
Confirmed with ENC5693 test: id=454671 matched product_id=454671 exactly.

---

## 8. COMPANY KNOWLEDGE EXTRACT

### MySQL Table Relationships for Product Detail
```
listing_management.ebay_products
    id          → links to bullet_points.product_id (CONFIRMED)
    id          → links to sub_images.product_id    (CONFIRMED)
    mapped_sku  → links to ph_mapping.mapped_sku    (stock system key)
    item_id     → Amazon ASIN
```

### bullet_points Table
```
listing_management.bullet_points
    product_id   → equals ebay_products.id
    points       → bullet point text content
    view_order   → display order (1, 2, 3...)
    which_channel → 'local' for all rows seen
```

### sub_images Table
```
listing_management.sub_images
    product_id   → equals ebay_products.id
    image_url    → full image URL (Amazon CDN or dashboard uploads)
    view_order   → display order (0, 1, 2...)
    which_channel → 'local' for all rows seen (whi_ch = 0)
```

### URL Pattern for Detail Page
```
/product-detail-card?sku=ENC5693&location=UK&back=/remap
/product-detail-card?sku=ENC5693&compare=CRSF1202BM&location=UK&back=/remap
/product-detail-card?sku=ENC5693&location=UK&back=/
```
Parameters:
  sku      = out-of-stock SKU (required)
  compare  = suggested replacement SKU (optional — shows second card)
  location = UK / US / Germany (default: UK)
  back     = URL to return to when back button clicked (default: /remap)

### File Responsibilities (Updated)
```
dashboard_server.py      → main stock dashboard + proxy routes
remap_server.py          → remap page, remap API, product_detail API
product_detail_card.py   → NEW: full landscape detail page
db_sync.py               → MySQL → PostgreSQL sync (now 8 tables)
stock_dashboard_writer.py → PostgreSQL → Google Sheets
```

### PostgreSQL Tables After Today
```
location_wise_inv_stock   → stock per SKU per location
orders                    → order headers (30 days)
order_item_info           → order line items (30 days)
ebay_products             → product listings (extended, 12 cols)
ph_mapping                → holder assignments
sku_extras                → manual inbound/reorder overrides
amazon_variants           → SKU family grouping for remap
product_bullet_points     → NEW: bullet points per SKU
product_sub_images        → NEW: sub images per SKU
```

---

## 9. LLM STANDARD CHECK

Can an LLM know where product images come from?
YES — section 3 documents ebay_products.main_image_url synced from MySQL,
plus sub_images table via product_detail_card.py gallery.

Can an LLM know why bullet points were not showing?
YES — GAP-01 and GAP-02 document the missing columns and missing tables.
The link ebay_products.id = bullet_points.product_id is documented in section 3.

Can an LLM reconstruct the detail page data flow?
YES — section 3 data flow diagram shows MySQL → db_sync → PostgreSQL → product_detail_card.

Can an LLM explain why All Markets hides remap?
YES — DECISION-05 in section 7 and validation rule in section 5 both explain.

Can an LLM identify which file to edit for detail card changes?
YES — DECISION-02 and section 8 file responsibilities confirm product_detail_card.py.

Can an LLM know the deploy sequence for today's changes?
YES — FAILURE-01 documents the DROP TABLE requirement before first deploy.

---

## Final Folder Structure

```
/opt/openclaw/stock_level/
├── run_dashboard.sh
├── scripts/
│   ├── db_sync.py                → extended: bullet_points + sub_images + ebay_products fields
│   ├── stock_dashboard_writer.py → unchanged
│   ├── dashboard_server.py       → /product-detail-card route added, remap button same-tab
│   ├── remap_server.py           → product_detail() reads PostgreSQL, All Markets fix
│   └── product_detail_card.py    → NEW: full landscape detail card page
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

## Deploy Sequence for Today's Changes

```bash
# 1 — Copy all updated files
cp db_sync.py              /opt/openclaw/stock_level/scripts/db_sync.py
cp remap_server.py         /opt/openclaw/stock_level/scripts/remap_server.py
cp dashboard_server.py     /opt/openclaw/stock_level/scripts/dashboard_server.py
cp product_detail_card.py  /opt/openclaw/stock_level/scripts/product_detail_card.py

# 2 — Drop old ebay_products (missing 8 columns) — REQUIRED
PGPASSWORD='digit123' psql -U digit_web -d stock_level -h localhost \
  -c "DROP TABLE IF EXISTS ebay_products;"

# 3 — Run full sync (creates new tables + populates all data)
/opt/openclaw/venv/bin/python3 /opt/openclaw/stock_level/scripts/db_sync.py

# 4 — Verify
PGPASSWORD='digit123' psql -U digit_web -d stock_level -h localhost -c "
SELECT mapped_sku, main_image_url IS NOT NULL AS has_img, price, status
FROM ebay_products WHERE mapped_sku = 'ENC5693';"

PGPASSWORD='digit123' psql -U digit_web -d stock_level -h localhost -c "
SELECT COUNT(*) FROM product_bullet_points WHERE mapped_sku = 'ENC5693';"

PGPASSWORD='digit123' psql -U digit_web -d stock_level -h localhost -c "
SELECT COUNT(*) FROM product_sub_images WHERE mapped_sku = 'ENC5693';"

# 5 — Restart and test
sudo systemctl restart stock-dashboard-web
curl -s "http://localhost:8080/product-detail-card?sku=ENC5693&location=UK" | head -3
```

---

Prepared by: G. Sarujanan
Date: 29 May 2026
