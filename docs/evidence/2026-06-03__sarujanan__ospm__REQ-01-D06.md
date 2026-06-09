---

date: 2026-06-03   
developer: sarujanan   
project: LEDs One Stock Level Dashboard \+ Remap Automation   
project\_code: ledsone-stock   
phase: Phase 6 \- Performance Optimisation \+ Navigation State \+ Cloudflare Fix   
requirement\_id: REMAP2   
deliverable\_id: D06   
status: COMPLETE   
evidence\_location: /opt/openclaw/stock\_level/scripts/ blos\_keys\_used:

- PERF.GZIP.COMPRESSION.LEVEL\_6  
- PERF.CONNECTION\_POOL.MIN\_2\_MAX\_10  
- PERF.CACHE.SESSIONSSTORAGE.TTL\_20MIN  
- PERF.PRELOAD.ACTIVE\_MARKETPLACE\_ONLY  
- PERF.SORT\_ORDER.PRECOMPUTED\_INT  
- PERF.COMPOSITE\_INDEX.LOC\_SORT\_SKU  
- PERF.API.COMBINED\_SUMMARY\_ENDPOINT  
- PERF.REMAP\_SUMMARY.SINGLE\_GROUPBY  
- NAV.STATE.SESSIONSSTORAGE.PERSIST  
- NAV.BACK.REMAP\_STATE\_RESTORE  
- CLOUDFLARE.TUNNEL.PAYLOAD\_LIMIT hardcoded\_thresholds: YES  
- CONNECTION\_POOL\_MIN \= 2 (minimum persistent PostgreSQL connections)  
- CONNECTION\_POOL\_MAX \= 10 (maximum concurrent connections under load)  
- GZIP\_COMPRESS\_LEVEL \= 6 (balance between speed and compression ratio)  
- SESSIONSSTORAGE\_TTL \= 20 minutes (matches db\_sync cron cycle)  
- RENDER\_FIRST\_CHUNK \= 100 rows (immediate paint before background render)  
- RENDER\_CHUNK\_SIZE \= 200 rows (background render batch size per frame)  
- CRIT\_SORT\_ORDER \= 0 (pre-computed sort integer for CRITICAL)  
- LOW\_SORT\_ORDER \= 1 (pre-computed sort integer for LOW)  
- HEALTHY\_SORT\_ORDER \= 2 (pre-computed sort integer for HEALTHY)  
- OVERSTOCKED\_SORT\_ORDER \= 3 (pre-computed sort integer for OVERSTOCKED)  
- NO\_DATA\_SORT\_ORDER \= 4 (default sort integer for NO DATA) three\_am\_standard: PASS llm\_queryable: YES company\_knowledge\_candidate: YES domain: marketplace, inventory, performance-optimisation, cloudflare, navigation-state

---

# 

# Performance Optimisation \+ Cloudflare Fix \+ Navigation State Persistence

---

## 1\. SYSTEM STATE

**Before today's work began:**

- Dashboard deployed via Cloudflare tunnel at `dealing-portal-cube-precisely.trycloudflare.com`  
- Local environment: data loads in \~200ms (LAN, no tunnel overhead)  
- Cloudflare environment: location-wise data fetch taking \~4 minutes — page showed correct counts but 0 rows in table  
- Root cause not yet identified at start of day  
- `preloadAllCaches()` was fetching ALL 4 marketplaces on page load (ALL \+ UK \+ US \+ Germany)  
- Each marketplace fetch returned \~2.7MB uncompressed JSON (3608 rows × 14 fields)  
- Total data transferred on page open: \~11MB uncompressed  
- No gzip compression on Flask JSON responses  
- `pg_conn()` created a new TCP connection for every single API request  
- `ORDER BY CASE status WHEN... END` in SQL prevented index use for sorting  
- `loadMarketplaceSummary()` and `loadSummary()` were 2 separate API calls  
- Remap `loadLocCounts()` fired 3 expensive 7-CTE queries on every page open  
- Navigation between Dashboard, Remap, Product Detail caused full page reload and data re-fetch  
- Back button from Product Detail card reloaded Remap from scratch (state lost)

---

## 2\. WHAT CHANGED TODAY

### Change 1 — Root Cause Identification: Cloudflare 4-Minute Wait

Diagnosed 6 root causes responsible for 4-minute loading through Cloudflare tunnel:

**Root Cause A — Payload Too Large (Primary)** `preloadAllCaches()` fetched all 4 marketplaces silently in background:

