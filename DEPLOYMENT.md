# DEPLOYMENT — Portfolio Stock Level Dashboard (PSLD)

> How the live pipeline is scheduled and operated. There is **no web server, no systemd
> unit, no MySQL, and no Cloudflare tunnel** — the current system is a Python refresher
> run hourly by cron. (The old Flask deployment is described in
> [README § Legacy](README.md#legacy--original-implementation).)

---

## 1. Environment

```
Python 3.8+
psycopg2 (pip install psycopg2-binary)   ← the only dependency
Network access to PostgreSQL 149.28.134.54:5435
cron (for the hourly V1 run)
```

Credentials come from environment variables with built-in defaults (see
[dashboard-v1/README.md § 1](dashboard-v1/README.md)). To override without editing code,
put them in `dashboard-v1/.env` (`chmod 600`) — `run_hourly.sh` sources it if present:

```bash
export DB_HOST=149.28.134.54
export DB_PORT=5435
export DB_NAME=order_management_copy
export DB_USER=temp_user
export DB_PASSWORD=12we34rt
```

---

## 2. Dashboard V1 — the scheduled job

`dashboard-v1/run_hourly.sh` is the cron wrapper. It:
- resolves its own directory (no hardcoded path — safe to move the project),
- takes a single-run `flock` lock (prevents overlapping runs),
- runs `refresh_stock_dashboard.py` (refresh → generate common + per-holder → upload),
- appends a full record (start/end/duration + generated/uploaded/inserted/updated/failed +
  status) to `logs/dashboard_refresh.log`,
- returns the script's exit code.

Install the crontab line (`crontab -e`) — top of every hour:

```cron
# Portfolio Stock Level Dashboard (PSLD) — hourly refresh + upload
0 * * * * /home/led-247/PH_Out-of-Stock-Product-Mapping/dashboard-v1/run_hourly.sh \
  >> /home/led-247/PH_Out-of-Stock-Product-Mapping/dashboard-v1/logs/cron.log 2>&1
```

A run takes ~40–60 s and refreshes the common dashboard + ~30 per-holder dashboards and
UPSERTs them all into `tech_team_outputs.ph_task`.

---

## 3. Dashboard V2 — manual only

Dashboard V2 is **not** scheduled and does **not** upload to `ph_task` (deferred by
design). Refresh it by hand when needed:

```bash
cd dashboard-v2 && python3 refresh_stock_dashboard.py
```

This rewrites `dashboard-v2/stock_dashboard.html` and the per-holder V2 files. To put V2
on a schedule later, give it its own `run_hourly.sh` + `logs/` and a separate crontab
line, and use a distinct `task_id` (`…Dashboard-V2`) so it never overwrites V1's
`ph_task` rows.

---

## 4. Deployment procedure (update the live scripts)

```bash
# 1 — pull/copy the updated code into place (the repo IS the live location)
cd /home/led-247/PH_Out-of-Stock-Product-Mapping

# 2 — smoke-test V1 without uploading
cd dashboard-v1 && DASHBOARD_UPLOAD=0 python3 refresh_stock_dashboard.py
#     open stock_dashboard.html in a browser and confirm it renders

# 3 — full run (refresh + upload), exactly as cron does
env -i /bin/bash /home/led-247/PH_Out-of-Stock-Product-Mapping/dashboard-v1/run_hourly.sh
```

---

## 5. Validation checklist (post-run)

- [ ] Exit code `0`; `logs/dashboard_refresh.log` ends `FINAL STATUS : SUCCESS`.
- [ ] Log shows `Upload summary: … failed=0` and `generated=uploaded` (~31 files).
- [ ] `dashboard-v1/stock_dashboard.html` mtime is current; it opens and renders.
- [ ] `dashboard-v1/portfolio_holders/` has one file per holder + a fresh `manifest.json`.
- [ ] In `tech_team_outputs.ph_task`, PSLD V1 rows show a recent `updated_at`:
      `SELECT assigned_user, task_id, updated_at FROM tech_team_outputs.ph_task
       WHERE project_code='PSLD' ORDER BY updated_at DESC;`

---

## 6. Failure modes & recovery

- **DB unreachable / query error** → the HTML is **not** overwritten, `[ERROR]` is logged,
  exit is non-zero. The previous good dashboards stay live; the next hourly run recovers
  automatically (each run is a full refresh, not incremental).
- **Overlapping run** → `flock` skips the new run and logs `RUN SKIPPED`.
- **Moved project folder** → `run_hourly.sh` self-locates, so the path move alone won't
  break it; just make sure the crontab points at the new `run_hourly.sh` location.
- **Rollback** → nothing to migrate; re-run the refresher to regenerate every artifact
  from the database.
