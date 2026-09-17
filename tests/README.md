# tests/ — placeholder

No automated tests exist yet. This is a **known gap** ([HANDOVER § Known gaps](../HANDOVER.md),
[skills.md § Suggested Improvements](../skills.md)): all verification to date is manual/SQL.

## Priority test targets (highest value first)

1. **Velocity waterfall + status tiers** — `compute_avg()` / `compute_status()` in
   `dashboard-v1/refresh_stock_dashboard.py` (7/14/30-day windows, the 7-unit minimum,
   the CRITICAL / LOW / HEALTHY / OVERSTOCKED / NO DATA tiers). Thresholds are authoritative
   in [`../BUSINESS_RULES.md`](../BUSINESS_RULES.md).
2. **Remap P0 matcher** — the colour-code sibling selection in
   `dashboard-v2/sql/dashboard_queries.sql` `remap_dataset` (same base signature + parts
   count + holder, stock > 10), and `COALESCE(P0,P1,P2,P3)` behaviour.
3. **`assigned_user` = raw DB name** — `upload_stock_dashboards.py` must write the exact
   `order_transaction.user_name` with no `NAME_MAP` / `norm_holder` applied.
4. **Title chain** — location-aware fallback in `get_title()` (v1) / `remap_dataset` (v2),
   including the "missing site title never drops a SKU from counts" invariant.

Suggested layout when implemented: `tests/dashboard/`, `tests/remap/`, `tests/upload/`.
Recommended runner: `pytest` (add to `requirements.txt`).

> Note: the original OSPM Flask reference logic lives in `scripts/` (`db_sync.py`,
> `dashboard_server.py`, `remap_server.py`); tests should target the **live** v1/v2 code,
> which reproduces those rules.