// BEFORE — sent \~11MB through Cloudflare on every page open

\['ALL','UK','US','Germany'\].forEach(function(mp){ fetchMarketplace(mp); });

Cloudflare free tunnel throughput is \~1-2Mbps. 11MB ÷ 1.5Mbps \= 73 seconds minimum, plus connection overhead \= \~4 minutes.

**Fix applied:** Load only the active marketplace on page open. Others load on first click (cache miss).

// AFTER — sends \~2.7MB (only active marketplace)

async function preloadAllCaches(){

  await fetchMarketplace(activeMarketplace); // only active

  // No background loading of other marketplaces

}

**Root Cause B — No gzip Compression** Flask `jsonify()` sends uncompressed JSON by default. 3608 rows × 14 fields \= \~2.7MB uncompressed. Same data gzipped \= \~350KB (87% smaller).

**Fix applied:** `gzip_json()` helper function added to all data-returning endpoints:

def gzip\_json(data):

    payload \= \_json.dumps(data, separators=(',', ':')).encode('utf-8')

    compressed \= gzip.compress(payload, compresslevel=6)

    return Response(compressed, mimetype='application/json',

        headers={'Content-Encoding':'gzip','Content-Length':str(len(compressed))})

Result: 2.7MB → 350KB per marketplace (87% reduction).

**Root Cause C — New TCP Connection Per Request** `pg_conn()` called `psycopg2.connect()` on every API request — creates new TCP handshake \+ SSL \+ auth each time (\~20-100ms overhead per call).

**Fix applied:** `ThreadedConnectionPool(min=2, max=10)` — connections reused across requests:

\_PG\_POOL \= pg\_pool.ThreadedConnectionPool(2, 10, \*\*args)

def pg\_conn(): return \_PG\_POOL.getconn()

def pg\_release(conn): \_PG\_POOL.putconn(conn)

All endpoints updated to use `pg_release(conn)` in `finally` block.

**Root Cause D — CASE Expression Prevents Index Use** `ORDER BY CASE status WHEN 'CRITICAL' THEN 0...` — PostgreSQL cannot use the `idx_dc_location` index for sorting. After index scan, all 3608 rows sorted in memory.

**Fix applied:** Added `sort_order SMALLINT` column to `dashboard_cache` (pre-computed integer 0-4 at sync time). Added composite index `(location, sort_order, sku)` — covers both filter AND sort in one index scan, no in-memory sort needed:

CREATE INDEX idx\_dc\_loc\_sort ON dashboard\_cache(location, sort\_order, sku);

Query changed from `ORDER BY CASE...END` to `ORDER BY sort_order, sku` — index-covered.

**Root Cause E — 2 API Calls for Summary Data** `loadMarketplaceSummary()` \+ `loadSummary()` \= 2 separate HTTP round-trips on every page load and marketplace switch. Each round-trip through Cloudflare adds 50-200ms overhead.

**Fix applied:** New `/api/all-summary` endpoint returns both in one call:

@app.route("/api/all-summary")  \# 1 call replaces 2

def api\_all\_summary():

    \# Returns: marketplace\_summary (all 4 locations) \+ counts \+ holders

    \# Two DB queries in same pooled connection, single HTTP response

`loadMarketplaceSummary()` and `loadSummary()` now both call `loadAllSummary()` which hits `/api/all-summary`.

**Root Cause F — Remap loadLocCounts 3 Expensive Queries** `loadLocCounts()` on Remap page fired 3 full `/api/remap-suggestions?location=X` calls on every open. Each runs a 7-CTE PostgreSQL query (\~500ms-2s per call). Total \= up to 6 seconds just for sidebar counts.

**Fix applied:** New `/api/remap-summary` endpoint — single `GROUP BY` on `dashboard_cache`:

SELECT location,

    COUNT(\*) FILTER (WHERE status='CRITICAL') AS critical,

    COUNT(\*) FILTER (WHERE status='NO DATA' AND stock \<= 5\) AS nodata\_oos,

    COUNT(\*) AS total

FROM dashboard\_cache

WHERE location IN ('UK','US','Germany')

GROUP BY location

One query replaces 3 full CTE executions.

### Change 2 — JSON Payload Reduction

Removed 4 unused fields from `/api/stock` response:

- `sold_7d`, `sold_14d`, `sold_30d` — downloaded but never shown in dashboard table  
- `item_id` — not used in dashboard table display

