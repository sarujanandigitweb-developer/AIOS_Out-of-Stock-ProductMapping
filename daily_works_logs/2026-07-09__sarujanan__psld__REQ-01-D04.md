# SKILL FILE — DAILY KNOWLEDGE EXTRACTION
# DIGITWEB LK LTD · Daily Skill Increment System · v3.0

---

## MANDATORY METADATA BLOCK

| Field | Value |
|-------|-------|
| date | 2026-07-09 |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-02 — Dashboard V2 hardening: Product-Detail data fixes, location-aware titles, Remap navigation/UI |
| requirement_id | REQ-01 |
| deliverable_id | D04 |
| status | Completed |
| evidence_location | daily_task.tbl_psld_sarujanan (D04-A01..D04-A10) + daily_works_logs/2026-07-09__sarujanan__psld_daily-activities.csv + dashboard-v2/ (stock_dashboard.html, sql/dashboard_queries.sql, refresh_stock_dashboard.py, portfolio_holders/ 24 HTML + manifest.json) |
| blos_keys_used | none — remap thresholds (OOS<=5, alt>10) and status/velocity bands remain hardcoded, still flagged for BLOS migration |
| hardcoded_thresholds | remap OUT_OF_STOCK<=5, MIN_ALT_STOCK>10; status days CRITICAL<=7 / LOW<=21 / HEALTHY<=90; velocity waterfall 7/14/30>=7; title chain loc->UK->US->DE->global; table column widths (Product Name 32%) |
| three_am_standard | PASS |
| llm_queryable | TRUE |
| company_knowledge_candidate | TRUE |
| domain | Inventory \| Amazon \| Portfolio Stock Dashboard \| Remap \| Product Detail \| Database \| Frontend |
| User | PH Team |
| Benefit status | Pass — Product Detail now shows description/bullets/correct-language titles for ~5.8k previously blank SKUs; one canonical location-aware title chain across the whole dashboard; Remap navigation matches the original and the per-row Remap column was removed on request |

## File path (fill after saving):
# 2026-07-09__sarujanan__psld__REQ-01-D04.md

---

## 1. SYSTEM STATE

- Dashboard V2 was functionally complete (D03): the original Remap and Product Detail pages embedded as isolated iframes, per-holder generation, hourly-cron-free refresh, `assigned_user` raw and verified.
- Three latent defects remained, all invisible to the previous checks:
  1. `product_detail_dataset` picked **one "best" listing row by longest title** and read the *description* and the *bullet-points listing_id* from that same row — even though a SKU has one Amazon `listing_data` row **per marketplace** and those fields are populated on different rows.
  2. Only the **stock table** used `db_sync.get_title()`'s location-aware chain. The **Remap page** used `gtitle` (longest title across every locale, incl. Poland/France) and **Product Detail** used a fixed "best row" — so titles disagreed between pages.
  3. The stock table's Remap column (added in D03) inherited `table-layout:fixed` with `th:nth-child(1..10)` widths already summing to 100%.
- Product Detail also had no per-site title data embedded, so it could not be location-aware even in principle.

---

## 2. WHAT CHANGED TODAY

- **Product Detail data fix (`PCSN230FG`).** Reported as missing description + bullet points. Investigated the DB directly via MCP: the SKU has 5 Amazon rows (Poland/Belgium/France/Germany/UK, all ASIN `B0DRVJ4G2G`); only the **UK** row carries the description (1,070 chars) and the 5 bullets, but the **Poland** row wins the longest-title tiebreak. Rewrote `product_detail_dataset` so **each field is taken from the row that actually has it**, via its own ranking — `rn_desc` (description), `rn_bp` (the listing id that has bullets), `rn_price` (price/currency) — mirroring the `rn_img` pattern the image already used.
- **Location-aware title chain (single implementation).** Read-only audit first (verdict: PARTIALLY IMPLEMENTED / FAIL), then implemented the one canonical chain everywhere: `t_base` gained `uk_title/us_title/de_title` (the base query already returned them); `remap_dataset` replaced `gtitle` at **3 call-sites** (`product_name`, `variant_name`, `sibling_name`) with a `CASE %(location)s` COALESCE; `product_detail_dataset` now emits `gtitle/uk_title/us_title/de_title` and the card resolves at render time via `pickTitle()`. `get_title()` was already correct and was left untouched.
- **Remap navigation + UI (frontend only).** Top nav button now toggles **Remap ↔ Stock**; individual holder dashboards drop **All Holders** from the Remap sidebar (detected via `meta.portfolio_holder`); Stock → Remap preserves marketplace, holder, status and SKU; clicking a row's Remap opened the Remap page filtered to that SKU via the original `_findAndHighlight()`.
- **Remap column zero-width fix, then removal.** The column rendered at **0 px** (fixed layout, widths already 100%) — fixed by reproducing `dashboard_server.py`'s `th:nth-child(11){width:5%}` + Product Name `32% → 27%`, and the button gate was loosened from `REMAP_AVAILABLE` to **membership in the remap dataset**. The PH Team then judged the column unsuitable, so it was **removed from every dashboard**; the table is back to V1's 10 columns and the top nav Remap button remains the entry point.
- **Regeneration without touching data.** All 24 per-holder files were rebuilt from the updated template by **re-injecting each file's existing embedded data block** — no DB call, no data drift.

