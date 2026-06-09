---
date: 2026-06-01
developer: Sarujanan
project: LEDs One Stock Level Dashboard + Remap Automation
project_code: ledsone
phase: Phase 2 — Build
requirement_id: REMAP-01
deliverable_id: D04
status: COMPLETE
evidence_location: /opt/openclaw/stock_level/scripts/
blos_keys_used:
  - dash_status (CRITICAL / LOW / HEALTHY / OVERSTOCKED / NO DATA)
  - days_remaining threshold: CRITICAL <= 7 days
  - days_remaining threshold: LOW <= 21 days
  - days_remaining threshold: OVERSTOCKED >= 90 days
  - MIN_ALT_STOCK = 10
  - OUT_OF_STOCK_THRESHOLD (previously undefined — now documented)
hardcoded_thresholds:
  - CRITICAL_DAYS = 7
  - LOW_DAYS = 21
  - OVERSTOCKED_DAYS = 90
  - MIN_ALT_STOCK = 10
  - holder_tag fixed width = 105px
  - col-hdr grid = 155px 1fr 52px 140px 70px 70px 110px 105px 68px
three_am_standard: PASS
llm_queryable: YES
company_knowledge_candidate: YES
domain: inventory, marketplace, ecommerce
---

# REMAP-01-D04 — Remap Correctness: Section Logic, JOINs, LOW Exclusion

## 1. SYSTEM STATE

Before today's session began:

- Dashboard server (dashboard_server.py) was operational on port 8080 serving UK/US/Germany marketplace stock data from PostgreSQL.
- Remap server (remap_server.py) was returning CONFIG_PATH undefined runtime errors on startup.
- Dashboard JS contained a variable name typo (activeMarket vs activeMarketplace) causing RenderTable failures.
- The product detail comparison page (product_detail_card.py) existed but had no side padding, a fixed narrow image gallery, and no pagination for images beyond 13.
- Remap server SQL was using INNER JOIN on amazon_variants (av_deduped), which silently excluded CRITICAL SKUs that had no amazon_variants entry.
- Remap page JS was splitting sections using current_stock === 0 instead of dashboard_status, causing CRITICAL products with stock > 0 but days_remaining <= 7 to appear in wrong section.
- LOW stock products were being shown with a Remap button — incorrect per business logic.
- Holder badge widths were inconsistent (variable width based on name length).

---

## 2. WHAT CHANGED TODAY

### Change 1 — CONFIG_PATH undefined fix (remap_server.py)

The constant CONFIG_PATH was used in _load_config() but was accidentally removed in a prior edit session. Added it back:

CONFIG_PATH = os.environ.get("DASHBOARD_CONFIG", "/opt/openclaw/stock_level/config/stock_dashboard.yaml")

This was a silent startup failure — the server would crash on first config load attempt.

### Change 2 — activeMarket typo fix (dashboard_server.py)

Line 1026 referenced activeMarket but the declared variable throughout the file is activeMarketplace. This caused a ReferenceError that prevented renderTable() from executing, showing "Error loading data" on the dashboard page. Fixed to:

activeMarketplace === 'ALL' || activeMarketplace === 'All Marketplaces' ? 'UK' : activeMarketplace

### Change 3 — Remap button hidden for All Marketplaces (dashboard_server.py)

Business rule: stock remapping is location-specific. When "All Marketplaces" is selected, the remap column must not be shown. Implemented three display states:

| Marketplace selected | SKU status | Button shown |
|---|---|---|
| ALL | any | select location (grey hint) |
| UK / US / Germany | CRITICAL | Remap button → /remap?sku=X&location=Y |
| UK / US / Germany | LOW / HEALTHY / other | — dash |

### Change 4 — LOW stock no longer shows remap button (dashboard_server.py)

Business rule confirmed: LOW stock (days 8-21) is valid stock. Remap is only triggered automatically when status reaches CRITICAL. Removed LOW from remap button condition. Only CRITICAL status shows Remap button now.

### Change 5 — Remap SQL JOIN changed from INNER to LEFT JOIN (remap_server.py)