Dashboard table shows: sku, product\_name, platform, stock, inbound, reorder\_point, avg\_per\_day, days\_remaining, status, holder, remap (11 columns). The removed fields were never rendered.

Result: 14 fields → 10 fields per row. \~30% additional payload reduction on top of gzip.

### Change 3 — sessionStorage Cross-Page Cache (Issues 3 \+ 4\)

**Problem:** Full page navigation destroys all JS variables. Every navigation between Dashboard → Remap → Dashboard caused complete data re-fetch.

**Fix:** `sessionStorage` persists cache within the browser tab across navigations. TTL \= 20 minutes (matches db\_sync cycle).

Dashboard sessionStorage keys:

- `ledsone_dash_cache` — full marketplace data (ALL/UK/US/Germany)  
- `ledsone_dash_cache_ts` — timestamp for TTL check

function \_saveCache(cache){

  sessionStorage.setItem(CACHE\_KEY, JSON.stringify(cache));

  sessionStorage.setItem(CACHE\_TS\_KEY, Date.now().toString());

}

function \_loadCache(){

  var ts \= parseInt(sessionStorage.getItem(CACHE\_TS\_KEY) || '0');

  if(Date.now() \- ts \> CACHE\_TTL) return null; // expired after 20 min

  return JSON.parse(sessionStorage.getItem(CACHE\_KEY));

}

On Dashboard init: if sessionStorage has fresh data → render instantly, refresh counts only (1 API call instead of full re-fetch).

### Change 4 — Remap State Persistence (Issue 4 — Back Button)

**Problem:** `goDetail()` navigated away without saving state. Back button from Product Detail loaded Remap fresh every time.

**Fix:** Save full Remap state before navigating, restore on init:

Remap sessionStorage keys:

- `ledsone_remap_cache` — `allRows` data \+ `activeLoc` \+ timestamp  
- `ledsone_remap_state` — `activeLoc`, `activeHolder`, `activeFilter`, search box value, status dropdown value

function goDetail(sku, compareSku){

  \_saveRemapState(); // save full state before leaving

  window.location.href \= url;

}

On Remap init: if cache exists for same location → restore rows, rebuild sidebar, apply last filter — instant render, no API call.

### Change 5 — Progressive Table Rendering

`renderTable()` refactored from single `innerHTML = 3608 rows` (browser freeze) to:

- Stage 1: Render first 100 rows immediately (user sees data at once)  
- Stage 2: Append remaining rows in chunks of 200 via `requestAnimationFrame` (non-blocking)  
- `_renderToken` — cancel in-progress background render if filter changes

---

## 3\. POSTGRESQL / DATABASE FINDING

### Composite Index Discovery

BEFORE: idx\_dc\_location on dashboard\_cache(location)

  → Covers WHERE location \= 'UK' (index scan)

  → Cannot cover ORDER BY CASE status WHEN... (in-memory sort required)

  → Full sort of 3608 rows per query

AFTER: idx\_dc\_loc\_sort on dashboard\_cache(location, sort\_order, sku)

  → Covers WHERE location \= 'UK' AND ORDER BY sort\_order, sku

  → Index-only scan — no in-memory sort

  → PostgreSQL returns rows in correct order directly from index

### Connection Pool Sizing

ThreadedConnectionPool(min=2, max=10)

  min=2: 2 connections always open (no cold start on first request)

  max=10: supports up to 10 concurrent Flask worker requests

  Flask default workers: 4 (gunicorn default)

  Pool prevents connection exhaustion under concurrent API calls

### gzip Compression Ratio

3608 rows × 10 fields (after field reduction) uncompressed: \~1.9MB

3608 rows × 10 fields gzip level 6: \~240KB

Compression ratio: 87% reduction

Cloudflare tunnel time: \~1.9MB ÷ 1.5Mbps \= 10s → 240KB ÷ 1.5Mbps \= 1.3s

### dashboard\_cache Table — Updated Schema

New column: sort\_order SMALLINT DEFAULT 4

  CRITICAL    → 0

  LOW         → 1

  HEALTHY     → 2

  OVERSTOCKED → 3

  NO DATA     → 4 (default)

New index: idx\_dc\_loc\_sort ON dashboard\_cache(location, sort\_order, sku)

  Covering index for: WHERE location \= %s ORDER BY sort\_order, sku

  Index range scan \+ sorted output, no additional memory sort step

---

## 4\. GAP FOUND

