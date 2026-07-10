#!/usr/bin/env python3
"""
upload_stock_dashboards.py
--------------------------------------------------------------------------------
Uploads the generated standalone dashboards into tech_team_outputs.ph_task.

  Step 1: common dashboard          -> assigned_user = 'Bietrick'
  Step 2: every Portfolio Holder    -> assigned_user = the EXACT raw user_name
          returned by PostgreSQL (order_transaction.user_name — the category
          owner recorded per sale). Character-for-character; NO normalization,
          NO NAME_MAP, NO norm_holder in this upload process.

The raw assigned_user for each holder dashboard is resolved from the database:
the dashboard's own SKUs are looked up against the live sku -> user_name map,
so the value written is always the one PostgreSQL returns.

Idempotent UPSERT keyed on (project_code='PSLD', assigned_user):
  - existing PSLD row -> UPDATE (html_content, task_id, version, description,
    updated_at) — never touches action_took_* or rows of OTHER projects.
  - no existing row -> INSERT.

Reuses the EXISTING DB_CONFIG from refresh_stock_dashboard.py (no duplicate creds).
Does NOT change any dashboard HTML/CSS/JS or the generation logic.
"""

import os
import re
import json
import time
import logging
import collections

import psycopg2

log = logging.getLogger("upload_stock_dashboards")
if not log.handlers:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

# ── Fixed field values (per requirement) ─────────────────────────────────────
TARGET         = "tech_team_outputs.ph_task"
PROJECT_NAME   = "Portfolio Stock Level Dashboard"
PROJECT_CODE   = "PSLD"
TASK_NAME      = "Amazon Stock Level Dashboard"
TEAM           = "Technical"
DEVELOPER      = "Sarujanan"
PHASE_LEVEL    = 1
VERSION_LEVEL  = 1
VERSION_STATUS = "released"          # lowercase, as stored by the other project feeds
ASSIGNED_USER_TEAM = "ph_priors"     # column added to tech_team_outputs.ph_task
DESCRIPTION    = ("Displays the Amazon Stock Level Dashboard assigned to the Portfolio Holder, "
                  "including stock status, inventory levels, sales performance, and recommended "
                  "actions for effective stock management.")
COMMON_USER    = os.getenv("DASHBOARD_COMMON_USER", "Bietrick")


def task_id_for(assigned_user):
    """PSLD_<assigned_user>_stock_Dashboard-V1 (assigned_user is the raw DB value)."""
    return "PSLD_{}_stock_Dashboard-V1".format(assigned_user)


# ── Raw assigned_user resolution — straight from PostgreSQL, no name mapping ──
def build_sku_user_map(db_config):
    """{sku -> raw order_transaction.user_name} using the SAME base query the
       dashboard is built from (dashboard_queries.sql : base_product_dataset)."""
    from refresh_stock_dashboard import SQL_FILE, load_queries  # reuse existing SQL
    import psycopg2.extras
    q = load_queries(SQL_FILE)["base_product_dataset"]
    conn = psycopg2.connect(**db_config); conn.autocommit = True
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(q)
            return {r["sku"]: r["holder_raw"] for r in cur.fetchall()}
    finally:
        conn.close()


def _embedded_data(path):
    html = open(path, encoding="utf-8").read()
    m = re.search(r"var EMBEDDED_DASHBOARD_DATA = (.*?);\s*</script>", html, re.DOTALL)
    if not m:
        return None
    return json.loads(m.group(1).replace("\\u003c", "<").replace("\\u003e", ">"))


def resolve_raw_user(path, sku_user_map):
    """The dashboard's own SKUs -> their raw user_name (majority). Returns None if
       it cannot be resolved from the DB (never falls back to a normalized name)."""
    d = _embedded_data(path)
    if not d:
        return None
    rows = d.get("stock", {}).get("ALL", [])
    votes = collections.Counter(sku_user_map.get(r["sku"]) for r in rows if sku_user_map.get(r["sku"]))
    return votes.most_common(1)[0][0] if votes else None


def _upsert(cur, assigned_user, html):
    tid = task_id_for(assigned_user)
    cur.execute("SELECT id FROM tech_team_outputs.ph_task "
                "WHERE project_code=%s AND assigned_user=%s ORDER BY id LIMIT 1",
                (PROJECT_CODE, assigned_user))
    row = cur.fetchone()
    if row:
        cur.execute(
            "UPDATE tech_team_outputs.ph_task SET "
            "project_name=%s, task_name=%s, task_id=%s, team=%s, developer=%s, "
            "html_content=%s, description=%s, phase_level=%s, version_level=%s, "
            "version_status=%s, assigned_user_team=%s, updated_at=now() WHERE id=%s",
            (PROJECT_NAME, TASK_NAME, tid, TEAM, DEVELOPER, html, DESCRIPTION,
             PHASE_LEVEL, VERSION_LEVEL, VERSION_STATUS, ASSIGNED_USER_TEAM, row[0]))
        return "updated"
    cur.execute(
        "INSERT INTO tech_team_outputs.ph_task "
        "(project_name, project_code, task_name, task_id, team, developer, assigned_user, "
        " html_content, description, phase_level, version_level, version_status, "
        " assigned_user_team, action_took_by, action_took_date_time, created_at, updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,now(),now())",
        (PROJECT_NAME, PROJECT_CODE, TASK_NAME, tid, TEAM, DEVELOPER, assigned_user,
         html, DESCRIPTION, PHASE_LEVEL, VERSION_LEVEL, VERSION_STATUS, ASSIGNED_USER_TEAM))
    return "inserted"