Root cause of missing CRITICAL products: the oos CTE used INNER JOIN on av_deduped (amazon_variants). Any SKU without an amazon_variants entry was silently excluded from the remap result set entirely — it would not appear in either CRITICAL or NO DATA sections. Changed to LEFT JOIN so all CRITICAL SKUs appear regardless of variants table coverage. These show remap_status = 'NO_ALTERNATIVE'.

Also added null guard on best_sibling join:

LEFT JOIN best_sibling b
       ON o.parent_sku IS NOT NULL
      AND b.parent_sku  = o.parent_sku
      AND b.sibling_sku != o.sku

### Change 6 — Remap page sections now use dashboard_status (remap_server.py)

The renderContent JS was splitting CRITICAL vs NO DATA sections using current_stock === 0. This was wrong — a product can have stock=3 but be CRITICAL because days_remaining <= 7. Fixed: API now returns dashboard_status field, and JS splits using r.dashboard_status === 'CRITICAL'. Sections:

- CRITICAL section: dashboard_status = 'CRITICAL'
- NO DATA — Zero Stock section: dashboard_status = 'NO DATA' AND stock = 0

### Change 7 — LOW removed from remap query (remap_server.py)

REMAP_QUERY WHERE clause confirmed to only include:

- dash_status = 'CRITICAL'
- OR (dash_status = 'NO DATA' AND stock = 0)
LOW is not in the remap query. Business logic verified correct.

### Change 8 — Holder badge fixed width (remap_server.py)

All holder badges (holder-tag CSS) changed to fixed width: 105px / min-width: 105px / max-width: 105px with justify-content: center and text-overflow: ellipsis. This ensures visual alignment across all rows regardless of holder name length.

### Change 9 — Grid column alignment fix (remap_server.py)

.prod-card and .col-hdr grid-template-columns were different, causing all data cells to be offset from their headers. Unified to:

grid-template-columns: 155px 1fr 52px 140px 70px 70px 110px 105px 68px;

### Change 10 — Product detail page improvements (product_detail_card.py)

- Side padding increased to 16px on both edges
- Hero header redesigned with two-line layout: remap review badge + SKU chips on top line, project name sub-line below
- Image column fixed to 220px width (was fluid, causing right panel to shrink)
- Gallery thumbnails fixed at 48x48px using repeat(3, 48px) instead of repeat(3, 1fr)
- Pagination added to image gallery: max 13 thumbnails per page, prev/next buttons with page indicator
- Selected location highlighted in stock grid with sky-blue border glow and "Selected" label
- Panel gap and margins added: 10px gap between panels, 16px from screen edges

### Change 11 — Professional loading states added (both servers)

- Dashboard: showSkeleton() renders 12 animated shimmer rows while data loads, fade-in on success, retry button on error
- Remap: spinning ring + "Fetching remap data..." label + 8 skeleton cards, fade-in-up on success, retry button on error

---

## 3. POSTGRESQL / MCP FINDING

- sku_status table uses dash_status column (STRING) with values: 'CRITICAL', 'LOW', 'HEALTHY', 'OVERSTOCKED', 'NO DATA'
- ph_mapping table maps each SKU to a holder_name. Rows with holder_name = 'UNASSIGNED' are explicitly excluded from remap
- av_deduped (amazon_variants) is a deduplicated view of amazon variant data. NOT all SKUs have entries — this is expected. The INNER JOIN assumption in the remap query was incorrect.
- best_sibling CTE joins on parent_sku — SKUs without amazon_variants have NULL parent_sku, which caused the join to match unexpected rows without the IS NOT NULL guard.
- ebay_products table uses LEFT JOIN correctly — not all SKUs have eBay listings.

---

## 4. GAP FOUND

- OUT_OF_STOCK_THRESHOLD was referenced in a comment in remap_server.py (line 19-20) but never defined as a constant. This caused Pylance to report undefined variable. Added definition.
- No formal BLOS table governs the CRITICAL_DAYS, LOW_DAYS, or OVERSTOCKED_DAYS thresholds. These are currently hardcoded in compute_status() in dashboard_server.py and duplicated in the REMAP_QUERY SQL. If thresholds change, both locations must be updated.
- The Avg/Day column was added to the remap table but NO DATA rows show "—" because velocity is undefined for zero-stock products with no sales history. No fallback logic defined for this case.
- holder_tag width of 105px is hardcoded — if a holder name exceeds ~14 characters it will truncate with ellipsis. No BLOS key governs this display width.