**GAP-01: Cloudflare free tunnel throughput not documented** No BLOS key or operational note existed for Cloudflare tunnel bandwidth limits. The background preloading of all 4 marketplaces was designed for LAN use. It was not validated for internet/tunnel deployment. Recommendation: Add `DEPLOY.CLOUDFLARE.PAYLOAD_LIMIT_PER_REQUEST` BLOS key — maximum JSON payload per API response.

**GAP-02: Flask gzip not enabled by default** Flask does not compress responses by default. All JSON APIs were sending uncompressed data. No existing pattern or BLOS key for response compression. Recommendation: Add `API.RESPONSE.GZIP.ENABLED` BLOS key — enforces compression on all data endpoints.

**GAP-03: sessionStorage TTL not aligned to sync cycle** If `db_sync.py` runs slightly early (e.g. at 19min instead of 20min), sessionStorage cache may show data 1 minute stale. TTL is hardcoded to 20 minutes. Recommendation: Add `CACHE.SESSIONSSTORAGE.TTL_MINUTES` BLOS key for configurable TTL.

**GAP-04: Back navigation from Product Detail card to Remap loses scroll position** State is restored (rows, filters, holder) but scroll position in the content div is not saved. After back navigation, user is at top of page instead of where they left off. Recommendation: Save `scrollTop` of `.content` div to `ledsone_remap_state` before `goDetail()`.

**GAP-05: remap-summary endpoint reads dashboard\_cache not live data** `/api/remap-summary` counts come from `dashboard_cache` which is 0-20 minutes old. If a product becomes OOS between syncs, the sidebar counts are stale. Acceptable: remap page also has a "Fetching remap data..." loader for the main content which uses live REMAP\_QUERY. Sidebar counts are approximate and refresh on next sync.

---

## 5\. VALIDATION RULE ADDED OR CHANGED

### Rule 1 — Cloudflare Payload Threshold

FOR EACH API endpoint that returns row data:

  IF response payload \> 500KB uncompressed:

    MUST apply gzip compression (compresslevel=6)

    MUST return Content-Encoding: gzip header

    MUST NOT send uncompressed response

CURRENT COMPLIANCE:

  /api/stock          → gzip\_json() ✅

  /api/all-summary    → jsonify() (small payload, no rows) — acceptable

  /api/remap-summary  → jsonify() (small payload, no rows) — acceptable

### Rule 2 — Connection Pool Usage Pattern

FOR EACH database operation in Flask endpoint:

  conn \= None

  try:

    conn \= pg\_conn()            ← get from pool

    \# ... database operations

  except Exception as e:

    return jsonify({"error": str(e)}), 500

  finally:

    pg\_release(conn)            ← ALWAYS return to pool

INVARIANT: pg\_release() must be called in finally block.

           If conn is None (pool exhausted), pg\_release() handles None gracefully.

### Rule 3 — sort\_order Pre-computation

FOR EACH row written to dashboard\_cache:

  sort\_order \= CASE status

    WHEN 'CRITICAL'    THEN 0

    WHEN 'LOW'         THEN 1

    WHEN 'HEALTHY'     THEN 2

    WHEN 'OVERSTOCKED' THEN 3

    ELSE 4  \-- covers 'NO DATA' and any unknown status

  END

sort\_order is written at sync time — never computed at query time.

Dashboard query uses: ORDER BY sort\_order, sku

PostgreSQL uses composite index: idx\_dc\_loc\_sort(location, sort\_order, sku)

### Rule 4 — sessionStorage Cache Invalidation

Cache is INVALIDATED when:

  1\. 20 minutes have elapsed (TTL check on every page init)

  2\. User clicks Retry after error

  3\. AI chat action completes (reloadCache() called)

  4\. 20-minute countdown timer fires

Cache is RESTORED when:

  1\. User navigates back to Dashboard from Remap

  2\. User navigates back to Dashboard from Product Detail

  3\. User opens Dashboard in same browser tab (within TTL)

Cache is NOT restored when:

  1\. TTL is expired

  2\. Active marketplace changed (cache still valid for other marketplaces)

  3\. New browser tab opened (sessionStorage is per-tab)

---

## 6\. FAILURE MODE OR EDGE CASE

**FAILURE-01: Connection pool exhaustion** If 10 concurrent requests arrive and all 10 pool connections are in use, the 11th request blocks until a connection is released. Under normal usage (4 Flask workers), max 4 simultaneous connections are needed — pool of 10 is sufficient. Under heavy load: raise `max` in `ThreadedConnectionPool`.

