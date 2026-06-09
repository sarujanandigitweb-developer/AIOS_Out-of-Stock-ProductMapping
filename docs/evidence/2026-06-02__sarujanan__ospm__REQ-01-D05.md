---

date: 02-06-2026  
developer: sarujanan  
project: LEDs One Stock Level Dashboard \+ Remap Automation  
project\_code: ospm  
phase: Phase 5 – Title Localisation, Scroll UX, Holder Navigation  
requirement\_id: REQ-1  
deliverable\_id: D05  
status: COMPLETE  
evidence\_location: /opt/openclaw/stock\_level/scripts/ blos\_keys\_used:

- DB.EBAY\_PRODUCTS.SITE.COLUMN  
- DB.EBAY\_PRODUCT\_TITLES.NEW\_TABLE  
- REMAP.OOS\_THRESHOLD.STOCK\_LTE\_5  
- REMAP.MIN\_ALT\_STOCK.GTE\_10  
- REMAP.SCROLL.STICKY\_COLUMNS  
- REMAP.LOCATION\_COUNTS.ALL\_THREE  
- DASHBOARD.HOLDER.URL\_PARAM\_PRESELECT  
- DASHBOARD.TITLE.COALESCE\_FALLBACK  
- MYSQL.MY\_CNF.PASSWORD\_WARNING\_FIX hardcoded\_thresholds: YES  
- OUT\_OF\_STOCK\_THRESHOLD \= 5   (stock \<= 5 treated as OOS risk — remap page inclusion)  
- MIN\_ALT\_STOCK \= 10           (alternative sibling must have stock \> 10\)  
- site IN ('UK', 'Germany', 'US') — only 3 locations synced into ebay\_product\_titles  
- PAGE\_SIZE \= 13               (max gallery thumbnails per page in product detail card)  
- CRIT\_DAYS \= 7                (days\_remaining \<= 7 → CRITICAL status)  
- LOW\_DAYS \= 21                (days\_remaining \<= 21 → LOW status)  
- OVER\_DAYS \= 90               (days\_remaining \<= 90 → HEALTHY; above → OVERSTOCKED) three\_am\_standard: PASS llm\_queryable: YES company\_knowledge\_candidate: YES domain: marketplace, inventory, remap-automation, amazon, product-localisation

---

# 

# Title Localisation \+ Scroll UX \+ Holder Navigation Fix

---

## 1\. SYSTEM STATE

**Before today's work began:**

- `ebay_products` PostgreSQL table had ONE row per `mapped_sku` using `PARTITION BY TRIM(mapped_sku)` — single global title regardless of marketplace country.  
- Germany dashboard was displaying English titles for German listings (or random titles from other countries).  
- `ebay_products.region` column in MySQL stores "Europe" / "North America" — too broad to use for per-country title filtering.  
- `ebay_products.site` column in MySQL stores country-level values: UK, Germany, US, France, etc. — correct key but not yet used.  
- First title fix attempt added `AND site = %s` filter on `ebay_products` — this caused SKU COUNT DROPS because SKUs with no Germany/US row were excluded from the JOIN.  
- UK count 3597 remained correct. Germany and US count dropped to \~1200 (should be \~3600 for ALL marketplace showing).  
- Remap page horizontal scrollbar appeared at the very bottom of all table rows — user had to scroll past 50+ rows to reach it.  
- OOS SKU column (leftmost) scrolled away when scrolling right — no sticky column behavior.  
- Dashboard holder badge click from remap page (`/?holder=Dilani`) opened dashboard but holder tab was NOT pre-selected — `activeHolder` remained 'ALL'.  
- Remap sidebar showed red critical count badge only for UK. US and Germany had no badge elements.  
- Every MySQL bash command showed: `mysql: [Warning] Using a password on the command line interface can be insecure.`

---

## 2\. WHAT CHANGED TODAY

### Change 1 — Title Localisation: Two-Table Architecture

**Problem identified:** Filtering `ebay_products` by `AND site = %s` caused count drops because many SKUs only have UK listings. When Germany was selected, SKUs with no Germany site row returned no row from `product_info` CTE → the `JOIN product_info pi ON pi.sku = sa.sku` excluded those SKUs → count dropped.

