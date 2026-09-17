# Stock Dashboard — Automated Data Refresh

This folder contains a **standalone** dashboard and a script that refreshes its
embedded data directly from the company PostgreSQL database.

```
dashboard-v1/
├── stock_dashboard.html          # the standalone common dashboard (open in a browser)
├── refresh_stock_dashboard.py    # refresh data + generate per-holder files + upload
├── upload_stock_dashboards.py    # UPSERT dashboards into tech_team_outputs.ph_task
├── run_hourly.sh                 # cron wrapper (lock + logging; self-locating path)
├── portfolio_holders/            # generated per-holder dashboards + manifest.json
├── logs/                         # dashboard_refresh.log, cron.log
└── sql/
    └── dashboard_queries.sql     # all SQL (same business logic as db_sync.py)
```

The browser **never** connects to PostgreSQL, runs SQL, or needs Flask.
`refresh_stock_dashboard.py` runs on a server/cron, pulls fresh data, and rewrites
only one block inside the HTML.

---

## What gets updated

The script replaces **only** the content between these two markers in
`stock_dashboard.html`:

```html
<!-- DASHBOARD_DATA_START -->
<script>
var EMBEDDED_DASHBOARD_DATA = { ... };
</script>
<!-- DASHBOARD_DATA_END -->
```

Everything else — HTML, CSS, JavaScript, layout, and business logic — is left
**byte-for-byte untouched**. The dashboard's JavaScript reads
`EMBEDDED_DASHBOARD_DATA` through its built-in `fetch()` shim, so no other change
is needed.

---

## 1. Configure PostgreSQL credentials

Credentials are read from environment variables (sensible defaults are built in):

| Variable            | Default                 | Description                    |
|---------------------|-------------------------|--------------------------------|
| `DB_HOST`           | `149.28.134.54`         | PostgreSQL host                |
| `DB_PORT`           | `5435`                  | PostgreSQL port                |
| `DB_NAME`           | `order_management_copy` | Database name                  |
| `DB_USER`           | `temp_user`             | Username                       |
| `DB_PASSWORD`       | `12we34rt`              | Password                       |
| `DB_CONNECT_TIMEOUT`| `20`                    | Connection timeout (seconds)   |
| `DASHBOARD_HTML`    | `./stock_dashboard.html`| Target HTML file (optional)    |
| `DASHBOARD_SQL`     | `./sql/dashboard_queries.sql` | SQL file (optional)      |

Recommended: keep secrets out of the crontab by putting them in a file:

```bash
# dashboard/.env  (chmod 600)
export DB_HOST=149.28.134.54
export DB_PORT=5435
export DB_NAME=order_management_copy
export DB_USER=temp_user
export DB_PASSWORD=12we34rt
```

## 2. Install the one dependency

```bash
pip install psycopg2-binary
```

## 3. Run manually

```bash
cd dashboard
python3 refresh_stock_dashboard.py
```

Expected output:

```
[INFO] Connected to PostgreSQL (149.28.134.54:5435/order_management_copy as temp_user)
[INFO] Loaded product table (~8200 SKUs from location_wise_inv_stock ∩ holder ∩ amazon listing)
[INFO] Loaded summary cards        (ALL: CRIT=… LOW=… HEALTHY=… OVER=… NODATA=… TOTAL=~8200)
[INFO] Loaded portfolio holders    (~30 holders)
[INFO] Loaded marketplace summary  (UK/US/Germany/ALL status counts)
[INFO] Generated embedded dashboard data (…KB)
[INFO] Updated stock_dashboard.html (common — all portfolio holders)
[INFO] Generated ~30 portfolio-holder dashboards -> portfolio_holders (manifest.json written)
[INFO] Upload phase: uploaded=31 inserted=0 updated=31 failed=0 (of 31 generated)
[INFO] Refresh completed successfully
```

(SKU/holder counts vary with the live data.)

Exit code `0` = success. Any non-zero exit code means the HTML was **not** changed.

## 4. Schedule hourly execution (cron)

`refresh_stock_dashboard.py` does everything in one run: generate the common
dashboard → generate every Portfolio-Holder dashboard → **upload all of them into
`tech_team_outputs.ph_task`** (see §6). Edit the crontab (`crontab -e`) — runs at
the top of every hour:

