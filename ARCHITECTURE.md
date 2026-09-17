# ARCHITECTURE — Portfolio Stock Level Dashboard (PSLD)

> How the pieces fit together. The canonical DB, thresholds, and structure live in
> **[README.md](README.md)** and **[BUSINESS_RULES.md](BUSINESS_RULES.md)** — this file
> shows the data flow and the invariants.

---

## Component interaction (current)

```
        ┌──────────────────────────────────────────────────────────┐
        │  Company PostgreSQL  (READ)                               │
        │  order_management_copy @ 149.28.134.54:5435 (temp_user)   │
        │  location_wise_inv_stock · order_transaction ·           │
        │  listing_data · variation_product                        │
        └───────────────────────────┬──────────────────────────────┘
                                     │ direct psycopg2 (no MCP, no MySQL, no Flask)
                                     ▼
                   ┌─────────────────────────────────────────┐
                   │  refresh_stock_dashboard.py             │
                   │  run sql/dashboard_queries.sql →        │
                   │  reproduce db_sync/dashboard_server     │
                   │  logic in Python (status, velocity,     │
                   │  title chain, holder grouping)          │
                   └───────────────┬─────────────────────────┘
                                   │ writes ONLY the block between
                                   │ <!-- DASHBOARD_DATA_START/END -->
              ┌────────────────────┼─────────────────────────┐
              ▼                    ▼                          ▼
   stock_dashboard.html   portfolio_holders/<name>_…html    manifest.json
   (common, all holders)  (one per holder, filtered data)   (holder → assigned_user)
              │                    │
              └─────────┬──────────┘   (V1 only)
                        ▼
        ┌───────────────────────────────────────────┐
        │  upload_stock_dashboards.py               │  hourly, via run_hourly.sh (cron)
        │  idempotent UPSERT of html_content        │
        └───────────────┬───────────────────────────┘
                        ▼
        tech_team_outputs.ph_task   (one row per assigned_user)
                        │
                        ▼   the browser opens the standalone HTML and reads
              EMBEDDED_DASHBOARD_DATA via a built-in fetch() shim (no DB, no server)
```

**Dashboard V2** inserts two extra datasets into the same embedded block — `remap`
(per UK/US/Germany OOS → suggested alternative) and `productDetail` (per-SKU card) — and
generates its own common + per-holder V2 files. V2 is **manual** and does **not** upload
to `ph_task`.

---

## Architectural invariants

- **One database, read-only, direct.** The refresher is the only component that connects
  to PostgreSQL; it uses direct `psycopg2` with no MCP and no MySQL. The browser never
  connects to anything.
- **Edit only the data block.** The refresher replaces just the content between the
  `DASHBOARD_DATA_START/END` markers. All HTML/CSS/JS is left byte-for-byte untouched.
- **Fail safe.** On any DB/query/build error the HTML is **not** overwritten, an
  `[ERROR]` is logged, and the process exits non-zero (the previous good file stands).
  Writes are atomic (temp file + `os.replace`).
- **`assigned_user` is the raw DB name.** For the `ph_task` upload, a holder's
  `assigned_user` is the exact `order_transaction.user_name`, never a normalized name.
- **Business logic mirrors `scripts/`.** `sql/dashboard_queries.sql` + the Python
  transforms reproduce `db_sync.py` / `dashboard_server.py` / `remap_server.py` exactly;
  the values are not re-thresholded.

---

## Data flow detail

- **Stock** ← `location_wise_inv_stock` (UK / US / Germany; ALL = total).
- **Sales velocity** ← `order_transaction` (last 30 days) → 7/14/30-day waterfall.
- **Product name / platform / images / titles** ← `listing_data` where the listing is an
  active **Amazon** listing; titles resolved by the location-aware chain.
- **Portfolio holder** ← `order_transaction.user_name` (null/empty excluded → no
  "Unassigned" holder).
- **Inclusion** = `stock ∩ holder ∩ amazon-listing` (one row per effective SKU).

## Remap architecture (V2)

`remap_dataset` runs **per location** (UK/US/Germany; ALL is not a remap location). For
each OOS SKU (stock ≤ 5) it finds an in-stock (> 10), same-holder alternative and picks
one via `COALESCE(P0, P1, P2, P3)`:

- **P0** — colour-code SKU-string matcher (strip the colour suffix per `+`-segment, match
  same base signature + same parts count + same holder). **Primary path; needs no
  `parent_sku`.**
- **P1/P2/P3** — `parent_sku` parts-count tiers (same base+parts / same parts / any
  sibling). Kept for completeness; P0 carries the suggestions in practice.

`remap_status` is `REMAP_AVAILABLE` when a suggestion exists, else `NO_ALTERNATIVE`.
`productDetail` provides the image/title/description/bullets/price/stock card for every
SKU shown in the remap tables (reproduces `scripts/product_detail_card.py`).

---

## Join keys

```
sku (effective SKU)
 ├── location_wise_inv_stock          → stock per location (UK/US/Germany)
 ├── order_transaction.user_name      → portfolio holder + 7/14/30-day sales velocity
 ├── listing_data (amazon)            → product name, platform, images, per-site titles
 └── listing_data.parent_sku /
     variation_product                → sibling family for the Remap P1/P2/P3 tiers
```