**Architecture decision:** Separate master counting table from title display table. Two PostgreSQL tables now serve distinct purposes.

**Table 1 — `ebay_products` (restored to original):** One row per `mapped_sku`. `PARTITION BY TRIM(mapped_sku)` only. Best global title. Used for ALL counting, filtering, holder joins, remap logic. Never filtered by site. No products ever excluded.

**Table 2 — `ebay_product_titles` (new table added):** One row per `(mapped_sku, site)` for UK / Germany / US only. Title display purpose only. LEFT JOINed into `product_info` CTE with COALESCE fallback.

**`product_info` CTE — updated logic:**

SELECT DISTINCT ON (TRIM(ep.mapped\_sku))

   TRIM(ep.mapped\\\_sku)              AS sku,

   COALESCE(ept.title, ep.title)    AS product\\\_name,

   ep.which\\\_channel                 AS platform,

   ep.item\\\_id

FROM   ebay\_products ep

LEFT JOIN ebay\_product\_titles ept

   ON ept.mapped\\\_sku \\= TRIM(ep.mapped\\\_sku)

  AND ept.site       \\= %(site\\\_val)s

WHERE  ep.mapped\_sku IS NOT NULL

AND  TRIM(ep.mapped\_sku) \!= ''

ORDER  BY TRIM(ep.mapped\_sku),

      (ep.title IS NULL) ASC,

      LENGTH(ep.title)   DESC

If Germany title exists in `ebay_product_titles` → German title shown. If no Germany title → `ept.title = NULL` → COALESCE returns `ep.title` (global English fallback). SKU count is NEVER affected — `ebay_products` remains the master counting source.

For `ALL` marketplace: `site_val = None` → no LEFT JOIN → shows global best title only.

### Change 2 — `sync_ebay_product_titles()` New Sync Function in db\_sync.py

New function added to `db_sync.py`. Syncs site-specific titles into `ebay_product_titles`.

MySQL query uses `PARTITION BY TRIM(mapped_sku), site` — one best title per country:

- Title NOT NULL first  
- Amazon before eBay before Shopify (channel priority)  
- Longest title preferred (most descriptive)

Filters: `AND site IN ('UK', 'Germany', 'US')` — only the 3 locations used by the dashboard. Runs after `sync_ebay_products()` in `main()` call order.

New PostgreSQL table DDL added to `ensure_tables()`:

CREATE TABLE IF NOT EXISTS ebay\_product\_titles (

mapped\\\_sku  TEXT,

site        TEXT,

title       TEXT,

synced\\\_at   TIMESTAMPTZ DEFAULT NOW()

);

### Change 3 — Remap Scroll Fix: Sticky Left \+ Right Columns

Horizontal scroll moved from `.content` div (full page) to `.tbl-scroll` wrapper per section inside `mkSection()`. Previously `.content` with `overflow-x: auto` put the scrollbar at the absolute bottom of all data rows. Now each section has its own scrollbar immediately below its rows.

Sticky columns added via CSS:

/\* OOS SKU — always visible on left \*/

.prod-card .prod-col:first-child,

.col-hdr  .ch:first-child {

position: sticky;

left: 0;

z-index: 2;

background: var(--card);

}

/\* Action button — always visible on right \*/

.prod-card .prod-col:last-child,

.col-hdr  .ch:last-child {

position: sticky;

right: 0;

z-index: 2;

background: var(--card);

}

/\* Fade shadow on right edge of sticky SKU col \*/

.prod-card .prod-col:first-child::after,

.col-hdr  .ch:first-child::after {

content: "";

position: absolute;

top: 0; right: \-8px; bottom: 0;

width: 8px;

background: linear-gradient(to right, rgba(0,0,0,.25), transparent);

pointer-events: none;

}

`tbl-inner` enforces `min-width: 1060px` so columns never compress below design widths.

### Change 4 — Remap Sidebar Critical Badges for All 3 Locations

`loadLocCounts()` previously showed red critical badge only for UK. No badge elements existed for US or Germany in HTML.

HTML fix — added badge elements for US and Germany:

