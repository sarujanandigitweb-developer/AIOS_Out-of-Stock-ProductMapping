# SKILL FILE — DAILY KNOWLEDGE EXTRACTION
# DIGITWEB LK LTD · Daily Skill Increment System · v3.0

---

## MANDATORY METADATA BLOCK

| Field | Value |
|-------|-------|
| date | 2026-07-03 |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-01 — MCP Embedded Dashboard Generation |
| requirement_id | REQ-01 |
| deliverable_id | D01 |
| status | Completed |
| evidence_location | daily_task.tbl_psld_sarujanan (D01-A01..D01-A09) + daily_works_logs/2026-07-03__sarujanan__psld-REQ-01-D01__daily-activities.csv + repo stock_dashboard.html |
| blos_keys_used | none — the stock-status and velocity thresholds are currently hardcoded in db_sync.py / dashboard_server.py and are flagged below for BLOS migration |
| hardcoded_thresholds | status days: CRITICAL <= 7, LOW <= 21, HEALTHY <= 90, else OVERSTOCKED; velocity waterfall trigger = 7 units (7d/14d/30d); out-of-stock = stock <= 5; alternative = stock > 10; company DB = order_management_copy @ 149.28.134.54:5435 |
| three_am_standard | PASS |
| llm_queryable | TRUE |
| company_knowledge_candidate | TRUE |
| domain | Inventory \| Amazon \| Portfolio Stock Dashboard \| Dashboard \| Database |
| User | PH Team |
| Benefit status | Pass — a single portable standalone dashboard is produced from company PostgreSQL data with no Flask/DB/MCP required at view time |

## File path (fill after saving):
# 2026-07-03__sarujanan__psld__REQ-01-D01.md

---

## 1. SYSTEM STATE

- The existing Stock Dashboard ran as a **Flask app** (`dashboard_server.py`). The browser fetched `/api/stock?marketplace=X` and `/api/all-summary?marketplace=X`; both endpoints read a **pre-computed `dashboard_cache` table** in a *local* PostgreSQL DB (`stock_level`).
- `dashboard_cache` was populated every 20 minutes by `db_sync.py`, which pulled from a **MySQL** source (`centralizer` / `order_management` / `listing_management`) and computed per-(sku, location) rows: stock, sold_7d/14d/30d, avg_per_day, days_remaining, status, holder, product_name.
- All business logic (velocity waterfall, status thresholds, per-marketplace title priority, holder normalization, Amazon-only product selection, UNASSIGNED exclusion) lived in `db_sync.sync_dashboard_cache()`; the Flask API was only a thin `SELECT` / `GROUP BY` over the cache.
- Limitation before today: the dashboard could not be shared without running Flask + a reachable local PostgreSQL, and it did not read from the **company** PostgreSQL.

---

## 2. WHAT CHANGED TODAY

- **Re-pointed the data source, not the logic.** Instead of the local `dashboard_cache`, the dashboard's data is now built from the **company PostgreSQL** (`order_management_copy`) reached through the Claude `claude_ai_postgres` MCP, and embedded directly into one HTML file.
- **Rebuilt the `dashboard_cache` inputs from base tables** because the company DB has no `dashboard_cache`:
  - stock ← `location_wise_inv_stock` (locations UK / US / Germany),
  - sales velocity ← `order_transaction` (units by `order_date` windows 7 / 14 / 30 days),
  - product name / platform / ASIN ← `listing_data` filtered `lower(which_channel_name) = 'amazon'`,
  - portfolio holder ← the category owner recorded on each sale in `order_transaction.user_name`.
  Inclusion set = SKUs that have stock **AND** a holder **AND** an Amazon listing (an INNER JOIN of the three), matching the original `all_skus` intersection.
- **Reused the original Python transforms verbatim** (`compute_avg`, `compute_status`, `get_title`, holder name-normalization) on the MCP rows so every number is produced by the same rules — only the source table names changed.
- **Generated the embedded dataset** as the exact JSON shape the dashboard JS expects: `stock{ALL,UK,US,Germany}` arrays + `allSummary` (counts, holders, marketplace_summary, updated_at). Angle brackets in text were unicode-escaped so the inline `<script>` cannot be terminated by product-name content.
- **Built a single standalone `stock_dashboard.html`** — original HTML/CSS/JS unchanged, plus a `fetch()` shim that returns the embedded object for `/api/stock` and `/api/all-summary`, so the browser never calls Flask, PostgreSQL, or MCP.
- **Removed the AI Chat** (button, panel, JS `toggleChat/sendChat/sendSugg/addMsg`, CSS) leaving no gap; **added a Light/Dark theme toggle** in that header slot (persists in `localStorage`, applied in `<head>` to avoid a flash); **set the header background to `#232F3E`**.

