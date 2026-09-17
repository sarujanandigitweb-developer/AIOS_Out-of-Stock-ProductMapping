# Stock Dashboard V2 — Remap + Product Detail

Dashboard V2 is the V1 stock dashboard **plus** two added features, built with the **same
architecture** (company PostgreSQL → Python → embedded JSON in a standalone HTML file):

- **Remap** — for each out-of-stock SKU (per UK / US / Germany), a suggested in-stock
  alternative to sell instead (reproduces `scripts/remap_server.py REMAP_QUERY`).
- **Product Detail** — a per-SKU card (image, title, description, bullet points, price,
  stock-by-location) for every SKU shown in the remap tables (reproduces
  `scripts/product_detail_card.py`).

> **Relationship to V1.** V2 does **not** replace V1. V1 is the live, hourly, uploaded
> dashboard; V2 is refreshed **manually** and is **not** uploaded to `ph_task`. See the
> project [README](../README.md) and [DEPLOYMENT.md](../DEPLOYMENT.md).

```
dashboard-v2/
├── stock_dashboard.html          # generated common V2 dashboard (open in a browser)
├── refresh_stock_dashboard.py    # V1 datasets + remap + productDetail; per-holder files
├── portfolio_holders/            # generated per-holder V2 dashboards + manifest.json
└── sql/
    └── dashboard_queries.sql     # base_product_dataset, updated_at, t_av_build,
                                  # remap_dataset, product_detail_dataset
```

---

## What the refresher produces

`refresh_stock_dashboard.py` connects with direct `psycopg2` (no MCP, no MySQL, no Flask),
runs the SQL, and rewrites only the block between
`<!-- DASHBOARD_DATA_START -->` … `<!-- DASHBOARD_DATA_END -->`. The embedded object has,
on top of V1's `stock` + `allSummary`:

- **`remap`** — per location `{results, total, critical, remap_available, thresholds}`.
- **`productDetail`** — per-SKU detail keyed by SKU for every remap-table SKU.

It also generates one **per-holder V2 dashboard** in `portfolio_holders/` (the Remap
sidebar drops "All Holders" on individual files) and writes `manifest.json`.

> The docstring at the top of `refresh_stock_dashboard.py` still lists per-holder
> generation as "out of scope" — that is stale; the code **does** generate per-holder V2
> files. What remains genuinely out of scope is the **hourly cron** and the **`ph_task`
> upload**.

---

## Remap logic (thresholds unchanged)

- Runs **per location**: `UK`, `US`, `Germany` (`ALL` is not a remap location).
- **Out of stock:** SKU stock `<= 5` (`OOS_THRESHOLD`).
- **Alternative:** stock `> 10` (`MIN_ALT_STOCK`), same location, **same portfolio holder**.
- **Suggestion ladder:** `COALESCE(P0, P1, P2, P3)`.
  - **P0** — colour-code SKU matcher (same base signature after stripping the colour suffix
    per `+`-segment, same parts count, same holder). **Primary path — needs no
    `parent_sku`.**
  - **P1/P2/P3** — `parent_sku` parts-count tiers (kept for completeness; sparse data).
- `remap_status` = `REMAP_AVAILABLE` if a suggestion exists, else `NO_ALTERNATIVE`.

`t_av_build` stages a variant-hierarchy temp table so the per-location remap queries run
fast (it cut runtime from >10 min to ~2 min).

Full thresholds and code locations: [../BUSINESS_RULES.md](../BUSINESS_RULES.md).

---

## Run it

```bash
pip install psycopg2-binary
cd dashboard-v2
python3 refresh_stock_dashboard.py
```

Credentials use the same env vars / defaults as V1 (see
[../dashboard-v1/README.md § 1](../dashboard-v1/README.md)). On success it rewrites
`stock_dashboard.html` and the per-holder files; on any DB/query/build error it leaves the
HTML untouched and exits non-zero.

## Scheduling / upload (not enabled)

V2 has **no `run_hourly.sh`, no `logs/`, no cron entry**, and **does not** UPSERT into
`tech_team_outputs.ph_task`. To make it live later: add a wrapper + `logs/` like V1, add a
crontab line, and give the upload a distinct `task_id` (`PSLD_<user>_stock_Dashboard-V2`)
so it never overwrites V1's `ph_task` rows.