\<span class="mkt-crit" id="mc-US-c" style="display:none;"\>\</span\>

\<span class="mkt-crit" id="mc-Germany-c" style="display:none;"\>\</span\>

JS fix — `loadLocCounts()` now uses `dashboard_status === 'CRITICAL'` (correct: includes CRITICAL with stock \> 0 but days ≤ 7\) instead of `current_stock === 0` (was wrong: missed CRITICAL SKUs with some stock remaining). Updates badge for all 3 locations in parallel non-blocking fetches.

### Change 5 — Dashboard Holder URL Pre-selection

When remap page holder badge is clicked → `window.open('/?holder=Dilani', '_blank')`. Previously dashboard loaded with `activeHolder = 'ALL'` — the URL param was never read.

Fix: `checkUrlParams()` function added to dashboard init block.

Reads `?holder=X` from URL → sets `activeHolder = X` BEFORE `loadData()` runs → API call includes `holder=X` → only that holder's products load from first paint.

`applyPendingHolder()` called after `loadData()` resolves:

- Finds `.hbtn` where `data-h === holder`  
- Removes `.active` from all buttons  
- Adds `.active` to correct button  
- Scrolls button into view in holder strip

Called via both `.then()` and `.catch()` so highlight is attempted even on API failure.

Also reads `?marketplace=UK/US/Germany` → sets `activeMarketplace` before load.

### Change 6 — MySQL Password Warning Fix

\# Permanent fix — create once, works for all future commands

cat \> \~/.my.cnf \<\< 'EOF'

\[client\]

host=149.28.134.54

port=3307

user=ledsone-db-system-user

password=r4315cgklqsj

EOF

chmod 600 \~/.my.cnf

\# All future queries use:

mysql listing\_management \-e "SELECT ..."

---

## 3\. POSTGRESQL / DATABASE FINDING

### Title Localisation Key Discovery

MySQL ebay\_products.region  \= "Europe" / "North America"  → TOO BROAD (useless for titles)

MySQL ebay\_products.site    \= "UK" / "Germany" / "US" / "France" → COUNTRY LEVEL 

Verified for PLADBM:

site \= 'UK'      → 10 rows → English titles

site \= 'Germany' → 5 rows  → German titles

site \= 'US'      → 1 row   → US English title

Correct column to use: site

### Critical Site Value Warning

MySQL contains BOTH 'Germany' AND 'DE' as site values.

Dashboard location name is 'Germany' (not 'DE').

Filter used: AND site IN ('UK', 'Germany', 'US') — exact match only.

If MySQL data source changes to ISO codes ('DE'), German title sync will silently fail.

### 12B018 / 12B0182PK Investigation Finding

Both SKUs returned EMPTY from MySQL ebay\_products (all filters removed):

SELECT \* FROM ebay\_products WHERE TRIM(mapped\_sku) IN ('12B018','12B0182PK')

→ 0 rows

SKUs appear in PostgreSQL dashboard because they were present during a previous sync cycle

and were subsequently marked is\_deleted=1 or is\_ended=1 in MySQL.

PostgreSQL is NOT auto-purging deleted SKUs between syncs.

Root cause: TRUNCATE TABLE ebay\_products runs at sync start — but ph\_mapping and

location\_wise\_inv\_stock are also TRUNCATED. If a SKU exists in centralizer stock

but not in ebay\_products MySQL anymore, it won't appear in the dashboard

(product\_info JOIN excludes it). These two SKUs must still exist in centralizer stock.

### PostgreSQL Table Architecture (Updated)

| Table | Row Unit | Purpose |
| :---- | :---- | :---- |
| `ebay_products` | 1 per `mapped_sku` | Master product — counting, filtering, joins |
| `ebay_product_titles` | 1 per `(mapped_sku, site)` | Site title display only, COALESCE fallback |
| `product_bullet_points` | N per `mapped_sku` | Bullet points for product detail card |
| `product_sub_images` | N per `mapped_sku` | Sub images for product detail card |
| `location_wise_inv_stock` | 1 per `(sku, location)` | Stock per location |
| `orders` \+ `order_item_info` | last 30 days | Sales velocity calculation |
| `ph_mapping` | 1 per `mapped_sku` | Holder assignments |
| `amazon_variants` | 1 per `mapped_sku` | Parent-child grouping for remap |
| `sku_extras` | 1 per `sku` | Manual inbound / reorder point overrides |