---

## 3. POSTGRESQL / MCP FINDING

- **Company DB identity:** MCP `claude_ai_postgres` → database `order_management_copy` @ `149.28.134.54:5435` (internal `10.8.0.3`). Superuser `postgres` on this connection has USAGE + CREATE on the `daily_task` memory schema.
- **Schema mapping (company DB → original `db_sync` inputs):**
  - `location_wise_inv_stock(sku, location, stock)` — identical to the original stock source.
  - `order_transaction(sku, quantity, order_date, market_place, user_name, category_name)` — this is the **sales** table (NOT `supplier.orders`, which is purchase/container orders). It also carries the **portfolio-holder owner** in `user_name`.
  - `listing_data(mapped_sku, sku, which_channel_name, market_place, ref_id, title, price, currency, product_description)` — the listings source; `ref_id` = ASIN.
- **Holder mapping discovery:** `order_transaction.user_name` values equal the dashboard's holders after `.title()` + the existing `db_sync` name-map, and they carry the *same raw spellings the map already expects* (e.g. `Tharsiga(Nelli)` → `Tharshika - Nelliady`, `Thuwaraga` → `Thuwaraha`, `Illakkiya` → `Ilakkiya`); a few company-only spellings needed extra map entries (`Paulr` → `Paulroshan`, `Saranya` → `Saranya Intern`, `Thanucha` → `Thanucha Intern`).
- **Memory schema pattern:** daily activities live in `daily_task.tbl_<projectcode>_<developer>` (e.g. `tbl_wlsp_sarujanan`), 26 columns, **PRIMARY KEY = `activity_id`**, `imported_at` default `now()`. New project table cloned with `CREATE TABLE ... (LIKE ... INCLUDING ALL)` which copies the PK, defaults, and indexes.

---

## 4. GAP FOUND

- **No `dashboard_cache` and no `ebay_products` in the company DB.** The pre-computed cache and the rich Amazon listing table (which held `parent_sku`, `main_image_url`, `listing_url`, `status`, `selected_variations`) were never synced into PostgreSQL. Confirmed by whole-database search (19 schemas): the Amazon **parent/child variant hierarchy**, **listing images**, **listing URLs**, **selected_variations**, and **sub-images** genuinely do not exist here. → the **Remap** feature and **Product Detail** page cannot be fully reproduced from this database (only the colour-string P0 matcher could).
- **`sku_extras` (inbound units / reorder point) has no company-DB source** → these default to 0 (the dashboard already displayed "—" for them, so no visible regression).
- **Requirement lists "Product Details" and "Recommendation Values"** in Required Data Output, but D01 is dashboard-only; those depend on the missing Remap sources and are deferred, not delivered.
- **Thresholds are hardcoded** (status day bands, velocity trigger, OOS/alt limits) — no BLOS key backs them yet.

---

## 5. VALIDATION RULE ADDED OR CHANGED

Rules preserved and re-verified (logic unchanged; only the data source changed):

- **Velocity waterfall:** `IF sold_7d >= 7 THEN avg = sold_7d/7; ELSE IF sold_14d >= 7 THEN avg = sold_14d/14; ELSE IF sold_30d >= 7 THEN avg = sold_30d/30; ELSE avg = 0`.
- **Status:** `IF avg = 0 THEN 'NO DATA'; days = floor(stock/avg); IF days <= 7 THEN 'CRITICAL'; ELSE IF days <= 21 THEN 'LOW'; ELSE IF days <= 90 THEN 'HEALTHY'; ELSE 'OVERSTOCKED'`.
- **Amazon-only:** `IF lower(which_channel_name) <> 'amazon' THEN exclude the listing` (verified 0 non-Amazon rows in the embedded data).
- **Unassigned exclusion:** `IF order_transaction.user_name IS NULL OR trim(user_name) = '' THEN the SKU has no holder AND is excluded` (verified 0 Unassigned rows).
- **Parity rule:** the embedded object structure and every business-critical field (stock, status, holder, avg_per_day, days_remaining, counts) must equal what the live `/api/stock` and `/api/all-summary` returned; only display `product_name` may vary on equal-length title ties (non-deterministic ORDER BY — see §6).

---

## 6. FAILURE MODE OR EDGE CASE

