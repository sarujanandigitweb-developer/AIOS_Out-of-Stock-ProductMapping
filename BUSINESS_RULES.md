# BUSINESS RULES — Portfolio Stock Level Dashboard (PSLD)

> **Single authoritative source for every business threshold and rule.**
> The values are unchanged from the original OSPM system — the live standalone pipeline
> reproduces them exactly. Each rule cites **both** its live location (in `dashboard-v1/`
> / `dashboard-v2/`) **and** the original reference in `scripts/`. Before changing any
> value, read the **Governance Rule** at the bottom and update **every** listed location.

---

## Dashboard Status Rules

Computed in `dashboard-v1/refresh_stock_dashboard.py` → `compute_status()` (constants
`CRIT, LOW, OVER = 7, 21, 90` at line 62; logic lines 71–78). Identical in
`dashboard-v2/refresh_stock_dashboard.py`. Original reference:
`scripts/dashboard_server.py compute_status()`.

| Status | Condition (days remaining) | Live source |
|---|---|---|
| **CRITICAL** | `days <= 7` (`CRIT`) | refresh_stock_dashboard.py:62,75 |
| **LOW** | `8 ≤ days ≤ 21` (`LOW`) | refresh_stock_dashboard.py:62,76 |
| **HEALTHY** | `22 ≤ days ≤ 90` (`OVER`) | refresh_stock_dashboard.py:62,77 |
| **OVERSTOCKED** | `days > 90` | refresh_stock_dashboard.py:78 |
| **NO DATA** | `avg_per_day == 0` (no qualifying velocity) | refresh_stock_dashboard.py:72 |

**Days remaining** = `stock / avg_per_day`.

**Velocity waterfall** (a window needs ≥ 7 units before it is trusted) —
`compute_avg()` (lines 64–69):
```
if   sold_7d  >= 7: avg = sold_7d  / 7
elif sold_14d >= 7: avg = sold_14d / 14
elif sold_30d >= 7: avg = sold_30d / 30
else:               avg = 0    → NO DATA
```
The 7-unit minimum stops a single sale from distorting velocity (e.g. 1 sale → false
OVERSTOCKED).

---

## Out-of-Stock Rules (Remap — Dashboard V2)

| Rule | Value | Live source |
|---|---|---|
| Out-of-stock threshold | `stock <= 5` | dashboard-v2/refresh_stock_dashboard.py:58 (`OOS_THRESHOLD`) |
| Minimum alternative stock | `stock > 10` | dashboard-v2/refresh_stock_dashboard.py:59 (`MIN_ALT_STOCK`) |
| Remap locations | `UK, US, Germany` (not ALL) | dashboard-v2/refresh_stock_dashboard.py:56 (`REMAP_LOCATIONS`) |

Both thresholds are passed into `sql/dashboard_queries.sql` `remap_dataset` as
`%(oos)s` / `%(min_alt)s`. Original reference: `scripts/remap_server.py`
(`OUT_OF_STOCK_THRESHOLD = 5`, `MIN_ALT_STOCK = 10`).

---

## Remap Eligibility & Alternative Rules

A SKU is eligible for a remap suggestion when its stock is **≤ 5** in that location. A
suggested alternative must:
- have stock **> 10** in the **same location**, and
- belong to the **same portfolio holder** (hard rule — a SQL join, not a soft filter;
  cross-holder remap is prohibited), and
- match the product structure per the ladder below.

