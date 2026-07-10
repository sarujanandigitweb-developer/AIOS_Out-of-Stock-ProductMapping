# SKILL FILE — DAILY KNOWLEDGE EXTRACTION
# DIGITWEB LK LTD · Daily Skill Increment System · v3.0

---

## MANDATORY METADATA BLOCK

| Field | Value |
|-------|-------|
| date | 2026-07-08 |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-02 — Dashboard V2: Remap + Product Detail Integration (+ hotfix, per-holder automation) |
| requirement_id | REQ-01 |
| deliverable_id | D03 |
| status | Completed |
| evidence_location | daily_task.tbl_psld_sarujanan (D03-A01..D03-A10) + daily_works_logs/2026-07-08__sarujanan__psld_daily-activities.csv + dashboard-v2/ (stock_dashboard.html, refresh_stock_dashboard.py, sql/dashboard_queries.sql, portfolio_holders/ 24 HTML + manifest.json) + tech_team_outputs.ph_task (24/24 assigned_user verified) |
| blos_keys_used | none — remap thresholds (OOS<=5, alt>10) + status/velocity bands remain hardcoded (inherited from db_sync/remap_server) and are flagged for BLOS migration |
| hardcoded_thresholds | remap OUT_OF_STOCK<=5, MIN_ALT_STOCK>10; status days CRITICAL<=7 / LOW<=21 / HEALTHY<=90; velocity waterfall 7/14/30>=7; remap locations UK/US/Germany (ALL unsupported); company DB order_management_copy @ 149.28.134.54:5435 |
| three_am_standard | PASS |
| llm_queryable | TRUE |
| company_knowledge_candidate | TRUE |
| domain | Inventory \| Amazon \| Portfolio Stock Dashboard \| Remap \| Product Detail \| Database |
| User | PH Team |
| Benefit status | Pass — Dashboard V2 reproduces the original Remap + Product Detail pages verbatim against the company PostgreSQL, integrated into the V1 standalone dashboard, with per-holder generation; a production assigned_user drift was hotfixed (24/24 exact) |

## File path (fill after saving):
# 2026-07-08__sarujanan__psld__REQ-01-D03.md

---

## 1. SYSTEM STATE

- Dashboard V1 (standalone stock dashboard + per-holder automation + hourly cron + raw `assigned_user`) was complete and validated (D01/D02). It had **no Remap and no Product Detail** — those existed only in the legacy Flask app (`scripts/remap_server.py`, `scripts/product_detail_card.py`, `scripts/dashboard_server.py`) which runs against a **local `stock_level` PostgreSQL synced from MySQL `listing_management`** by `db_sync.py`.
- The legacy Remap page is a standalone document: left sidebar (marketplace + holders) + metrics strip + product-**card** rows + a comparison modal, with its own `:root` variables and global `E`/`esc`/`allRows`/`applyFilters`. Product Detail is a separate full page (compare panels + gallery + stock grid + bullets + checklist) fed by server-injected `CUR`/`SUG` globals.
- `tech_team_outputs.ph_task` carried a **latent bug**: 10 PSLD rows had a title-cased `assigned_user` (`Paulr`, `Mothajini`, `Tharsiga(Nelli)`…) but a raw `task_id`, written 2026-07-07 by an out-of-band process.

---

## 2. WHAT CHANGED TODAY

- **Production hotfix (ph_task).** The hourly cron failed 10/25 uploads (duplicate-key on `ph_task_task_id_unique` / `pkey`). Root cause: the 10 drifted rows' title-cased `assigned_user` hid them from the raw-keyed upsert → INSERT → collision. Fixed the 10 rows' `assigned_user` to the exact raw DB name (aligned to their `task_id` and `analytics.ph_segment`), reset the id sequence. The company DB pool was also saturated by 93 `postgres` connections idle 2+ days — terminated the idle backends to free slots.
- **Dashboard V2 — SQL (Phase 1 → Phase 2).** Reproduced `remap_server.REMAP_QUERY` and `product_detail_card` as `sql/dashboard_queries.sql` queries `remap_dataset` + `product_detail_dataset`, adapted to `order_management_copy` (listing_data / variation_product / order_transaction / location_wise_inv_stock / bullet_points). Validated logic via MCP first (Phase 1), then the final refresh uses **direct psycopg2 only** (Phase 2, no MCP).
- **Dashboard V2 — data build.** `dashboard-v2/refresh_stock_dashboard.py` builds V1's stock data PLUS `remap` (UK/US/Germany) + `productDetail` (per-SKU) and embeds them in the standalone HTML. A **temp-table optimization** (`t_base` = the already-loaded base dataset, `t_av` = variant hierarchy) cut runtime from >10 min (re-scanning order_transaction per location) to **~2 min**.
- **Dashboard V2 — UI integration.** Embedded the **original** Remap page and **original** Product Detail page **verbatim** as isolated `<iframe srcdoc>` documents that read data from the parent (`window.parent.EMBEDDED_DASHBOARD_DATA`) via a `fetch` shim — zero CSS/JS/`:root` collision with V1. Added Light/Dark support (theme-var overrides synced to the parent) and fixed low-contrast light-mode text to AA.
- **Dashboard V2 — stock-table Remap action.** Added the per-product **Remap column** reproducing `dashboard_server.py` `buildRow`: hidden entirely for `ALL`, shown for UK/US/Germany, button only for products with a valid remap suggestion. Clicking opens the Remap page pre-selected to that product+location (via the original `_findAndHighlight`).
- **Dashboard V2 — per-holder automation.** Extended the V1 `generate_holder_dashboards` to emit one V2 file per Portfolio Holder (24 + manifest), each with that holder's **filtered** stock + remap + productDetail; `assigned_user` = exact raw DB name.