- **Inline-script breakage:** a product name containing `</script>` would terminate the embedded `<script>`. Mitigated by escaping `<`/`>` to `<` / `>` in the embedded JSON.
- **Non-deterministic product title:** when one effective SKU has several Amazon listings of **equal title length**, the shared `ORDER BY … length(title) DESC` has no final tiebreaker, so PostgreSQL returns an arbitrary one. Effect: `product_name` can differ between two runs (~0.8% of rows); it never affects stock/status/holder/counts. Fix if strict parity is needed: add a deterministic final tiebreaker (e.g. `, ref_id ASC`).
- **Stale snapshot:** the embedded data is point-in-time. If nothing re-generates it, the dashboard silently shows old numbers. Needs a scheduled refresh.
- **Source drift:** the company DB is live and larger than the old local copy (7,072 vs 5,671 SKUs), so counts legitimately differ from the previous dashboard — "different numbers" here is fresher truth, not a bug.
- **MCP dependency:** MCP retrieval is interactive; it is unsuitable for unattended/cron generation and must be replaced by a direct `psycopg2` connection for automation.

---

## 7. DECISIONS MADE TODAY

- **Reuse, don't rewrite:** keep `db_sync`'s Python transforms and only swap the SQL source tables, guaranteeing identical calculations.
- **Standalone via `fetch()` shim** rather than rewriting the dashboard JS to read a global — this keeps the original JavaScript byte-for-byte and needs zero function changes.
- **Keep the global name `EMBEDDED_DASHBOARD_DATA`** (not the sample's `dashboardData`) so the existing shim/JS keeps working unmodified.
- **Header `#232F3E` applied in both themes** (branded slate) for consistency, with light text forced on the dark bar.
- **Scope discipline:** deliver the dashboard only; defer Remap / Product Detail until the missing Amazon source data exists — do not fabricate approximate media/variants.
- **Memory write path:** create `daily_task.tbl_psld_sarujanan` by `LIKE tbl_wlsp_sarujanan INCLUDING ALL` and upsert on `activity_id` (idempotent) rather than inventing a new schema.

---

## 8. COMPANY KNOWLEDGE EXTRACT

Reusable intelligence for future projects/departments:

- **Standalone-from-Flask pattern (REUSABLE):** to make any Flask-backed UI portable, embed the data as a JS object and add a `window.fetch` shim that returns it for the known endpoints. The UI runs from `file://` with no server, DB, or API — zero UI-code changes.
- **Cache-reproduction pattern (REUSABLE):** when a pre-computed cache table is missing on a target DB, reproduce it by running the *same* transforms over the base tables. Do the heavy per-entity join once in SQL, then apply the original Python calculations — the output equals the live API.
- **Portfolio-holder source (REUSABLE OPERATIONAL MAPPING):** a SKU's portfolio holder = the category owner recorded on its sales rows (`order_transaction.user_name`), normalized through a canonical name map; null/empty owner ⇒ excluded (this is how "Unassigned PH" is filtered without a dedicated flag).
- **Memory-table convention (REUSABLE):** per-project daily memory = `daily_task.tbl_<projectcode>_<developer>`, keyed on `activity_id`, cloned with `LIKE … INCLUDING ALL`, imported with `INSERT … ON CONFLICT (activity_id) DO UPDATE` for idempotent, duplicate-free ingestion.
- **BLOS candidate (GOVERNANCE):** the stock-status day bands (7/21/90), the velocity trigger (7 units), and the OOS/alternative limits (5 / 10) are operational thresholds that recur across inventory dashboards and should be centralized in BLOS, not hardcoded in `db_sync.py`.
- **Marketplace scope (REUSABLE):** dashboard marketplaces are the stock **locations** UK/US/Germany, independent of the many sales `market_place` countries — grouping is by warehouse location, not sale country.

---

## 9. LLM STANDARD CHECK

- Terminology consistent (SKU, holder, marketplace, velocity, status, dashboard_cache): **TRUE**
- Business rules explained as IF/THEN with concrete thresholds: **TRUE**
- Assumptions documented (Amazon-only, holder-from-sales, location-based grouping): **TRUE**
- Edge cases documented (script-injection, title non-determinism, stale snapshot, source drift, MCP dependency): **TRUE**
- Evidence referenced (memory rows D01-A01..A09, CSV, table names, metrics 7,072 SKUs / 24 holders / #232F3E): **TRUE**
- Another developer/LLM can continue independently (Remap gap + next actions stated): **TRUE**
- LLM queryable / 3 AM standard: **TRUE / PASS**

### NEXT ACTIONS
1. Replace MCP retrieval with a direct `psycopg2` refresh (`refresh_stock_dashboard.py`) for unattended daily regeneration.
2. Add a deterministic title tiebreaker to remove the ~0.8% `product_name` variance.
3. Migrate the hardcoded status/velocity/OOS thresholds into BLOS keys.
4. Treat Remap / Product Detail as a separate deliverable, gated on the missing Amazon variant/media source data.
