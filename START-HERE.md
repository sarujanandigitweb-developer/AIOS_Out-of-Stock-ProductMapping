# START HERE — Portfolio Stock Level Dashboard (PSLD)

> Entry point for the next developer. Read this first; it says what the project is,
> where everything lives, and the order to read things in.
> **Single source of truth for architecture is [README.md](README.md)** — this file
> orients you and points at the details.

---

## Project overview

**What it does.** A per-Portfolio-Holder stock dashboard for a multi-marketplace Amazon
seller (UK / US / Germany). It classifies every SKU by stock health
(CRITICAL / LOW / HEALTHY / OVERSTOCKED / NO DATA) from a sales-velocity waterfall, and —
in **Dashboard V2** — when a SKU is out of stock it suggests the best in-stock alternative
from the same product family (**Remap**) so the holder can keep selling.

**Why it exists.** Holders were manually checking stock and guessing replacement products.
The system automates both: surfacing what is running out (per holder, worst-first), and
proposing a correct, same-owner, same-product-type replacement.

**How it is delivered today.** A Python refresher pulls fresh data from the company
PostgreSQL database and writes it into a **standalone HTML file** (one common dashboard +
one per holder). Dashboard V1 then uploads every file into `tech_team_outputs.ph_task`
every hour. There is **no web server, no MySQL, no local database** — that was the
original OSPM design (see [README § Legacy](README.md#legacy--original-implementation)).

---

## Recommended reading order

1. **[README.md](README.md)** — what runs today, features, DB, structure, how to run.
2. **START-HERE.md** (this file) — orientation and key concepts.
3. **[BUSINESS_RULES.md](BUSINESS_RULES.md)** — the authoritative thresholds/rules table.
4. **[dashboard-v1/README.md](dashboard-v1/README.md)** — the live pipeline in detail.
5. **[dashboard-v2/README.md](dashboard-v2/README.md)** — the Remap + Product Detail build.
6. **[DEPLOYMENT.md](DEPLOYMENT.md)** — how it is scheduled and operated (cron).
7. **[HANDOVER.md](HANDOVER.md)** — current status, known gaps, next steps.
8. **`docs/evidence/` D01–D11** and **`daily_works_logs/`** — archival decision trail.

---

## Repository structure (orientation)

```text
dashboard-v1/     ★ LIVE  — refresh + per-holder generation + hourly upload to ph_task
dashboard-v2/       stock + Remap + Product Detail (manual refresh; not on cron)
scripts/            ORIGINAL Flask reference implementation (business-logic source of truth)
docs/evidence/      dated OSPM deliverable records D01–D11 (archival)
daily_works_logs/   dated PSLD daily records (archival)
config/ data/ deploy/   LEGACY OSPM assets (not used by the live pipeline)
README / START-HERE / BUSINESS_RULES / ARCHITECTURE / DEPLOYMENT / HANDOVER / CHANGELOG
```

See [README § 4](README.md#4-repository-structure) for the full annotated tree.

---

## Component responsibilities

- **`dashboard-v1/refresh_stock_dashboard.py`** — connects to PostgreSQL, runs
  `sql/dashboard_queries.sql`, reproduces the status/velocity/title logic in Python,
  writes the common `stock_dashboard.html` and one dashboard per holder, then calls the
  uploader. This is the live entry point.
- **`dashboard-v1/upload_stock_dashboards.py`** — UPSERTs each dashboard into
  `tech_team_outputs.ph_task` (common → `Bietrick`; holders → exact raw DB `user_name`).
- **`dashboard-v1/run_hourly.sh`** — cron wrapper: single-run lock, full logging,
  self-locating path (safe to move the project).
- **`dashboard-v2/refresh_stock_dashboard.py`** — same as V1 plus the `remap` and
  `productDetail` datasets; generates common + per-holder V2 files. Manual only.
- **`scripts/*`** — the original Flask app; not deployed, kept as the rules reference.

---

## Key concepts

- **Portfolio Holder** — the owner of a SKU, taken from `order_transaction.user_name`
  (== `analytics.ph_segment.user_name`). Each holder sees only their own SKUs.
- **Status waterfall** — velocity from 7/14/30-day sales (a window needs ≥7 units);
  days-remaining = stock / velocity → CRITICAL/LOW/HEALTHY/OVERSTOCKED/NO DATA.
- **OOS product (Remap, V2)** — a SKU with stock ≤ 5. Its alternative must have stock > 10,
  in the same location, belonging to the same holder.
- **Remap ladder** — `COALESCE(P0,P1,P2,P3)`. **P0** is the primary colour-code SKU matcher
  (works without `parent_sku`); P1/P2/P3 are `parent_sku` parts-count tiers.
- **Title chain** — location-aware: UK→uk,us,de,global; US→us,uk,de,global;
  Germany→de,uk,us,global.

See [BUSINESS_RULES.md](BUSINESS_RULES.md) for exact values and code locations.

---

## Important files to understand first

1. `dashboard-v1/sql/dashboard_queries.sql` — the data pipeline (`base_product_dataset`).
2. `dashboard-v1/refresh_stock_dashboard.py` — `compute_avg` / `compute_status` /
   `get_title` / `generate_holder_dashboards` (the live logic).
3. `dashboard-v1/upload_stock_dashboards.py` — the `ph_task` UPSERT and `assigned_user` rule.
4. `dashboard-v2/sql/dashboard_queries.sql` — the added `remap_dataset` (P0…P3 ladder).
5. `BUSINESS_RULES.md` — so you don't change a threshold in one place only.

---

## New developer checklist

- [ ] Read README.md (what runs today, DB, structure, how to run).
- [ ] Read BUSINESS_RULES.md; find each threshold in the live SQL/Python.
- [ ] Run `cd dashboard-v1 && DASHBOARD_UPLOAD=0 python3 refresh_stock_dashboard.py` and
      open the generated `stock_dashboard.html` in a browser.
- [ ] Open one file in `dashboard-v1/portfolio_holders/` and confirm it shows one holder.
- [ ] Read DEPLOYMENT.md; confirm the hourly crontab line and the logs.
- [ ] Trace one CRITICAL SKU: `dashboard_queries.sql` → Python status → the HTML row.
- [ ] Skim `docs/evidence/` D01–D11 for the "why" behind the business rules.
