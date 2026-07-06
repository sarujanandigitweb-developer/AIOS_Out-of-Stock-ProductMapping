# Stock Dashboard — Automated Data Refresh

This folder contains a **standalone** dashboard and a script that refreshes its
embedded data directly from the company PostgreSQL database.

```
dashboard/
├── stock_dashboard.html          # the standalone dashboard (open directly in a browser)
├── refresh_stock_dashboard.py    # refreshes ONLY the embedded data block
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
[INFO] Loaded product table (7072 SKUs from location_wise_inv_stock ∩ holder ∩ amazon listing)
[INFO] Loaded summary cards        (ALL: CRIT=35 LOW=15 HEALTHY=77 OVER=793 NODATA=6152 TOTAL=7072)
[INFO] Loaded portfolio holders    (24 holders)
[INFO] Loaded marketplace summary  (UK/US/Germany/ALL status counts)
[INFO] Generated embedded dashboard data (6811.3 KB)
[INFO] Updated stock_dashboard.html
[INFO] Refresh completed successfully
```

Exit code `0` = success. Any non-zero exit code means the HTML was **not** changed.

## 4. Schedule daily execution (cron)

Edit the crontab (`crontab -e`) and add — this runs every day at **06:00**:

```cron
# Refresh the standalone Stock Dashboard every day at 06:00
0 6 * * * cd /home/led-247/Downloads/PH_Out-of-Stock-Product-Mapping/dashboard && \
  . ./.env && /usr/bin/python3 refresh_stock_dashboard.py >> refresh.log 2>&1
```

Notes:
- `. ./.env` loads the credentials; drop it if you set them another way.
- All `[INFO]`/`[ERROR]` lines are appended to `dashboard/refresh.log`.
- Use an absolute path to `python3` (find it with `which python3`).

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
