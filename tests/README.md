# tests/ — placeholder

No automated tests exist yet. This is a **known gap** (HANDOVER §Known Technical
Risks, skills.md §Suggested Improvements): all verification to date is manual SQL.

## Priority test targets (highest value first)

1. **Velocity waterfall** (`compute_status` in `dashboard_server.py`) — 7/14/30-day
   windows, 7-unit minimum sample, the CRITICAL/LOW/HEALTHY/OVERSTOCKED/NO DATA tiers.
   Thresholds are authoritative in [`../BUSINESS_RULES.md`](../BUSINESS_RULES.md).
2. **Deduplication** — one row per `mapped_sku` (`amazon_variants`, `DISTINCT ON`),
   `(mapped_sku, image_url)` for sub-images (D02/D03).
3. **Remap scoring** — same-holder constraint and P1/P2/P3 parts-count priority,
   plus parent-SKU score tuple `(site_rank, -same_parts, has_color, has_parent)` (D09).

Suggested layout when implemented: `tests/dashboard/`, `tests/remap/`, `tests/sync/`,
`tests/integration/`. Recommended runner: `pytest` (add to `requirements.txt`).
