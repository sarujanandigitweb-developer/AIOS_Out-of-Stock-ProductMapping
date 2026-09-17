# Portfolio Stock Level Dashboard (PSLD)

A per-Portfolio-Holder inventory dashboard for LEDs One Amazon operations. For every
SKU a holder owns it shows stock on hand per marketplace (UK / US / Germany), the real
sales velocity, days of stock remaining, and a stock-health status — so holders reorder
before a listing goes out of stock. **Dashboard V2** adds **Remap**: when a product is
out of stock, it suggests an in-stock alternative to sell instead.

> **Project code:** `PSLD` · **Developer:** G. Sarujanan · **Team:** Technical
> This project was formerly built as a Flask web app under the code **OSPM** (see
> [§ Legacy / original implementation](#legacy--original-implementation)). The **live
> system today is the standalone HTML pipeline** described below — no Flask, no MySQL,
> no local PostgreSQL.

---

## 1. What runs today (at a glance)

```
Company PostgreSQL (order_management_copy @ 149.28.134.54:5435, user temp_user)
   │  direct psycopg2 (no MCP, no MySQL, no Flask)
   ▼
refresh_stock_dashboard.py   ── builds one JSON data block ──┐
   │                                                         │
   ├─ common  stock_dashboard.html   (all holders)           │ embedded between
   ├─ per-holder portfolio_holders/<name>_stock_dashboard.html   <!-- DASHBOARD_DATA_START/END -->
   │                                                         │
   ▼                                                         ▼
upload_stock_dashboards.py  ── UPSERT html into ──►  tech_team_outputs.ph_task
   (V1 only; hourly via cron)                        (one row per assigned_user)
```

The browser opens a **standalone HTML file** and reads its embedded
`EMBEDDED_DASHBOARD_DATA` through a built-in `fetch()` shim. It never connects to a
database and needs no server.

| Deliverable | Folder | Status | Refresh | Uploads to `ph_task`? |
|---|---|---|---|---|
| **Dashboard V1** — stock dashboard | [`dashboard-v1/`](dashboard-v1/) | **LIVE** | **hourly cron** | **Yes** |
| **Dashboard V2** — stock + Remap + Product Detail | [`dashboard-v2/`](dashboard-v2/) | Built & validated | **manual** | No (by design) |

Full per-folder docs: **[dashboard-v1/README.md](dashboard-v1/README.md)** and
**[dashboard-v2/README.md](dashboard-v2/README.md)**.

---

## 2. Features

### Dashboard V1 — Stock Dashboard
- Stock per SKU across **UK / US / Germany / All Markets**.
- Status classification: **CRITICAL / LOW / HEALTHY / OVERSTOCKED / NO DATA**.
- Sales velocity from a 7/14/30-day waterfall; days-of-stock remaining.
- Grouped by **Portfolio Holder**; worst-first sorting (CRITICAL at the top).
- Search by SKU / product name; per-marketplace filter.
- A **standalone per-holder dashboard** is generated for every holder, showing only
  their own SKUs; new holders are picked up automatically and leavers' files removed.

### Dashboard V2 — adds Remap + Product Detail
- Everything in V1, **plus** a Remap view: for each out-of-stock SKU (per UK / US /
  Germany) it suggests an in-stock alternative (same colour family, healthy stock),
  showing the suggested SKU, stock, colour, ASIN and name.
- **Product Detail** card per SKU (image, title, description, bullet points, price,
  stock-by-location) — reproduces the original `scripts/product_detail_card.py`.

---

## 3. Business rules (summary)

The exact thresholds and their code locations are the single source of truth in
**[BUSINESS_RULES.md](BUSINESS_RULES.md)**. Summary:

```python
# Sales velocity waterfall (a window needs >= 7 units to be trusted)
if   sold_7d  >= 7: avg = sold_7d  / 7
elif sold_14d >= 7: avg = sold_14d / 14
elif sold_30d >= 7: avg = sold_30d / 30
else:               avg = 0            # -> NO DATA

# Status from days remaining (= stock / avg)
avg == 0        -> NO DATA
days <= 7       -> CRITICAL
days <= 21      -> LOW
days <= 90      -> HEALTHY
else            -> OVERSTOCKED
```

- **Out-of-stock (Remap):** stock `<= 5`. **Alternative must have** stock `> 10`, in the
  **same location** and belonging to the **same portfolio holder**.
- **Remap suggestion ladder:** `COALESCE(P0, P1, P2, P3)`. **P0** (primary, colour-code
  SKU matcher) resolves the suggestion without needing `parent_sku`; P1/P2/P3 are the
  `parent_sku` parts-count tiers (kept for completeness).
- **Title chain (location-aware):** UK → `uk,us,de,global`; US → `us,uk,de,global`;
  Germany → `de,uk,us,global`.

---

## 4. Repository structure

```text
PH_Out-of-Stock-Product-Mapping/
├── dashboard-v1/                     ★ LIVE — stock dashboard pipeline
│   ├── refresh_stock_dashboard.py    build data + common + per-holder HTML, then upload
│   ├── upload_stock_dashboards.py    UPSERT dashboards into tech_team_outputs.ph_task
│   ├── run_hourly.sh                 cron wrapper (lock + logging; self-locating path)
│   ├── sql/dashboard_queries.sql     base_product_dataset, updated_at
│   ├── stock_dashboard.html          generated common dashboard
│   ├── portfolio_holders/            generated per-holder dashboards + manifest.json
│   ├── logs/                         dashboard_refresh.log, cron.log
│   └── README.md
├── dashboard-v2/                     stock + Remap + Product Detail (manual refresh)
│   ├── refresh_stock_dashboard.py    V1 datasets + remap + productDetail
│   ├── sql/dashboard_queries.sql     + t_av_build, remap_dataset, product_detail_dataset
│   ├── stock_dashboard.html          generated common V2 dashboard
│   ├── portfolio_holders/            generated per-holder V2 dashboards + manifest.json
│   └── README.md
├── scripts/                          ORIGINAL reference implementation (OSPM, Flask) —
│   ├── db_sync.py                    business logic reproduced by v1/v2; NOT run in prod
│   ├── dashboard_server.py           (see § Legacy / original implementation)
│   ├── remap_server.py
│   ├── product_detail_card.py
│   └── stock_dashboard_writer.py
├── daily_works_logs/                 dated daily work records (PSLD, D01–D04) — archival
├── docs/
│   ├── evidence/                     dated deliverable records (OSPM, D01–D11) — archival
│   └── requirements/REQ-01.md        original requirement — archival
├── config/, data/, deploy/           LEGACY assets from the OSPM Flask system (not used)
├── README.md                         this file
├── START-HERE.md                     orientation + reading order
├── ARCHITECTURE.md                   how the pieces fit together
├── BUSINESS_RULES.md                 authoritative thresholds + rules
├── DEPLOYMENT.md                     how it is scheduled / operated
├── HANDOVER.md                       status, gaps, next steps
├── CHANGELOG.md                      milestone log
├── skills.md                         developer skills portfolio (OSPM-phase assessment)
└── tests/README.md                   test gap + priority targets
```

> The root `dashboard.html` and `stock_dashboard.html` files are **old standalone
> exports** from July 2026 kept for reference. The live artifacts are the ones inside
> `dashboard-v1/` (and `dashboard-v2/`). The folder `dashboard-v2 remap one option/` is a
> superseded experiment — not part of the pipeline.

---

## 5. Database

Everything reads from **one** company PostgreSQL database over a direct connection —
there is no local database and nothing is synced from MySQL any more.

| Setting | Value |
|---|---|
| host | `149.28.134.54` |
| port | `5435` |
| dbname | `order_management_copy` |
| user | `temp_user` |
| schema | `public` (upload target: `tech_team_outputs.ph_task`) |

Credentials are read from environment variables with built-in defaults; see
[dashboard-v1/README.md § 1](dashboard-v1/README.md). Main source tables:
`location_wise_inv_stock` (stock), `order_transaction` (sales velocity + the
`user_name` that is the Portfolio Holder), `listing_data` (Amazon listing + titles +
images), plus `variation_product` / `listing_data.parent_sku` for the Remap ladder.

**Inclusion rule** (one row per SKU): `stock ∩ portfolio-holder ∩ active Amazon listing`.

---

## 6. Upload target — `tech_team_outputs.ph_task` (V1 only)

`upload_stock_dashboards.py` writes each generated dashboard into the task feed table:

- **Common dashboard** → `assigned_user = 'Bietrick'`.
- **Each Portfolio Holder** → `assigned_user =` the **exact raw** `order_transaction.user_name`
  (identical to `analytics.ph_segment.user_name`). It is used **verbatim** — no `NAME_MAP`,
  no `norm_holder`, no casing/space/bracket change. (`norm_holder` is only for the display
  label and file name.)
- Fixed fields: `project_name='Portfolio Stock Level Dashboard'`, `project_code='PSLD'`,
  `task_name='Amazon Stock Level Dashboard'`, `task_id='PSLD_<assigned_user>_stock_Dashboard-V1'`,
  `team='Technical'`, `developer='Sarujanan'`, `version_status='released'`,
  `assigned_user_team='ph_priors'`.
- **Idempotent UPSERT** keyed on `(project_code='PSLD', assigned_user)`: updates the
  existing PSLD row or inserts a new one; never touches `action_took_*` or other projects'
  rows.

Dashboard V2 does **not** upload to `ph_task` (deferred by design).

---

## 7. How to run

```bash
# One dependency
pip install psycopg2-binary

# Dashboard V1 — refresh + generate per-holder + upload to ph_task
cd dashboard-v1 && python3 refresh_stock_dashboard.py
#   generate without uploading:  DASHBOARD_UPLOAD=0 python3 refresh_stock_dashboard.py

# Dashboard V2 — manual refresh only (no upload, no cron)
cd dashboard-v2 && python3 refresh_stock_dashboard.py
```

V1 runs automatically every hour from cron via `dashboard-v1/run_hourly.sh`. See
**[DEPLOYMENT.md](DEPLOYMENT.md)** for the crontab line, logging, and operations.

---

## 8. Legacy / original implementation

The `scripts/` folder is the **original OSPM system**: a Flask web app
(`dashboard_server.py` + `remap_server.py` + `product_detail_card.py`) served from a
**local PostgreSQL** `stock_level` database that `db_sync.py` synced from a **remote
MySQL** source every 20 minutes, delivered over a Cloudflare tunnel and scheduled by
OpenClaw cron.

That architecture is **no longer how the project runs.** The current standalone pipeline
**reproduces the same business logic** (`sql/dashboard_queries.sql` mirrors
`db_sync.py` + `dashboard_server.py` + `remap_server.py`), so `scripts/` remains the
authoritative reference for the rules — but it is not deployed, and the `config/`,
`data/`, and `deploy/` folders belong to it. The `docs/evidence/` records (D01–D11) and
`skills.md` document that OSPM phase and are kept as archival history.

---

*Maintainer: G. Sarujanan — LEDs One Operations. Project code: `PSLD`.*