```cron
# Refresh + upload the Stock Dashboards every hour
0 * * * * /home/led-247/PH_Out-of-Stock-Product-Mapping/dashboard-v1/run_hourly.sh \
  >> /home/led-247/PH_Out-of-Stock-Product-Mapping/dashboard-v1/logs/cron.log 2>&1
```

Notes:
- `run_hourly.sh` sources `dashboard-v1/.env` if it exists; otherwise the built-in
  credential defaults are used.
- It self-locates its own directory (no hardcoded path — safe to move the project) and
  takes a `flock` single-run lock so runs never overlap.
- Per-run records go to `logs/dashboard_refresh.log`; the crontab redirect above also
  appends stdout/stderr to `logs/cron.log`.

## 5. Per-Portfolio-Holder dashboards

Each run also writes one standalone dashboard per holder into `portfolio_holders/`
(`<name>_stock_dashboard.html`), containing only that holder's SKUs (identical
HTML/CSS/JS; only the embedded data differs). New holders are picked up automatically and
files for holders who no longer appear are removed. A `manifest.json` records, per file,
the display name, the **exact raw** `assigned_user`, and the SKU/critical counts — it is
the source of truth for the upload step.

## 6. Automatic upload into `tech_team_outputs.ph_task`

`upload_stock_dashboards.py` pushes the generated HTML into the task feed table,
reusing the **same** `DB_CONFIG` (no duplicate credentials):

- **Step 1** — the common dashboard → `assigned_user = 'Bietrick'`.
- **Step 2** — every Portfolio Holder → `assigned_user = <EXACT raw DB user_name>`,
  taken verbatim from `order_transaction.user_name` (identical to
  `analytics.ph_segment.user_name`, the Portfolio-Holder/category source of truth).
  The generation step records this raw value per dashboard in `manifest.json`
  (`assigned_user`), and the upload uses it **as-is** — NO `NAME_MAP`, NO `norm_holder`,
  no casing/space/bracket change. `norm_holder` is used only for the dashboard's
  display label and file name, never for `assigned_user`.
- Fields: `project_name='Portfolio Stock Level Dashboard'`, `project_code='PSLD'`,
  `task_name='Amazon Stock Level Dashboard'`, `task_id='PSLD_<name>_stock_Dashboard-V1'`,
  `team='Technical'`, `developer='Sarujanan'`, `phase_level=1`, `version_level=1`,
  `version_status='released'`, `assigned_user_team='ph_priors'`;
  `action_took_by` / `action_took_date_time` left NULL; `id` is an identity column.
- **Idempotent UPSERT** keyed on `(project_code='PSLD', assigned_user)` — updates the
  existing PSLD row (html_content, task_id, version, description, updated_at) or inserts
  a new one. It never touches `action_took_*` or rows of other projects (`Bietrick`
  also exists under WLSP / ph-asin / SOCCGAP).
- Run on its own with `python3 upload_stock_dashboards.py`; skip it inside the refresh
  with `DASHBOARD_UPLOAD=0`.

---

## Error handling / safety

- If PostgreSQL is **unavailable** (or any query/build step fails), the script
  logs `[ERROR] ...`, **keeps the previous embedded data**, and exits with a
  **non-zero** status. The existing `stock_dashboard.html` is never left broken.
- The new data is written to a temp file and then **atomically** swapped into
  place, so the HTML is never half-written.
- If the `DASHBOARD_DATA_START/END` markers are missing, the script refuses to
  modify the file.

## Business logic (unchanged)

`sql/dashboard_queries.sql` reproduces the original pipeline
(`db_sync.py` + `dashboard_server.py`):

- **Stock** ← `location_wise_inv_stock` (UK/US/Germany)
- **Sales velocity** ← `order_transaction` (last 30 days) → 7/14/30-day waterfall
- **Product name / Platform** ← `listing_data` **WHERE `which_channel_name='amazon'`** (Amazon only)
- **Portfolio holder** ← `order_transaction.user_name` (excludes null/empty → no "Unassigned PH")
- **Inclusion rule** ← stock ∩ holder ∩ amazon-listing
- Status thresholds (CRITICAL ≤7d, LOW ≤21d, HEALTHY ≤90d, else OVERSTOCKED),
  per-marketplace title priority, and holder name-normalization are applied in
  Python inside `refresh_stock_dashboard.py`, exactly as in
  `db_sync.sync_dashboard_cache()`.