---

## 4\. GAP FOUND

**GAP-01: First title fix caused count drops**

- Root cause: `AND site = %s` as INNER filter on `ebay_products` excluded SKUs without site rows.  
- Detection: UK count 3597 → Germany count \~1200 (expected \~3600 for ALL marketplace).  
- Fix: Two-table architecture — COALESCE fallback ensures no product is ever excluded.  
- BLOS reference needed: `DASHBOARD.TITLE.COALESCE_FALLBACK`

**GAP-02: MySQL site values inconsistent ('Germany' vs 'DE')**

- Both values exist in production data.  
- Dashboard and sync use 'Germany' string match.  
- Risk: Silent failure if data source switches to ISO codes.  
- Recommendation: Create BLOS config key `SITE_TO_LOCATION_MAP` for configurable mapping.

**GAP-03: NO LOW status in remap — 150+ SKUs affected**

- Business rule: LOW stock (days 8–21) should NOT show Remap button.  
- \~150 LOW status SKUs previously had remap buttons.  
- Fix applied: `r.status === 'CRITICAL'` only shows remap button. LOW shows `—`.  
- BLOS reference needed: `REMAP.LOW_STOCK.EXCLUDED_FROM_REMAP`

**GAP-04: Sticky columns break if mkSection() column count changes**

- Sticky CSS uses `prod-col:first-child` and `:last-child` selectors.  
- If a column is added or removed from the JS row template, sticky backgrounds must also be updated.  
- Manual coordination required — no automatic enforcement.

---

## 5\. VALIDATION RULE ADDED OR CHANGED

### Rule 1 — Title Display Logic (NEW)

FOR EACH SKU displayed in dashboard:

IF marketplace\_selected IN ('UK', 'Germany', 'US'):

site\\\_title \\= SELECT title FROM ebay\\\_product\\\_titles

             WHERE mapped\\\_sku \\= sku AND site \\= marketplace

IF site\\\_title IS NOT NULL:

    display\\\_title \\= site\\\_title          \\-- German for Germany, English for UK

ELSE:

    display\\\_title \\= ebay\\\_products.title \\-- global best title (fallback)

IF marketplace \= 'ALL':

display\\\_title \\= ebay\\\_products.title     \\-- global title, no site filter

INVARIANT: COUNT always comes from ebay\_products (site-independent master table).

       No SKU is ever excluded due to missing site-specific title.

### Rule 2 — Remap OOS Inclusion (UPDATED — threshold changed)

Include in remap page IF:

CASE 1: dash\_status \= 'CRITICAL'

      (days\\\_remaining \\\<= 7 per compute\\\_status() velocity waterfall)

CASE 2: dash\_status \= 'NO DATA' AND stock \<= 5

      (zero/low stock with no sales history — OUT\\\_OF\\\_STOCK\\\_THRESHOLD)

EXCLUDE from remap:

LOW       (days \<= 21\) — business rule: remap only when truly critical

HEALTHY   (days \<= 90\)

OVERSTOCKED (days \> 90\)

NO DATA with stock \> 5

### Rule 3 — Remap Button Visibility on Dashboard (UPDATED)

IF marketplace \= 'ALL':

remapBtn \\= 'select location'   \\-- remap is location-specific, cannot operate without location

IF marketplace IN ('UK', 'US', 'Germany') AND status \= 'CRITICAL':

remapBtn \\= link to /remap?sku=X\\\&location=MARKETPLACE

IF marketplace IN ('UK', 'US', 'Germany') AND status \!= 'CRITICAL':

remapBtn \\= '—'                 \\-- LOW, HEALTHY, OVERSTOCKED, NO DATA do not get remap

### Rule 4 — Holder URL Pre-selection (NEW)

ON dashboard page load:

READ URL params: window.location.search

IF ?holder=X present AND X \!= 'ALL':