---

## 3. POSTGRESQL / MCP FINDING

- **`listing_data` is per-marketplace, not per-SKU.** One Amazon row per marketplace, all sharing the same `ref_id` (ASIN). `product_description`, `bullet_points` (via `product_id = listing_data.id`), `price` and `main_image_url` are populated on **different rows**. Any "pick one best row" strategy silently drops data.
- **Measured blast radius (whole Amazon catalogue, 43,062 SKUs):** the old query discarded a description that exists for **5,828 SKUs** and bullet points that exist for **5,608 SKUs**.
- **Titles:** `PCSN230FG` has Poland(200) > France(196) = Belgium(196) = Germany(196) > **UK(185)** — so "longest title" yields a **Polish** title, and there is **no US title** (proving the UK fallback path).
- **`base_product_dataset` already returned `uk_title/us_title/de_title/gtitle`** — no new title query was needed anywhere; `t_base` simply had to carry them.
- Connection pool again required clearing long-idle `postgres` backends before each refresh (same operational pattern as D03).

---

## 4. GAP FOUND

- **"Best row" selection is a data-loss pattern** whenever the source table is denormalised per marketplace/site. It failed silently: `display` and DOM checks passed while the data was absent.
- **Verifying `display !== 'none'` is not verifying visibility.** The Remap column had `display:table-cell` and **zero width** under `table-layout:fixed`; DOM button counts were non-zero while nothing was on screen. Only pixel geometry (`getBoundingClientRect()`) caught it.
- **Editor buffer overwrote the working file.** `stock_dashboard.html` was open in the IDE and a stale save rolled it back **after** a passing validation, silently reverting two edits while keeping earlier ones. Detected by comparing mtimes (common file newer than the holder files it had generated).
- Still outstanding: `sub_images` / Amazon `selected_variations` / `listing_url` have no source; parent-variant hierarchy (`amazon_variants.parent_sku`) still absent, so Remap P1/P2/P3 never fire.

---

## 5. VALIDATION RULE ADDED OR CHANGED

- **Per-field row selection (NEW, governing):** `for each SKU, take title/ASIN/status from the UK->US->Germany-preferred row; take description from the row with a non-empty description; take bullet points from the listing row that actually has bullets; take price/currency from a row with a real price; take the image from the row with an image.` Never a single "best" row.
- **One title chain (NEW, governing):** `title(loc) = COALESCE(loc_title, UK, US, DE, global)` with `Germany -> de,uk,us,global`, `US -> us,uk,de,global`, `UK|ALL -> uk,us,de,global` — identical in `get_title()` (stock table), `remap_dataset` SQL (Remap page + suggested card) and `pickTitle()` (Product Detail). There must never be two title rules in one dashboard.
- **Visibility acceptance (NEW):** `a column/element is "visible" only if getBoundingClientRect().width > 0` — `display !== 'none'` is insufficient under `table-layout:fixed`.
- **Remap entry point (CHANGED):** the per-row Remap column is removed on every dashboard; the Remap page is reached from the top nav button, which reads `Remap` on Stock and `Stock` on Remap.
- Thresholds, OOS logic, suggestion priority and calculations were **not** changed.

---

## 6. FAILURE MODE OR EDGE CASE