---

## 5. VALIDATION RULE ADDED OR CHANGED

**Remap Display Rule:**

IF marketplace_selected = 'ALL'
THEN hide remap column entirely (show "select location" hint)

IF marketplace_selected IN ('UK', 'US', 'Germany')
AND sku_status = 'CRITICAL'
THEN show Remap button linking to /remap?sku={sku}&location={location}

IF marketplace_selected IN ('UK', 'US', 'Germany')
AND sku_status IN ('LOW', 'HEALTHY', 'OVERSTOCKED', 'NO DATA')
THEN show dash (—) in remap column

**Remap Section Classification Rule:**

IF dashboard_status = 'CRITICAL'
THEN place product in CRITICAL section of remap page

IF dashboard_status = 'NO DATA' AND current_stock = 0
THEN place product in NO DATA — Zero Stock section

Products with LOW status are excluded from remap query entirely

---

## 6. FAILURE MODE OR EDGE CASE

- A SKU can have stock > 0 and still be CRITICAL (e.g., stock=3, days_remaining=4). The old JS check current_stock === 0 would have misclassified this as NO DATA. Now fixed using dashboard_status field.
- If ph_mapping has no entry for a SKU, it is excluded from remap (JOIN not LEFT JOIN on ph_mapping is intentional — a SKU without a holder is unmanageable for remap decisions).
- If a holder name is longer than approximately 14 characters, the holder badge will truncate with ellipsis. No visual warning is given.
- The best_sibling CTE could produce cross-SKU matches if parent_sku is NULL and another SKU also has NULL parent_sku — the IS NOT NULL guard prevents this.

---

## 7. DECISIONS MADE TODAY

- Decided to keep INNER JOIN on ph_mapping (not change to LEFT JOIN) because SKUs without a holder assignment cannot be actioned for remap — business agreed.
- Decided to exclude LOW status from remap entirely (both SQL query and dashboard button). Business confirmed: remap is only a CRITICAL response, not a LOW precaution.
- Decided to add dashboard_status to the API response dict rather than re-deriving it in JS, to ensure single source of truth aligned with dashboard_server.py compute_status() logic.
- Decided to use fixed pixel widths for gallery thumbnails (48x48) instead of responsive 1fr to maintain visual consistency across both product panels.

---

## 8. COMPANY KNOWLEDGE EXTRACT

**Pattern: Dashboard logic is always priority source of truth for remap.** The remap server must not implement its own status classification. It must consume the same computed values (dash_status, days_remaining) that the dashboard already calculates. If remap re-derives status independently, drift occurs.

**Pattern: LEFT JOIN on optional enrichment tables, INNER JOIN on mandatory mapping tables.**

- amazon_variants → optional enrichment → LEFT JOIN
- ph_mapping (holder assignment) → mandatory for business action → INNER JOIN
- ebay_products → optional enrichment → LEFT JOIN

**Pattern: Any column used to split UI sections must come from the server response, not be re-derived in the browser.** The browser does not have access to the full classification waterfall. Always return the computed classification field in the API response.

**Threshold governance gap:** CRITICAL_DAYS=7, LOW_DAYS=21, OVERSTOCKED_DAYS=90 are hardcoded in two places (Python and SQL). These should be moved to a BLOS configuration table and referenced by both the dashboard and remap query. Until that migration, any threshold change requires updates in both files.

---

## 9. LLM STANDARD CHECK

| Check | Status |
|---|---|
| Terminology consistent with dashboard_server.py | YES |
| Business rules clearly explained | YES |
| Assumptions documented | YES |
| Edge cases included | YES |
| Evidence location referenced | YES |
| Another developer can continue independently | YES |
| File is queryable by LLM systems | YES |
| BLOS governance gaps identified | YES |
| 3AM Standard | PASS |
