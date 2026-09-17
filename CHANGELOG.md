# CHANGELOG — Portfolio Stock Level Dashboard (PSLD)

> Milestone log. **PSLD phase** (standalone HTML pipeline, Jul 2026 →) is at the top;
> the original **OSPM phase** (Flask app, deliverables D01–D11, 27 May – 10 Jun 2026)
> follows. OSPM entries correspond to the day-wise records in
> [`docs/evidence/`](docs/evidence/); PSLD entries to [`daily_works_logs/`](daily_works_logs/).
> Format loosely follows [Keep a Changelog](https://keepachangelog.com/). Dates are absolute.

---

## PSLD phase — standalone HTML pipeline + Remap (Jul 2026 →)

### Dashboard V2 — Remap integration
- **Added** `dashboard-v2/` — the V1 stock dashboard **plus** a `remap` dataset
  (per UK/US/Germany out-of-stock → suggested in-stock alternative) and a `productDetail`
  dataset (per-SKU image/title/description/bullets/price card, reproducing
  `scripts/product_detail_card.py`).
- **Added** the `COALESCE(P0,P1,P2,P3)` remap ladder in `sql/dashboard_queries.sql`
  (`remap_dataset`), with **P0** = colour-code SKU matcher as the primary path (works
  without `parent_sku`); added `t_av_build` variant temp-table for performance.
- **Added** per-holder Dashboard V2 generation (Remap sidebar drops "All Holders" for
  individual files). V2 is **manual**; it does **not** upload to `ph_task`.

### Dashboard V1 — standalone stock dashboard (LIVE)
- **Added** `dashboard-v1/refresh_stock_dashboard.py` — reads the company PostgreSQL
  `order_management_copy` directly (psycopg2, no MySQL/Flask/MCP) and rewrites only the
  `DASHBOARD_DATA_START/END` block inside `stock_dashboard.html`. Reproduces the
  `db_sync.py` + `dashboard_server.py` business logic exactly.
- **Added** automatic per-Portfolio-Holder dashboard generation (one file per holder;
  new holders auto-added, leavers auto-removed) + `manifest.json`.
- **Added** `upload_stock_dashboards.py` — idempotent UPSERT of every dashboard into
  `tech_team_outputs.ph_task` (common → `Bietrick`; holders → **exact raw**
  `order_transaction.user_name`; `task_id = PSLD_<user>_stock_Dashboard-V1`).
- **Added** `run_hourly.sh` (self-locating path, `flock` single-run lock, full logging)
  and the hourly crontab entry.
- **Fixed** `run_hourly.sh` hardcoded old `Downloads/…` path after the project moved →
  now resolves its own directory.

---

## OSPM phase — Flask app (REQ-01, D01–D11)

---

## [D11] — 2026-06-10 — P0 colour-based remap + amazon-only sync + title fallback
- **Added** a P0 colour-variant CTE in `REMAP_QUERY` that matches siblings by base
  signature (strip 2-char colour suffix per `+`-component via `ARRAY_AGG`+`UNNEST`),
  same parts count, same holder, stock > 10 — works with **no** `parent_sku`. Runs
  before P1/P2/P3, merged by `COALESCE(p0,p1,p2,p3)`. Old logic preserved.
- **Changed** `product_detail()` to read `FROM dashboard_cache LEFT JOIN ebay_products`
  so no valid dashboard SKU returns "No product found" (fixes PLWERR detail card).
- **Added** `dashboard_cache.product_name` as a final title fallback; base-match colour
  borrowing implemented in `product_detail` (see D11 §3 Change 6 reconciliation note).
- **Changed** `sync_ebay_products` and `sync_ebay_product_titles` to `which_channel='amazon'`
  only — 18 eBay-only SKUs removed; no eBay/Shopify titles stored.
- Evidence: `docs/evidence/2026-06-10__sarujanan__ospm__REQ-01-D11.md`

## [D10] — 2026-06-09 — Remap data-quality investigation + title language fix
- **Added** site-priority ordering (UK=0/US=1/Germany=2/other=3) to `sync_ebay_products`
  dedup — UK English title wins over Spanish/Polish/Mexican titles.
- **Added** `site IN ('UK','US','Germany')` to `sync_ebay_products` Query 2 — removes
  Ireland "ghost" NULL-`mapped_sku` rows that created phantom NO_ALTERNATIVE OOS entries.
- **Changed** dedup `PARTITION BY TRIM(mapped_sku)` → `PARTITION BY mapped_sku` (restores
  MySQL index use); removed per-row `LOWER()` from the channel CASE.
- **Investigated** 3 reported NO_ALTERNATIVE SKUs → 1 code fix (Ireland ghost), 2 logged
  as upstream MySQL `parent_sku` data-quality items for the product manager.
- Evidence: `docs/evidence/2026-06-09__sarujanan__ospm__REQ-01-D10.md`

## [D09] — 2026-06-08 — Remap logic + parent-SKU selection + UI polish
- **Added** same-holder hard rule in the siblings CTE — 13 cross-holder remap
  suggestions eliminated (→ 0).
- **Added** 3-level parts-count priority (P1 same base_sku+parts, P2 same parts,
  P3 any sibling) so a parts=1 lamp no longer gets a parts=3 combo suggestion.
- **Changed** `amazon_variants` dedup to a score tuple
  `(site_rank, -same_parts_single_unit_count, has_color, has_parent)` — UK beats
  Ireland; multi-pack SKUs excluded from family-size count; non-NULL parent preferred.
- **Added** full product-name tooltip and improved metrics-card styling.
- **Added** `README.md` (project documentation).
- Evidence: [`docs/evidence/2026-06-08__sarujanan__ospm__REQ-01-D09.md`](docs/evidence/2026-06-08__sarujanan__ospm__REQ-01-D09.md)

## [D08] — 2026-06-05 — NULL mapped_sku fix + sync performance + verification
- **Changed** `sync_ebay_product_titles()` and `sync_amazon_variants()` to the
  two-query split pattern (no COALESCE/CASE on indexed columns) — restores MySQL
  index use on 33k–45k-row tables.
- **Fixed** `remap_suggestions()` to return real `MAX(synced_at)` instead of
  `datetime.utcnow()` — remap stale detection now fires correctly.
- **Fixed** `sendChat()` double `loadAllSummary()` call.
- **Verified** all four files line-by-line (post-change review tables).
- Evidence: `docs/evidence/2026-06-05__sarujanan__ospm__REQ-01-D08.md`

## [D07] — 2026-06-04 — SKU coverage audit + performance hardening + UI stability
- **Fixed** stale detection to use real server `synced_at`; F5 forces fresh fetch,
  navigation restores sessionStorage.
- **Changed** sync sequence so `dashboard_cache` lands at ~66s (was 156s).
- **Investigated** NULL-`mapped_sku` products invisible on dashboard (effective_sku
  fallback designed here, completed in D08). SKUs 3,608 → 5,732.
- Status: IN_PROGRESS, closed by D08.
- Evidence: `docs/evidence/2026-06-04__sarujanan__ospm__REQ-01-D07.md`

## [D06] — 2026-06-03 — Performance optimisation + Cloudflare fix + nav state
- **Changed** Cloudflare-tunnel dashboard load from ~4 min → ~1.3 s: gzip
  (compresslevel 6, ~87% reduction), `ThreadedConnectionPool(2,10)`, active-only
  marketplace load, combined `/api/all-summary`, lightweight `/api/remap-summary`.
- **Added** `sort_order SMALLINT` + composite index `idx_dc_loc_sort` — index-covered sort.
- **Added** sessionStorage cross-page cache + remap state restore + progressive rendering.
- Evidence: `docs/evidence/2026-06-03__sarujanan__ospm__REQ-01-D06.md`

## [D05] — 2026-06-02 — Title localisation + scroll UX + holder navigation
- **Added** master+display two-table pattern (`ebay_products` +
  `ebay_product_titles`) with `LEFT JOIN`+`COALESCE` — localisation never drops counts.
- **Added** sticky first/last remap columns; per-location critical badges.
- **Added** dashboard `?holder=` / `?marketplace=` URL pre-selection.
- Evidence: `docs/evidence/2026-06-02__sarujanan__ospm__REQ-01-D05.md`

## [D04] — 2026-06-01 — Remap correctness
- **Changed** remap sectioning to use `dashboard_status` (not `current_stock===0`).
- **Changed** `amazon_variants` join INNER → LEFT so no CRITICAL SKU is dropped
  (shows `NO_ALTERNATIVE`); added `IS NOT NULL` parent guard.
- **Removed** LOW status from remap (business rule: remap is a CRITICAL-only response).
- Evidence: `docs/evidence/2026-06-01__sarujanan__ospm__REQ-01-D04.md`

## [D03] — 2026-05-29 — Product detail card + full data sync
- **Added** `product_detail_card.py` (landscape comparison page).
- **Extended** `ebay_products` 4 → 12 columns; added `product_bullet_points`,
  `product_sub_images` (linked via `ebay_products.id = bullet_points.product_id`).
- **Changed** web layer to PostgreSQL-only reads (removed direct MySQL from remap).
- Evidence: `docs/evidence/2026-05-29__sarujanan__ospm__REQ-01-D03.md`

## [D02] — 2026-05-28 — Remap engine v1 + data-quality fixes
- **Added** `remap_server.py`, `amazon_variants` table, multi-CTE `REMAP_QUERY`.
- **Fixed** duplicate remap rows (e.g. ENC5693 ×8) — dedup to one row per
  `mapped_sku` at both sync and query (`DISTINCT ON`) levels.
- Evidence: `docs/evidence/2026-05-28__sarujanan__ospm__REQ-01-D02.md`

## [D01] — 2026-05-27 — Stabilisation + system migration
- **Fixed** wrong source tables — SKU count 42,505 → ~3,588
  (`inv_final_stock` → `centralizer.location_wise_inv_stock`; corrected order-item
  columns; MySQL `ph_cate_products` holder mapping over Excel).
- **Migrated** to `/opt/openclaw/stock_level/`, systemd unit, OpenClaw cron (every 20 min).
- Evidence: `docs/evidence/2026-05-27__sarujanan__ospm__REQ-01-D01.md`

---

_Maintainer: G. Sarujanan — LEDs One Operations. Current project code: `PSLD` (formerly `ospm`)._