def upload_all(db_config, html_file, ph_dir, common_user=COMMON_USER, sku_user_map=None):
    """Upload common + all per-holder dashboards. assigned_user = exact DB user_name."""
    t0 = time.time()
    summary = {"generated": 0, "uploaded": 0, "inserted": 0, "updated": 0, "failed": 0,
               "assigned_users": [], "missing": [], "duplicates": [], "failures": [],
               "duration_sec": 0.0}

    if sku_user_map is None:
        sku_user_map = build_sku_user_map(db_config)

    # The generation manifest is the single source of truth for BOTH which files to
    # upload AND their assigned_user. Each holder entry carries "assigned_user" — the
    # EXACT raw order_transaction.user_name (== analytics.ph_segment.user_name) that
    # the dashboard was built from. It is used verbatim: no NAME_MAP, no norm_holder,
    # no casing/space/bracket change, no reverse-guessing.
    manifest_path = os.path.join(ph_dir, "manifest.json")
    holders = []
    if os.path.exists(manifest_path):
        man = json.load(open(manifest_path, encoding="utf-8"))
        holders = man.get("holders", [])
    else:
        log.warning("No manifest.json in %s — uploading common dashboard only.", ph_dir)

    targets = [(common_user, html_file)]                       # Step 1: common -> Bietrick
    for m in holders:                                          # Step 2: holders -> exact raw DB name
        path = os.path.join(ph_dir, m["file_name"])
        raw = m.get("assigned_user")
        if raw is None:                                        # legacy manifest w/o the field
            raw = resolve_raw_user(path, sku_user_map) if os.path.exists(path) else None
            log.warning("manifest entry %s lacks 'assigned_user'; derived '%s' from DB.",
                        m.get("file_name"), raw)
        targets.append((raw, path))
    summary["generated"] = len(targets)

    seen = set()
    for user, path in targets:
        if user is not None:
            if user in seen:
                summary["duplicates"].append(user)
            seen.add(user)
        if not os.path.exists(path):
            summary["missing"].append({"assigned_user": user, "path": path})

    conn = psycopg2.connect(**db_config); conn.autocommit = True
    log.info("Connected to PostgreSQL (%s@%s/%s) for upload -> %s",
             db_config.get("user"), db_config.get("host"), db_config.get("dbname"), TARGET)
    try:
        with conn.cursor() as cur:
            for user, path in targets:
                if user is None:
                    summary["failed"] += 1
                    summary["failures"].append({"path": path, "error": "could not resolve raw user_name from DB"})
                    log.error("  UNRESOLVED raw user_name for %s — skipped", path)
                    continue
                if not os.path.exists(path):
                    summary["failed"] += 1
                    summary["failures"].append({"assigned_user": user, "error": "file not found: " + path})
                    log.error("  MISSING file for %-22s (%s)", user, path)
                    continue
                try:
                    html = open(path, encoding="utf-8").read()
                    action = _upsert(cur, user, html)
                    summary[action] += 1
                    summary["uploaded"] += 1
                    summary["assigned_users"].append(user)
                    log.info("  %-8s %-20s task_id=%-40s (%d bytes)",
                             action.upper(), user, task_id_for(user), len(html))
                except Exception as e:
                    summary["failed"] += 1
                    summary["failures"].append({"assigned_user": user, "error": str(e)})
                    log.error("  FAILED  %-20s : %s", user, e)
    finally:
        conn.close()

    summary["duration_sec"] = round(time.time() - t0, 2)
    log.info("Upload summary: generated=%d uploaded=%d inserted=%d updated=%d failed=%d "
             "missing=%d duplicates=%d duration=%.2fs",
             summary["generated"], summary["uploaded"], summary["inserted"], summary["updated"],
             summary["failed"], len(summary["missing"]), len(summary["duplicates"]),
             summary["duration_sec"])
    return summary


if __name__ == "__main__":
    import sys
    from refresh_stock_dashboard import DB_CONFIG, HTML_FILE, PH_DIR
    s = upload_all(DB_CONFIG, HTML_FILE, PH_DIR)
    sys.exit(0 if s["failed"] == 0 else 1)
