# HANDOVER — Portfolio Stock Level Dashboard (PSLD)

> For the next developer. Read [START-HERE.md](START-HERE.md) and
> [BUSINESS_RULES.md](BUSINESS_RULES.md) first; this file covers current status, what
> lives where, known gaps, risks, and next steps.

---

## Current status

- **Dashboard V1 — LIVE.** Refreshes hourly via cron (`dashboard-v1/run_hourly.sh`),
  generates the common dashboard + one dashboard per Portfolio Holder (~30), and UPSERTs
  all of them into `tech_team_outputs.ph_task`. Recent runs complete in ~40–60 s with
  `failed=0`.
- **Dashboard V2 — built & validated, manual.** Same stock dashboard **plus Remap +
  Product Detail**. It is refreshed by hand, is **not** on cron, and does **not** upload
  to `ph_task` (deferred by design). Its data is only as fresh as the last manual run.
- **`scripts/` (original OSPM Flask app) — not deployed.** Kept as the authoritative
  reference for the business logic that V1/V2 reproduce.

---

## What lives where

| Path | Role | Live? |
|---|---|---|
| `dashboard-v1/` | stock dashboard: refresh + per-holder + hourly `ph_task` upload | ★ yes |
| `dashboard-v2/` | stock + Remap + Product Detail; manual refresh | built, manual |
| `scripts/` | original Flask reference implementation (rules source of truth) | no |
| `docs/evidence/` (D01–D11) | dated OSPM decision records | archival |
| `daily_works_logs/` (D01–D04) | dated PSLD daily records | archival |
| `config/`, `data/`, `deploy/` | LEGACY OSPM assets (YAML, Excel, systemd) | not used |
| root `dashboard.html`, `stock_dashboard.html` | old standalone exports (Jul 2026) | superseded |
| `dashboard-v2 remap one option/` | superseded experiment | not used |

---

## Known gaps & risks

### Operational
- **V2 is stale unless run manually.** No scheduler and no `ph_task` link. If V2 needs to
  stay current, add a wrapper + cron + a distinct `Dashboard-V2` `task_id`
  (see [DEPLOYMENT.md § 3](DEPLOYMENT.md)).
- **Threshold duplication.** Day thresholds (7/21/90) exist in both Python (`refresh_*`)
  and SQL (`remap_dataset`). Changing one place silently diverges the two — the
  [BUSINESS_RULES governance table](BUSINESS_RULES.md#governance-rule) is the mandatory
  checklist.
- **DB connection timeouts.** The shared PostgreSQL host occasionally times out; a failed
  run leaves the previous good dashboards in place and the next hour recovers. Watch for
  connection-pool exhaustion on the server side.

### Data quality (upstream, not code)
- **`parent_sku` coverage is sparse**, so the Remap P1/P2/P3 tiers rarely fire; **P0
  (colour matcher) carries the suggestions.** New `parent_sku` / `selected_variations` /
  `listing_url` columns were added to `listing_data` — their coverage has **not** been
  audited yet.
- **Equal-length title tiebreak (~0.6–1%).** The title selection has no final tiebreaker
  when two candidates are equal length; a `, ref_id ASC` tiebreaker was proposed but not
  applied.

### Engineering
- **No automated tests.** Verification is manual/SQL. Priority targets: velocity waterfall,
  status tiers, the Remap P0 matcher, and the `assigned_user` = raw-name rule
  (see [tests/README.md](tests/README.md)).

---

## Known technical risks

- **Wrong `assigned_user` on upload** — must stay the exact raw `order_transaction.user_name`.
  Any normalization here corrupts the `ph_task` mapping. Enforced in
  `upload_stock_dashboards.py`; do not "clean up" that value.
- **IDE re-saving the large HTML** — `stock_dashboard.html` is tens of MB; an editor left
  open can re-save a stale copy over a fresh generation. Keep it closed during runs.
- **Threshold drift** — see governance gap above.
- **Single shared DB credential (`temp_user`)** — used by several projects; be mindful of
  connection limits.

---

## Recommended next steps

1. **Audit new `listing_data` columns** (`parent_sku`, `selected_variations`,
   `listing_url`) and, if coverage is now good, verify whether the Remap P1/P2/P3 tiers
   start contributing.
2. **Decide V2's cadence** — either schedule it (wrapper + cron + `Dashboard-V2` task_id)
   or document it as an on-demand build.
3. **Apply the title tiebreaker** (`, ref_id ASC`) if the ~1% equal-length ambiguity
   matters for the affected SKUs.
4. **Add automated tests** for the velocity waterfall, status tiers, and the Remap P0
   matcher.
5. **Externalise the day thresholds** to one shared location read by both the Python
   refresher and the SQL, removing the drift risk.

---

## Historical deliverables

The original OSPM build was delivered across D01–D11 (27 May – 10 Jun 2026); the PSLD
standalone/Remap work is recorded in `daily_works_logs/` (D01–D04, Jul 2026). Those dated
records are archival evidence and are intentionally left unedited. See
[CHANGELOG.md](CHANGELOG.md) for the milestone summary.