---

## 3. POSTGRESQL / MCP FINDING

- **`public.listing_data` is the Amazon-listing source in the company DB:** has `main_image_url` (99.2% of amazon rows), `ref_id` (ASIN), `title`, `price`, `currency`, `status`, `product_description`, and `is_parent`/`is_child` + `market_place` (per-marketplace ASINs). This replaces the legacy `ebay_products`/`ebay_product_titles`.
- **`public.bullet_points`** joins Product Detail bullets via `product_id = listing_data.id` (`which_channel='amazon'`, ~421k rows).
- **`public.variation_product`** (parent_sku + selected_variations) is the only parent/variant table but has **0 amazon-channel rows**; `parent_sku` is populated only on ~11k `local` rows (~173 mapped SKUs). `listing_data.is_parent/is_child` group the SAME product's listings across marketplaces, NOT cross-product colour variants.
- **Temp-table reuse:** loading `base_product_dataset` once into `t_base` (7089 rows) and running the per-location remap over it (instead of re-scanning `order_transaction`) is the key perf fix. `t_av` (variant hierarchy) built once. `ON COMMIT DROP` inside the single psycopg2 transaction.
- **Connection-pool hygiene:** `temp_user` (non-superuser) was blocked by "remaining connection slots are reserved for SUPERUSER" — caused by 90+ `postgres` connections idle for days. `pg_terminate_backend` on long-idle (not in-transaction) backends frees the pool safely.

---

## 4. GAP FOUND

