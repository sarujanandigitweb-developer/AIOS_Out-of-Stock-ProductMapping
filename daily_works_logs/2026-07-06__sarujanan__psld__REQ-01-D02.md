# SKILL FILE — DAILY KNOWLEDGE EXTRACTION
# DIGITWEB LK LTD · Daily Skill Increment System · v3.0

---

## MANDATORY METADATA BLOCK

| Field | Value |
|-------|-------|
| date | 2026-07-06 |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-01 — PH Individual Dashboard Automation (generate → upload → schedule → validate) |
| requirement_id | REQ-01 |
| deliverable_id | D02 |
| status | Completed |
| evidence_location | daily_task.tbl_psld_sarujanan (D02-A01..D02-A05) + daily_works_logs/2026-07-06__sarujanan__psld_daily-activities.csv + dashboard-v1/portfolio_holders/ (24 HTML + manifest.json) + dashboard-v1/logs/dashboard_refresh.log (RUN 2026-07-06 16:00 SUCCESS) + tech_team_outputs.ph_task (25 PSLD rows) |
| blos_keys_used | none — status/velocity thresholds remain hardcoded (inherited from D01) and are still flagged for BLOS migration; common-user 'Bietrick' and task_id template are constants in upload_stock_dashboards.py |
| hardcoded_thresholds | status days: CRITICAL <= 7, LOW <= 21, HEALTHY <= 90, else OVERSTOCKED; velocity waterfall trigger = 7 units (7d/14d/30d); COMMON_USER = 'Bietrick'; cron cadence = hourly (0 * * * *); company DB = order_management_copy @ 149.28.134.54:5435 |
| three_am_standard | PASS |
| llm_queryable | TRUE |
| company_knowledge_candidate | TRUE |
| domain | Inventory \| Amazon \| Portfolio Stock Dashboard \| Automation \| Database |
| User | PH Team |
| Benefit status | Pass — every Portfolio Holder now receives an individual auto-generated dashboard, auto-uploaded to tech_team_outputs.ph_task hourly, with assigned_user matching the exact database name (24/24 verified) |

## File path (fill after saving):
# 2026-07-06__sarujanan__psld__REQ-01-D02.md

---

## 1. SYSTEM STATE

- After D01 (2026-07-03) a **single** standalone `stock_dashboard.html` was produced from the company PostgreSQL via MCP. There was **no per-holder dashboard**, **no upload path**, and **no schedule** — regeneration was a manual, interactive MCP run.
- The dashboard base dataset was built in `sql/dashboard_queries.sql` (`base_product_dataset`), with `holder_raw = h.user_name` carrying the raw Portfolio-Holder name straight from `order_transaction.user_name`.
- A `norm_holder()` helper existed in `refresh_stock_dashboard.py` (`.strip().title()` + a `NAME_MAP` substitution) and was used to group and label the dashboard, i.e. the display name was already diverging from the raw database name.
- The task-feed table `tech_team_outputs.ph_task` was already the delivery target for other projects (WLSP / ph-asin / SOCCGAP), keyed by `(project_code, assigned_user)`; no PSLD rows existed yet.

---

## 2. WHAT CHANGED TODAY

