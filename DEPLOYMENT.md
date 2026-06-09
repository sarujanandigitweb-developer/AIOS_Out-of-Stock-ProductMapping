# DEPLOYMENT — LEDs One Stock & Remap (OSPM)

> Operational deployment guide. README §Installation / §Manual Operations /
> §OpenClaw Cron remain the canonical reference; this file collects the deploy
> procedure, the systemd unit, and a validation checklist in one place.

> **Path note.** This Git repository is the *submission copy*. The **live system
> runs from `/opt/openclaw/stock_level/`** — every script, the systemd unit, and
> `deploy/run_dashboard.sh` hardcode that path. When deploying, copy `scripts/`,
> `config/`, and `deploy/` into `/opt/openclaw/stock_level/` (do not run from the
> repo checkout).

---

## 1. Environment setup

```
Python 3.8+        (deployed venv: /opt/openclaw/venv)
PostgreSQL 13+     (local, database: stock_level)
MySQL access       (remote source 149.28.134.54:3307, read-only)
OpenClaw           (cron scheduling)
Cloudflare tunnel  (public delivery)
```

```bash
/opt/openclaw/venv/bin/pip install -r requirements.txt
```

## 2. Configuration

```bash
cp config/stock_dashboard.example.yaml /opt/openclaw/stock_level/config/stock_dashboard.yaml
# edit: postgres + mysql credentials, threshold overrides
```

`config/stock_dashboard.yaml` and `config/google_service_account.json` are secrets —
**gitignored, never commit**. See README §Config File for the full key list.

## 3. Required services

| Service | Role |
|---|---|
| PostgreSQL `stock_level` | serving store (all web reads) |
| `stock-dashboard-web.service` (systemd) | Flask app on port 8080 — unit in [`deploy/stock-dashboard-web.service`](deploy/stock-dashboard-web.service) |
| OpenClaw cron `dc75e7ef…` | runs `db_sync.py` every 20 min, Slack `C0AV1DS5TR8` |
| Cloudflare tunnel | public HTTPS → localhost:8080 |

Install the unit:
```bash
sudo cp deploy/stock-dashboard-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now stock-dashboard-web
```

## 4. Deployment procedure

```bash
# 1 — copy updated files to the live path
cp scripts/*.py /opt/openclaw/stock_level/scripts/

# 2 — SCHEMA CHANGES ONLY: drop affected tables before re-sync
#     (adding columns requires DROP + full re-sync or INSERTs fail — D03/D06)
PGPASSWORD='***' psql -U digit_web -d stock_level -h localhost \
  -c "DROP TABLE IF EXISTS ebay_products; DROP TABLE IF EXISTS dashboard_cache;"

# 3 — run a full sync (creates tables + populates)
time /opt/openclaw/venv/bin/python3 /opt/openclaw/stock_level/scripts/db_sync.py

# 4 — restart the web service
sudo systemctl restart stock-dashboard-web
```

## 5. Validation checklist (post-deploy)

- [ ] `systemctl status stock-dashboard-web` → active (running).
- [ ] `dashboard_cache` populated:
      `SELECT location, COUNT(*) FROM dashboard_cache GROUP BY location;` (≈5,732 SKUs × 4 loc).
- [ ] `curl -s http://localhost:8080/api/all-summary?marketplace=UK` returns counts + real `synced_at`.
- [ ] `/`, `/remap`, and a `/product-detail-card?sku=…` page load through the tunnel in ~1–2 s.
- [ ] Sync log clean: `tail -f /opt/openclaw/stock_level/logs/db_sync.log` (total ~210–280s; investigate if >300s — MySQL load, D08).
- [ ] Trace one OOS SKU end-to-end: MySQL → db_sync → `dashboard_cache` → remap suggestion (same-holder, matching parts).

## 6. Rollback
Re-`cp` the previous `scripts/*.py` and `systemctl restart`. Data is regenerated each
sync, so no data migration is needed; for schema rollback, `DROP` the changed tables and
re-run `db_sync.py`.