If no qualifying alternative exists → `remap_status = NO_ALTERNATIVE` (never fall back to
another holder's product). Otherwise `remap_status = REMAP_AVAILABLE`.

Source: `dashboard-v2/sql/dashboard_queries.sql` `remap_dataset` (`remap_status` ~line
311); original reference `scripts/remap_server.py REMAP_QUERY`.

---

## Remap Suggestion Ladder (P0 → P1 → P2 → P3)

The suggestion is chosen by `COALESCE(P0, P1, P2, P3)` in
`dashboard-v2/sql/dashboard_queries.sql` `remap_dataset`.

| Priority | Rule | Notes |
|---|---|---|
| **P0** | Colour-code SKU matcher: same base signature (strip the colour suffix per `+`-segment), same parts count, same holder, stock > 10 | **Primary path — needs no `parent_sku`** (remap_dataset ~line 261) |
| **P1** | Same `parent_sku` base + same parts count | parent_sku tier (~line 279) |
| **P2** | Same parts count, different base | parent_sku tier |
| **P3** | Any same-holder sibling with stock > 10 | last-resort fallback |

`parts = number of "+" segments in the SKU`. In the current data `parent_sku` coverage is
sparse, so **P0 carries the suggestions**; P1/P2/P3 are retained for completeness and
future data. Example: `PLTEBC+WCWYBM` (parts=2) → a parts=2 alternative, never a parts=3
combo.

---

## Product Title Rules (location-aware)

Resolved per marketplace with fallback (`get_title()` in
`dashboard-v1/refresh_stock_dashboard.py` lines 92–100; encoded in SQL for V2's
`remap_dataset`):

```
UK / ALL  → uk , us , de , global
US        → us , uk , de , global
Germany   → de , uk , us , global
```
- A missing site-specific title degrades **display only** and **never** drops a SKU from
  the counts (counts come from the base dataset, not the title).
- Titles come from `listing_data`; site values are matched as `UK` / `US` / `Germany`.

---

## Portfolio Holder & `assigned_user` Rules

- **Holder** = `order_transaction.user_name` (== `analytics.ph_segment.user_name`).
  Null/empty is excluded, so there is no "Unassigned" holder.
- **Display label / file name** may be normalized (`norm_holder`, `NAME_MAP`) for the
  dashboard heading and the `<name>_stock_dashboard.html` filename **only**.
- **`ph_task.assigned_user` must be the EXACT raw `user_name`** — character-for-character,
  no `NAME_MAP`, no `norm_holder`, no casing/space/bracket change
  (`upload_stock_dashboards.py`; see [PSLD assigned_user memory]).
- Each holder is sent replacements only from their **own** portfolio.

---

## Data-Source Rules

- **Company PostgreSQL `order_management_copy` is the only source** — read directly via
  `psycopg2`. No MySQL, no local database, no MCP in production.
- The browser never connects to a database; it reads the embedded `EMBEDDED_DASHBOARD_DATA`.
- **Inclusion rule:** a SKU appears only if it has `stock ∩ portfolio-holder ∩ active
  Amazon listing`.

---

## Governance Rule

**If any business threshold changes, update ALL of these locations:**

| Threshold | Locations to update |
|---|---|
| Days CRITICAL / LOW / OVERSTOCKED (7 / 21 / 90) | `dashboard-v1/refresh_stock_dashboard.py` (`CRIT/LOW/OVER`, `compute_status`); `dashboard-v2/refresh_stock_dashboard.py` (same); `dashboard-v2/sql/dashboard_queries.sql` `remap_dataset` CASE thresholds; reference `scripts/dashboard_server.py` + `scripts/remap_server.py` |
| Out-of-stock `= 5` | `dashboard-v2/refresh_stock_dashboard.py:58` (`OOS_THRESHOLD`); reference `scripts/remap_server.py` |
| Minimum alternative `> 10` | `dashboard-v2/refresh_stock_dashboard.py:59` (`MIN_ALT_STOCK`) and the `remap_dataset` CTEs; reference `scripts/remap_server.py` |
| Velocity waterfall (7/14/30, ≥7 units) | `refresh_stock_dashboard.py compute_avg()` (both v1 and v2) |
| Title chain | `get_title()` (v1) and `remap_dataset` title CASE (v2) |

> **Known governance gap:** the day thresholds live in both Python (`refresh_*`) and SQL
> (`remap_dataset`). A future improvement is to source them from one place. Until then,
> this table is the mandatory checklist for any threshold change.

[PSLD assigned_user memory]: memory note — `ph_task.assigned_user` = raw DB `user_name`.