- **Individual PH dashboard generation.** `generate_holder_dashboards()` now filters the single base dataset per Portfolio Holder and writes one standalone HTML per holder into `portfolio_holders/` (24 holder files + the common dashboard = 25 outputs), each preserving the D01 template (layout, CSS/JS, embedded-data + fetch-shim pattern) with only that holder's rows and recomputed summary cards.
- **Manifest as source of truth.** Generation writes `portfolio_holders/manifest.json` with one entry per holder carrying BOTH `portfolio_holder` (normalized display label / filename) AND `assigned_user` (the EXACT raw `order_transaction.user_name`). The two names are now stored separately instead of one normalized value doing double duty.
- **Automated upload.** `upload_stock_dashboards.py` reads the manifest and idempotently UPSERTs each dashboard into `tech_team_outputs.ph_task` keyed on `(project_code='PSLD', assigned_user)`: common dashboard → `Bietrick`, every holder → its raw `assigned_user`. Existing rows UPDATE (html_content, task_id, version, description, updated_at); missing rows INSERT; `action_took_*` and other projects' rows are never touched.
- **Hourly scheduling.** Added `run_hourly.sh` (sets HOME/PATH for cron's minimal env, optional `.env`, `flock` to prevent overlap, appends a structured RUN record — start/end/duration/generated/uploaded/inserted/updated/failed/exit/status — to `logs/dashboard_refresh.log`) and installed the crontab entry `0 * * * * .../run_hourly.sh`. It orchestrates only; it does not change any generation, upload, or SQL logic.
- **assigned_user correctness fix.** Removed all name transformation from the upload path so `assigned_user` is the EXACT database `user_name`. The raw name is captured at generation time into `manifest.assigned_user` and used verbatim on upload — no `NAME_MAP`, no `norm_holder()`, no casing/space/bracket change, no reverse-guessing. `norm_holder()` now feeds ONLY the display label and file name.

---

## 3. POSTGRESQL / MCP FINDING

- **"ph_category" source of truth = `analytics.ph_segment`.** No literal `ph_category` table exists; the canonical Portfolio-Holder names live in `analytics.ph_segment.user_name` (24 distinct values).
- **`analytics.ph_segment.user_name` == `public.order_transaction.user_name`**, character-for-character. Because the dashboard base query already reads `order_transaction.user_name` as `holder_raw`, the correct raw name was already flowing into generation — the corruption was introduced only afterward by `norm_holder()`.
- **Raw spellings are deliberately un-pretty** and must be preserved verbatim: e.g. `paulr`, `thanucha`, `preethi`, `Illakkiya`, `mothajini`, `prasath`, `shimee`, `Saranya`, `thuwaraga`, `utharsika`, `Tharsiga(nelli)`, `Tharsika(jaffna)`. Mixed casing and bracketed suffixes are part of the key, not noise.
- **`tech_team_outputs.ph_task` upsert key** is `(project_code, assigned_user)`; `Bietrick` already exists there under other project codes, so the PSLD upsert is correctly scoped by `project_code='PSLD'` to avoid colliding with WLSP / ph-asin / SOCCGAP rows.
- **Verification join** (`ph_task` PSLD holders ⨝ `analytics.ph_segment`): 24 holder rows, 24 category names, **24 exact matches, 0 unmatched** either direction (common `Bietrick` excluded from the comparison).

---

## 4. GAP FOUND

- **Normalized name leakage (root cause).** `norm_holder()` applied `.strip().title()` + `NAME_MAP` (e.g. `paulr`→`Paulroshan`, `thanucha`→`Thanucha Intern`, `Tharsiga(nelli)`→`Tharshika - Nelliady`) during generation; the normalized value was written into the manifest and then into `assigned_user`, so the upsert key no longer matched the database name. A downstream consumer joining `ph_task.assigned_user` to `ph_segment.user_name` would silently miss those rows.
- **Fragile reverse-lookup.** The earlier upload path attempted to recover the raw name via a SKU-majority vote against the live sku→user_name map — non-deterministic and dependent on embedded SKUs; it produced inconsistent names run-to-run. Now removed.
- **No `assigned_user` in legacy manifests.** Manifests written before this fix lacked the field; the upload keeps a guarded fallback (derive from DB, log a warning) rather than crashing — but the correct path is always the manifest value.
- **Thresholds still hardcoded** (status day bands, velocity trigger) — inherited from D01, no BLOS key yet.

---

## 5. VALIDATION RULE ADDED OR CHANGED

- **Raw assigned_user rule (NEW / GOVERNING):**
  `IF uploading a Portfolio-Holder dashboard THEN assigned_user = the EXACT order_transaction.user_name (== analytics.ph_segment.user_name) recorded in manifest.assigned_user; DO NOT apply NAME_MAP, norm_holder(), title-casing, trimming, or bracket changes.`
  `IF manifest.assigned_user is missing (legacy) THEN derive from the live DB map and log a warning; NEVER fall back to a normalized display name.`
- **Idempotent upsert rule (RE-AFFIRMED):**
  `IF a row exists for (project_code='PSLD', assigned_user) THEN UPDATE html_content/task_id/version/description/updated_at only; ELSE INSERT; NEVER modify action_took_* or rows of other project_codes.`
- **Per-holder filter rule:** `each holder dashboard contains ONLY rows where holder_raw = that holder; summary cards are recomputed from the filtered set, not copied from the common dashboard.`
- **Post-run verification rule:** `after every change, every PSLD assigned_user (excluding Bietrick) MUST exactly match a analytics.ph_segment.user_name — 24/24 with zero unmatched.`

---

## 6. FAILURE MODE OR EDGE CASE

- **Name-key drift:** any accidental reintroduction of `norm_holder`/`NAME_MAP` into the upload path silently changes the upsert key, creating duplicate rows (one normalized + one raw) and orphaning joins. Guarded by the post-run 24/24 match check.
- **Overlapping cron runs:** a slow run could overlap the next hour; `flock -n` on `logs/.refresh.lock` skips the second run and logs `RUN SKIPPED` instead of double-uploading.
- **Cron minimal environment:** `psycopg2` (user site-packages) and credentials are invisible under cron's bare env; `run_hourly.sh` restores `HOME`/`PATH` and optionally sources `.env`, otherwise the run fails silently. Absolute `python3` path is required.
- **New holder appears / holder disappears:** a brand-new `user_name` auto-produces a new dashboard + INSERT; a holder that stops selling is NOT auto-deleted from `ph_task` (row goes stale). No delete/retire logic yet.
- **Non-deterministic product title tie** (~0.8% of rows, inherited from D01): affects only `product_name`, never stock/status/holder/assigned_user.

---

## 7. DECISIONS MADE TODAY

- **Separate identity from display.** Store the raw DB name (`assigned_user`) and the pretty name (`portfolio_holder`) as two distinct manifest fields; the raw one is the only value that ever reaches the database. This is the whole fix in one sentence.
- **Manifest as the single hand-off contract** between generation and upload — upload does no DB name resolution of its own when the manifest is present, removing the fragile vote.
- **Orchestrate, don't refactor, for scheduling.** `run_hourly.sh` wraps the existing entrypoint unchanged; cadence, locking, and logging live in the wrapper so generation/upload/SQL stay byte-for-byte as delivered.
- **Scope the upsert by project_code** so shared names like `Bietrick` never collide across projects in the shared `ph_task` table.
- **Verify against the source of truth, not the display list** — the acceptance test is a SQL join to `analytics.ph_segment`, not a visual name check.

---

## 8. COMPANY KNOWLEDGE EXTRACT

Reusable intelligence for future projects/departments:

- **Identity-vs-display separation (REUSABLE PATTERN):** when a human-facing label is normalized for readability, NEVER let the normalized value become a database key. Carry the raw source value alongside the display value and key all joins/upserts on the raw one. Normalization is a view concern, not a storage concern.
- **Manifest hand-off (REUSABLE PATTERN):** a generation step should emit a manifest that records, per artifact, both its file and its exact destination key. Downstream upload reads the key verbatim — no re-derivation, no voting, no guessing — which makes the pipeline deterministic and idempotent.
- **Raw-name governance (REUSABLE RULE, PSLD-specific):** Portfolio-Holder identity = exact `analytics.ph_segment.user_name` == `order_transaction.user_name`; preserve mixed case and bracketed suffixes (`Tharsiga(nelli)`, `utharsika`, `paulr`). Any mapping table for these names is a bug, not a feature.
- **Cron-wrapper pattern (REUSABLE):** wrap an existing unattended job in a shell runner that (a) restores HOME/PATH + sources `.env`, (b) `flock`s a lockfile to prevent overlap, (c) appends a structured start/end/duration/counters/exit record to a log. The business script stays unchanged; operability is added around it.
- **Shared-table scoping (REUSABLE):** when many projects write to one feed table (`tech_team_outputs.ph_task`), always scope reads/writes by `project_code` so shared assigned_user values (e.g. a common account) don't cross-contaminate.
- **Acceptance = source-of-truth join (REUSABLE):** validate identity fields by joining back to the canonical table and asserting exact-match count + zero unmatched both directions, rather than eyeballing a rendered list.

---

## 9. LLM STANDARD CHECK

- Terminology consistent (assigned_user, holder_raw, manifest, upsert, source of truth): **TRUE**
- Business rules explained as IF/THEN with concrete conditions: **TRUE**
- Assumptions documented (raw==display separation, manifest contract, project_code scoping): **TRUE**
- Edge cases documented (name-key drift, overlapping cron, minimal env, new/retired holder): **TRUE**
- Evidence referenced (24/24 match, cron RUN 16:00 SUCCESS 25/25/0, ph_task PSLD rows, manifest, log): **TRUE**
- Another developer/LLM can continue independently (retire-logic gap + BLOS migration stated): **TRUE**
- LLM queryable / 3 AM standard: **TRUE / PASS**

### NEXT ACTIONS
1. Add retire/soft-delete logic for holders who disappear from `order_transaction` so stale `ph_task` rows don't linger.
2. Migrate the hardcoded status/velocity thresholds into BLOS keys (carried over from D01).
3. Add a lightweight post-upload assertion inside the pipeline that fails the run if any PSLD `assigned_user` is absent from `analytics.ph_segment` (turn the manual verify into an automated gate).
4. Add monitoring/alerting on the cron log (e.g. flag `FINAL STATUS : FAILED` or a missed hour).