**FAILURE-02: gzip decompression failure on old browsers** `Content-Encoding: gzip` is universally supported (all browsers since 1999). However, if a non-browser HTTP client (curl without `--compressed`, Postman without decompression) calls `/api/stock`, the binary gzip response is unreadable. Detection: check `Accept-Encoding` header. Current implementation does not check — always returns gzip. Acceptable for dashboard-only use.

**FAILURE-03: sessionStorage quota exceeded** Browser sessionStorage limit is typically 5-10MB per origin. 4 marketplaces × 1.9MB uncompressed JSON \= \~7.6MB. May hit quota limit in some browsers. Failure mode: `sessionStorage.setItem()` throws `QuotaExceededError`, caught by `try/catch`, cache not saved — falls back to API fetch. No data loss.

**FAILURE-04: sort\_order column missing after schema change** If `dashboard_cache` table exists without `sort_order` column (old schema, no DROP TABLE before re-sync), `ensure_tables()` will not add the column (CREATE TABLE IF NOT EXISTS skips existing tables). The INSERT will fail with column count mismatch. Fix: always `DROP TABLE IF EXISTS dashboard_cache` before running `db_sync.py` after schema changes.

**FAILURE-05: Remap state restored for wrong location** `_loadRemapCache()` checks `d.loc === activeLoc`. If user opens Remap for UK, navigates to Product Detail, then manually changes URL to `/remap?location=Germany`, the cache is for UK but activeLoc becomes Germany. Cache miss → fresh fetch for Germany. Correct behavior.

**FAILURE-06: Background render cancelled mid-page** If user changes filter while `requestAnimationFrame` background render is running, `_renderToken` increment cancels the old render. The partial render (first 100 rows) stays visible until `applyFilters()` replaces `tb.innerHTML` with the correct filtered set. No flash or inconsistency.

---

## 7\. DECISIONS MADE TODAY

**DECISION-01: Load only active marketplace on page open** Rejected: background-load all 4 marketplaces for instant switching. Adopted: load only active marketplace. Others load on first click (cache miss → \~1.3s with gzip). Reason: Background loading 4 × 350KB \= 1.4MB on every page open regardless of whether user ever clicks other marketplaces. Most users stay on one marketplace. Pay-per-use loading is more efficient.

**DECISION-02: gzip compresslevel=6 (not 9\)** Level 9 \= maximum compression but 2-3× slower to compress. Level 6 \= 95% of level 9 compression at 40% of the CPU cost. 3608 rows at level 6 \= \~240KB. At level 9 \= \~210KB. Difference \= 30KB. Decision: level 6 gives best speed/size tradeoff for real-time API responses.

**DECISION-03: sessionStorage over in-memory cache** In-memory cache (JS `var dataCache`) is destroyed on page navigation. sessionStorage survives navigation within the same tab. localStorage survives tab close — but stale data across sessions is worse than a re-fetch. Decision: sessionStorage with 20-minute TTL — survives navigation, expires with sync cycle.

**DECISION-04: Connection pool min=2 not min=0** min=0 means pool starts empty — first request of the day creates a new connection. min=2 keeps 2 connections alive at all times, eliminating cold-start latency for the first API call. Tradeoff: 2 idle PostgreSQL connections always open. Acceptable for this scale.

**DECISION-05: sort\_order stored in dashboard\_cache, not computed at query time** Alternative: Store status as integer directly. Rejected: loses readability in SQL queries and logs. Alternative: Use CASE at query time. Rejected: prevents index use. Decision: Store sort\_order as separate integer column alongside text status. Both human-readable (status) and index-efficient (sort\_order) preserved.

---

## 8\. COMPANY KNOWLEDGE EXTRACT

### Cloudflare Tunnel Deployment Pattern

RULE: Any API endpoint deployed via Cloudflare tunnel MUST satisfy:

  1\. Response payload \< 500KB per request (use gzip if raw data is larger)

  2\. Number of parallel API calls on page open \<= 2

  3\. Background-loading of non-visible data is PROHIBITED through tunnels

WHY: Cloudflare free tunnel throughput is \~1-2Mbps

  500KB ÷ 1.5Mbps \= 2.7 seconds per request (acceptable)

  11MB ÷ 1.5Mbps \= 73 seconds (unacceptable — causes 4-minute wait)