- **Silent data loss** when a per-marketplace source is collapsed to one row — the UI shows a blank section rather than an error.
- **Zero-width column** under `table-layout:fixed` when the existing `nth-child` widths already total 100%; the new column is present, focusable, and invisible.
- **Race on view entry:** posting `__rmpLoc` made the iframe call `selectLoc()`, which resets `activeHolder='ALL'` — and it fired twice (`onload` + timer), wiping the holder/status filters restored a moment earlier. Fixed by driving the location switch from the parent and applying filters once, after `activeLoc` settles.
- **Stale filter carry-over:** the Remap page kept a previous SKU search when reopened from the top button; cleared when no target SKU is supplied.
- **IDE clobbering:** a file open in an editor can silently revert agent edits; use idempotent, assert-checked patches and compare mtimes.

---

## 7. DECISIONS MADE TODAY

- **Fix the query, not the symptom:** rank each Product-Detail field independently rather than special-casing `PCSN230FG`.
- **One canonical title chain**, sourced from the columns `base_product_dataset` already returns — no second title query, no `MAX(title)`, no "longest title", no hardcoded UK.
- **Product Detail resolves the title at render time** (it holds one record per SKU serving every marketplace), so the per-site titles are embedded and `pickTitle()` applies the same chain as the SQL/Python.
- **Audit before editing:** ran a read-only title audit and reported PARTIALLY IMPLEMENTED before changing a line.
- **Ask, don't guess:** "remove the remap button" was ambiguous (top nav vs per-row); confirmed with the user before touching 24 files.
- **Remove the per-row Remap column entirely** once the PH Team judged it unsuitable, restoring V1's 10-column table.
- **Regenerate holder files by re-injecting their existing data block**, so a UI change never re-queries the DB or shifts the numbers.

---

## 8. COMPANY KNOWLEDGE EXTRACT

- **Denormalised-source rule (REUSABLE):** when a source table holds one row per marketplace/site/channel, resolve **each field from the row that actually contains it** (a per-field `row_number()` rank), never from a single "best" row chosen by an unrelated tiebreak such as title length. A "best row" tiebreak is a silent data-loss bug.
- **One rule, one place (REUSABLE):** a business rule expressed in three languages (SQL, Python, JS) must be traceable to one documented chain. Here: `db_sync.get_title()`'s `loc -> UK -> US -> DE -> global` reproduced identically in `remap_dataset`'s `CASE %(location)s` COALESCE and the card's `pickTitle()`.
- **Visibility != display (REUSABLE QA):** validate rendered UI with pixel geometry (`getBoundingClientRect`), not `getComputedStyle(...).display`. Under `table-layout:fixed`, a column whose siblings already claim 100% width renders at 0 px while reporting `display:table-cell`.
- **Idempotent assert-checked patches (REUSABLE):** when a file may be touched by an IDE or another process, apply changes with a script that asserts pre/post conditions and is safe to re-run, and verify by mtime that nothing rolled back.
- **UI-only regeneration (REUSABLE):** rebuild generated artefacts by re-injecting their existing data payload into the new template — decouples presentation changes from data refreshes and guarantees zero data drift.

---

## 9. LLM STANDARD CHECK

- Terminology consistent (per-marketplace listing rows, title chain, rn_desc/rn_bp/rn_price, pickTitle, remap dataset membership): **TRUE**
- Business rules explained with exact chains/conditions: **TRUE**
- Assumptions documented (one record per SKU in Product Detail, render-time title resolution): **TRUE**
- Edge cases documented (zero-width column, selectLoc race, stale search, IDE clobber, silent data loss): **TRUE**
- Evidence referenced (5,828 desc / 5,608 bullets recovered; 97%/98%/99% coverage; UK/US/Germany title matrix; 10-column table; 0 JS errors): **TRUE**
- Another developer/LLM can continue independently (missing sources + next actions stated): **TRUE**
- LLM queryable / 3 AM standard: **TRUE / PASS**

### NEXT ACTIONS
1. Next phase: V2 upload into `tech_team_outputs.ph_task` + hourly cron (still out of scope).
2. Harden `upload_stock_dashboards.py` to upsert on the deterministic `task_id` (carried from D03).
3. When `listing_management.ebay_products.parent_sku` is synced, Remap P1/P2/P3 light up with no code change.
4. Migrate remap/status/velocity thresholds into BLOS keys (carried from D01–D03).
5. Add the pixel-geometry visibility assertions to a reusable headless validation script.