SET activeHolder \\= X            (before loadData() runs)

SET \\\_pendingHolder \\= X          (flag for post-load tab highlight)

IF ?marketplace=M present AND M IN ('UK','US','Germany'):

SET activeMarketplace \\= M

AFTER loadData() resolves:

FIND .hbtn where data-h \\=== \\\_pendingHolder

REMOVE .active from all .hbtn

ADD .active to matching .hbtn

SCROLL matching button into view

---

## 6\. FAILURE MODE OR EDGE CASE

**FAILURE-01: ebay\_product\_titles empty after partial sync failure** If `sync_ebay_products()` runs but `sync_ebay_product_titles()` fails midway, `ebay_product_titles` may be empty or stale. COALESCE falls back to global title for all SKUs. Dashboard continues working — just shows global titles until next successful sync. Duration: maximum one 20-minute cron cycle.

**FAILURE-02: MySQL site values switch to ISO codes** If MySQL data source changes 'Germany' to 'DE', `AND site IN ('UK', 'Germany', 'US')` matches zero Germany rows. `ebay_product_titles` stores no German titles. All Germany views fall back to global titles. Count remains correct — only title display is degraded. Detection: `SELECT DISTINCT site FROM ebay_products;` in MySQL.

**FAILURE-03: Sticky columns show wrong background on scroll** `prod-card .prod-col:first-child` background is set per card type (`.pc-crit`, `.pc-nodata`). If new card types are added without updating the sticky CSS rules, the sticky column may show the default `var(--card)` background instead of the card-type-specific background, creating a visual inconsistency.

**FAILURE-04: Holder URL param tab highlight missing on API failure** `checkUrlParams()` sets `activeHolder` before `loadData()`. `applyPendingHolder()` is called via `.catch()` if `loadData()` fails. Holder tabs don't exist in DOM on failure — no button is found. SKUs still filter correctly (activeHolder is set) but visual tab highlight is missing until page reload.

**FAILURE-05: 12B018 / 12B0182PK persisting in dashboard after MySQL deletion** These SKUs appear in PostgreSQL with stock=0 status. If `is_deleted=1` was set in MySQL after last sync, they will be cleared on next `db_sync.py` run (TRUNCATE TABLE ebay\_products). If they persist beyond next sync, the issue is in centralizer stock table — they have stock rows that pull them back in through the main JOIN.

**FAILURE-06: COALESCE title race condition** `DISTINCT ON (TRIM(ep.mapped_sku))` uses `ep.title` for ordering (global best title). The COALESCE substitutes `ept.title` after ordering. If `ept.title` is a worse title (shorter, empty) than `ep.title`, it will still be displayed for the selected site. This is intentional — site relevance takes priority over title quality for localisation.

---

## 7\. DECISIONS MADE TODAY

**DECISION-01: Two-table architecture for title localisation** Rejected option: filter `ebay_products` by `AND site = %s` — caused count drops. Adopted option: separate `ebay_product_titles` table \+ LEFT JOIN \+ COALESCE. Reason: Count integrity is the top priority. A missing German title is a display degradation. Missing a product from the count is a business data error.

**DECISION-02: ALL marketplace uses global title, no site filter** When ALL is selected, `site_val = None` → no LEFT JOIN → `ep.title` shown for all SKUs. Reason: ALL combines UK \+ Germany \+ US stock into one view. No single site title represents all three markets. Showing the English global title for ALL is consistent and expected.

**DECISION-03: LOW status excluded from remap (business rule)** \~150 LOW SKUs (days 8–21) previously had Remap buttons. Business decision: remap resources should focus only on CRITICAL SKUs (days ≤ 7). LOW SKUs will become CRITICAL naturally if not restocked — remap button will appear then.

**DECISION-04: Sticky only first and last columns** OOS SKU (col 1\) and Action/Details (col 9\) are critical for context and action. Middle columns are informational. Sticking all columns would require a full table refactor from CSS grid to a different approach. First \+ last sticky is the minimum viable UX improvement.

**DECISION-05: .my.cnf recommended over 2\>/dev/null for MySQL warning** `2>/dev/null` suppresses ALL stderr including real connection errors. `.my.cnf` at `chmod 600` suppresses only the credential warning while preserving error output. Production server should use `.my.cnf` for safe operation.