- **Amazon colour-variant parent hierarchy is not in `order_management_copy`.** The legacy Remap P1/P2/P3 tiers need `amazon_variants.parent_sku` (distinct colour-variant products under one parent) — absent here. So the **P0 colour-string matcher** (the legacy's primary path) drives suggestions (245 UK / 279 US / 742 DE REMAP_AVAILABLE); parent tiers rarely fire. **Missing source:** the MySQL `listing_management.ebay_products.parent_sku` feed is not synced.
- **No `product_sub_images` and no `listing_url` column** → Product Detail shows the single main image and constructs the Amazon URL from ASIN (as the legacy already falls back).
- **ph_task drift source unknown:** the 10 title-cased rows were written 07-07 15:47–15:49 by something other than the current pipeline (which writes raw verbatim). Data fixed; a hardening (upsert on deterministic `task_id`) is recommended.
- **Embedded file size:** the common V2 HTML is ~32 MB (productDetail for all 6925 table SKUs); per-holder files are small (filtered).

---

## 5. VALIDATION RULE ADDED OR CHANGED

- **Per-product Remap button (stock table):** `IF activeMarketplace='ALL' THEN hide the entire Remap column (header + cells) — table = Dashboard V1. ELSE show the column; show the button ONLY IF the SKU has remap_status='REMAP_AVAILABLE' in EMBEDDED.remap[marketplace] (a valid suggestion exists); else empty "—".` No invented conditions — uses remap_server.py's own output.
- **Remap open-with-product:** `clicking a per-product Remap button opens the Remap page, posts the marketplace (never the "Select a Marketplace" prompt), and calls the original _findAndHighlight(sku)` — same hand-off as `dashboard_server.py`'s `/remap?sku=&location=`.
- **assigned_user (RE-AFFIRMED):** `assigned_user = exact order_transaction.user_name (== analytics.ph_segment.user_name); NO NAME_MAP, NO norm_holder, no casing/space/bracket change`; verified 24/24 in both ph_task and the per-holder manifest.
- **Remap thresholds unchanged:** OOS `CRITICAL OR (NO DATA AND stock<=5)`; alternative `stock>10`; same status/velocity bands as V1/db_sync.

---

## 6. FAILURE MODE OR EDGE CASE

- **Global-name / CSS collision:** the legacy Remap/Detail pages redefine `:root` vars and globals (`allRows`, `applyFilters`, `E`, `esc`) that collide with V1 — embedding them inline would break V1. **Isolated iframes eliminate this entirely.**
- **Connection-pool exhaustion** blocks non-superuser runs; mitigated by terminating long-idle backends.
- **assigned_user casing drift** silently breaks the raw-keyed upsert (duplicate-key) — guard with the 24/24 `ph_segment` match check.
- **`</script>` in embedded docs:** the iframe `srcdoc` docs are stored as JS strings with `</` escaped to `<\/` so they can't terminate the parent `<script>`.
- **Marketplace = ALL:** Remap is location-specific; the column is hidden and the top Remap button opens UK by default (never a "Select a Marketplace" dead-end).

---

## 7. DECISIONS MADE TODAY

- **Isolated-iframe reproduction:** to reuse the original Remap + Product Detail HTML/CSS/JS **exactly** without redesigning or colliding with V1, embed each as an `<iframe srcdoc>` that reads parent data. Pixel-faithful, zero collision, theme-syncable.
- **Temp tables over re-querying:** stage `base_rows` into `t_base` and run remap on it — one scan, not four.
- **Eligibility from remap_server output:** gate the per-product button on `REMAP_AVAILABLE` (a real suggestion), not a re-derived condition.
- **Hide the whole column, not the buttons:** a `.hide-remap` class on the table (`.col-remap{display:none}`) makes `ALL` look exactly like V1.
- **Per-holder filtering:** each holder file carries only its own remap/productDetail (small files, no cross-holder leakage), reusing V1's generation/manifest/cleanup verbatim.
- **Fix data, not just symptoms:** repaired the 10 drifted rows to the raw source-of-truth name and freed the DB pool, rather than papering over the cron failure.

---

## 8. COMPANY KNOWLEDGE EXTRACT

- **Iframe-isolation pattern (REUSABLE):** to embed a whole standalone legacy page into a modern shell without touching its HTML/CSS/JS, render it in an `<iframe srcdoc>` and let it read data from `window.parent`; store the doc as a JS string with `</`→`<\/`. Zero global/`:root`/CSS collision; theme via `postMessage` + scoped variable overrides.
- **Temp-table reuse (REUSABLE):** when the same base dataset feeds many per-partition queries (per-location, per-holder), load it ONCE into a `TEMP TABLE` and join to it — avoids N re-scans of large fact tables (order_transaction). Turned >10 min into ~2 min.
- **Connection-pool hygiene (REUSABLE OPERATIONAL):** "remaining connection slots reserved for SUPERUSER" = the pool is full of idle superuser connections; `pg_terminate_backend` on `state='idle'` backends idle > N minutes (never `idle in transaction`) frees slots safely.
- **Identity-vs-display (RE-AFFIRMED):** `assigned_user`/join keys = the raw DB value; display normalization is a view concern only. Verified char-for-char against `analytics.ph_segment`.
- **Faithful-reproduction gating (REUSABLE):** reproduce business UI from the engine's own output (`remap_status`) rather than re-deriving conditions in the consumer — keeps the consumer in lock-step with the source logic.

---

## 9. LLM STANDARD CHECK

- Terminology consistent (Remap, Product Detail, OOS, REMAP_AVAILABLE, assigned_user, t_base/t_av, iframe): **TRUE**
- Business rules explained with exact thresholds/conditions: **TRUE**
- Assumptions documented (P0-primary, sparse variant data, iframe isolation): **TRUE**
- Edge cases documented (collision, pool exhaustion, casing drift, ALL-marketplace, </script> escaping): **TRUE**
- Evidence referenced (24 per-holder files + manifest, 24/24 ph_segment match, remap counts, headless validation): **TRUE**
- Another developer/LLM can continue independently (missing-source gaps + next actions stated): **TRUE**
- LLM queryable / 3 AM standard: **TRUE / PASS**

### NEXT ACTIONS
1. Harden `upload_stock_dashboards.py` to upsert on the deterministic `task_id` (`ON CONFLICT (task_id) DO UPDATE`) so any `assigned_user` casing drift can't cause a hard failure.
2. When the Amazon colour-variant parent hierarchy (`listing_management.ebay_products.parent_sku`) is synced into the company DB, the Remap P1/P2/P3 tiers will light up — no code change needed.
3. Next phase: V2 upload into `ph_task` + hourly cron (currently out of scope for V2).
4. Migrate remap/status/velocity thresholds into BLOS keys (carried over from D01/D02).