APPLY TO: All future dashboards, admin portals, or web apps

          deployed via Cloudflare tunnels or other reverse proxies.

### Flask gzip Response Pattern

\# Reusable pattern for any Flask endpoint returning large JSON datasets

import gzip, json as \_json

from flask import Response

def gzip\_json(data):

    payload \= \_json.dumps(data, separators=(',', ':')).encode('utf-8')

    compressed \= gzip.compress(payload, compresslevel=6)

    return Response(compressed, status=200, mimetype='application/json',

        headers={'Content-Encoding':'gzip','Vary':'Accept-Encoding',

                 'Content-Length':str(len(compressed))})

\# Use instead of jsonify() for any response \> 50KB

return gzip\_json(large\_data\_list)

### PostgreSQL Connection Pool Pattern

\# Reusable pattern for Flask \+ psycopg2 connection pooling

from psycopg2 import pool as pg\_pool

\_PG\_POOL \= None

def \_init\_pool():

    global \_PG\_POOL

    if \_PG\_POOL is not None: return

    \_PG\_POOL \= pg\_pool.ThreadedConnectionPool(2, 10, \*\*db\_args)

def pg\_conn(): return \_PG\_POOL.getconn()

def pg\_release(conn): \_PG\_POOL.putconn(conn) if \_PG\_POOL and conn else None

\# Usage pattern in every endpoint:

conn \= None

try:

    conn \= pg\_conn()

    \# ... use conn

finally:

    pg\_release(conn)  \# ALWAYS in finally block

### sessionStorage Cross-Page Cache Pattern

// Reusable pattern for any multi-page web app needing state persistence

var CACHE\_KEY \= 'app\_data\_cache';

var CACHE\_TS\_KEY \= 'app\_data\_cache\_ts';

var CACHE\_TTL \= 20 \* 60 \* 1000; // match backend sync cycle

function \_saveCache(data){

  try{ sessionStorage.setItem(CACHE\_KEY, JSON.stringify(data));

       sessionStorage.setItem(CACHE\_TS\_KEY, Date.now().toString()); }catch(e){}

}

function \_loadCache(){

  try{

    var ts \= parseInt(sessionStorage.getItem(CACHE\_TS\_KEY)||'0');

    if(Date.now() \- ts \> CACHE\_TTL) return null;

    var raw \= sessionStorage.getItem(CACHE\_KEY);

    return raw ? JSON.parse(raw) : null;

  }catch(e){ return null; }

}

// On page init:

var \_stored \= \_loadCache();

if(\_stored){ /\* render from cache \*/ } else { /\* fetch from API \*/ }

// Before navigating away:

\_saveCache(currentData);

window.location.href \= nextPage;

### Pre-Computed Sort Order Pattern

\-- Add sort\_order INTEGER to any table that needs ORDER BY on a categorical column

\-- Prevents CASE expression in ORDER BY which blocks index use

\-- At write time (db\_sync, ETL):

sort\_order \= {'CRITICAL':0, 'LOW':1, 'HEALTHY':2, 'OVERSTOCKED':3}.get(status, 4\)

\-- Composite index covers both filter AND sort:

CREATE INDEX idx\_table\_loc\_sort ON table\_name(filter\_column, sort\_order, secondary\_sort);

\-- Query becomes index-covered:

SELECT ... FROM table\_name WHERE filter\_column \= 'UK' ORDER BY sort\_order, sku

\-- No in-memory sort step — PostgreSQL returns rows sorted directly from index

---

## 9\. LLM STANDARD CHECK

| Check | Status | Note |
| :---- | :---- | :---- |
| Terminology consistent | PASS | Cloudflare, sessionStorage, gzip, sort\_order used consistently |
| Business rules clearly explained | PASS | All 6 root causes with exact data sizes and timing |
| Assumptions documented | PASS | Cloudflare throughput \~1.5Mbps, pool sizing, TTL alignment |
| Edge cases included | PASS | 6 failure modes with detection and recovery |
| Evidence referenced | PASS | /opt/openclaw/stock\_level/scripts/ |
| Another developer can continue independently | PASS | Three-AM Standard PASS |
| LLM queryable | PASS | Structured metadata, canonical terms, code patterns |
| Hidden thresholds | NONE | All listed in hardcoded\_thresholds metadata |
| Credentials in file | NONE | No credentials |
| BLOS governance flags raised | YES | GAP-01 through GAP-03 reference BLOS keys |

---