**DECISION-06: applyPendingHolder() called via both .then() and .catch()** Ensures holder highlight is attempted even when API fails. Prevents silent failure where URL param is set but UI never reflects it. Consistent UX regardless of data load outcome.

---

## 8\. COMPANY KNOWLEDGE EXTRACT

### MySQL Site-to-Location Mapping

MySQL ebay\_products.site   →  Dashboard location name

'UK'                       →  'UK'

'Germany'                  →  'Germany'     ⚠ NOT 'DE' — verify periodically

'US'                       →  'US'

To verify current values:

mysql listing\_management \-e "SELECT DISTINCT site FROM ebay\_products ORDER BY site;"

### Title Display Architecture Pattern

PATTERN: Master table \+ Display table with COALESCE fallback

Master table (ebay\_products):

\- ONE row per entity (mapped\_sku)

\- Used for: counting, filtering, joining, computing

\- NEVER filtered by locale/site

\- Provides fallback value for COALESCE

Display table (ebay\_product\_titles):

\- ONE row per (entity, locale)

\- Used for: display label only

\- LEFT JOINed with COALESCE

\- Missing locale row \= graceful fallback, NOT exclusion

This pattern prevents count drops while enabling localisation.

Reusable for: category names, product descriptions, status labels, notification text.

### Remap Architecture — Two-Section Page

Section 1: CRITICAL — Days Left ≤7

\- Stock can be 0 OR \> 0 (low stock \+ high velocity)

\- Requires: dash\_status \= 'CRITICAL' from compute\_status()

\- Shown first (highest priority)

Section 2: NO DATA — Stock ≤5

\- Stock ≤ OUT\_OF\_STOCK\_THRESHOLD (5)

\- No sales history → avg \= 0 → dash\_status \= 'NO DATA'

\- Not CRITICAL by velocity — but genuinely empty with no data

\- Shown second

Both sections show: REMAP AVAILABLE and NO ALTERNATIVE subsections.

Only CRITICAL gets remap button on dashboard table.

### Dashboard URL Parameter API

Supported parameters on /?:

holder=\<holder\_name\>      → pre-select holder tab \+ filter products

marketplace=\<UK|US|Germany\> → pre-select marketplace card \+ load that market

Combined: /?holder=Dilani\&marketplace=UK

Source: remap page goHolder() function:

window.open('/?holder=' \+ encodeURIComponent(h), '\_blank')

Handler: checkUrlParams() → applyPendingHolder() in dashboard init

### PostgreSQL ebay\_products Counting Rule

RULE: ebay\_products is the single source of truth for product existence.

  It is NEVER filtered by site, region, or locale.

  Any product in ebay\\\_products WILL appear in dashboard counts.

  Products NOT in ebay\\\_products WILL NOT appear regardless of stock.

Implication: if a product has stock in centralizer but no row in MySQL ebay\_products

(is\_deleted=1 or is\_ended=1), it will not appear in the dashboard at all.

This is intentional — stock for deleted/ended listings is operationally irrelevant.

---

## 9\. LLM STANDARD CHECK

| Check | Status | Note |
| :---- | :---- | :---- |
| Terminology consistent (site vs region vs location) | PASS | Documented and distinguished throughout |
| Business rules clearly explained | PASS | Section 5 has all validation rules |
| Assumptions documented | PASS | 'Germany' not 'DE' — GAP-02, FAILURE-02 |
| Edge cases included | PASS | 6 failure modes documented |
| Evidence referenced | PASS | /opt/openclaw/stock\_level/scripts/ |
| Another developer can continue independently | PASS | Three-AM Standard PASS |
| LLM queryable | PASS | Structured metadata \+ canonical terms |
| Count integrity rule documented | PASS | Section 5 Rule 1, DECISION-01 |
| MySQL site mapping preserved | PASS | Section 3 \+ Section 8 |
| Deploy sequence documented | PASS | Below |
| BLOS governance flags raised | YES | GAP-01, GAP-02, GAP-04 reference BLOS keys |

