#!/usr/bin/env python3
"""
upload_stock_dashboards.py
--------------------------------------------------------------------------------
Uploads the generated standalone dashboards into tech_team_outputs.ph_task.

  Step 1: common dashboard          -> assigned_user = 'Bietrick'
  Step 2: every Portfolio Holder    -> assigned_user = canonical PH name

Idempotent UPSERT keyed on the logical business key (project_code, assigned_user):
  - existing PSLD row for that assigned_user -> UPDATE (html_content, task_id,
    version info, description, updated_at) — never touches action_took_* or rows
    of OTHER projects (Bietrick also exists under WLSP / ph-asin / SOCCGAP).
  - no existing row -> INSERT.

Reuses the EXISTING PostgreSQL connection method (DB_CONFIG from
refresh_stock_dashboard.py) — no duplicate credentials. Does NOT change any
dashboard HTML/CSS/JS or the generation logic.
"""

import os
import json
import time
import logging

import psycopg2

log = logging.getLogger("upload_stock_dashboards")
if not log.handlers:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

# ── Fixed field values (per requirement) ─────────────────────────────────────
TARGET        = "tech_team_outputs.ph_task"
PROJECT_NAME  = "Portfolio Stock Level Dashboard"
PROJECT_CODE  = "PSLD"
TASK_NAME     = "Amazon Stock Level Dashboard"
TEAM          = "Technical"
DEVELOPER     = "Sarujanan"
PHASE_LEVEL   = 1
VERSION_LEVEL = 1
VERSION_STATUS = "Released"
DESCRIPTION   = ("Displays the Amazon Stock Level Dashboard assigned to the Portfolio Holder, "
                 "including stock status, inventory levels, sales performance, and recommended "
                 "actions for effective stock management.")
COMMON_USER   = os.getenv("DASHBOARD_COMMON_USER", "Bietrick")


def task_id_for(assigned_user):
    """PSLD_<portfolio_holder_name>_stock_Dashboard-V1 (canonical name, generated automatically)."""
    return "PSLD_{}_stock_Dashboard-V1".format(assigned_user)


def _upsert(cur, assigned_user, html):
    """UPSERT one dashboard by (project_code, assigned_user). Returns 'inserted' | 'updated'."""
    tid = task_id_for(assigned_user)
    cur.execute(
        "SELECT id FROM tech_team_outputs.ph_task "
        "WHERE project_code=%s AND assigned_user=%s ORDER BY id LIMIT 1",
        (PROJECT_CODE, assigned_user))
    row = cur.fetchone()
    if row:
        cur.execute(
            "UPDATE tech_team_outputs.ph_task SET "
            "project_name=%s, task_name=%s, task_id=%s, team=%s, developer=%s, "
            "html_content=%s, description=%s, phase_level=%s, version_level=%s, "
            "version_status=%s, updated_at=now() "
            "WHERE id=%s",
            (PROJECT_NAME, TASK_NAME, tid, TEAM, DEVELOPER, html, DESCRIPTION,
             PHASE_LEVEL, VERSION_LEVEL, VERSION_STATUS, row[0]))
        return "updated"
    cur.execute(
        "INSERT INTO tech_team_outputs.ph_task "
        "(project_name, project_code, task_name, task_id, team, developer, assigned_user, "
        " html_content, description, phase_level, version_level, version_status, "
        " action_took_by, action_took_date_time, created_at, updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,now(),now())",
        (PROJECT_NAME, PROJECT_CODE, TASK_NAME, tid, TEAM, DEVELOPER, assigned_user,
         html, DESCRIPTION, PHASE_LEVEL, VERSION_LEVEL, VERSION_STATUS))
    return "inserted"


def upload_all(db_config, html_file, ph_dir, common_user=COMMON_USER):
    """Upload common + all per-holder dashboards. Returns a summary dict."""
    t0 = time.time()
    summary = {"generated": 0, "uploaded": 0, "inserted": 0, "updated": 0, "failed": 0,
               "assigned_users": [], "missing": [], "duplicates": [], "failures": [],
               "duration_sec": 0.0}

    # Build the ordered target list from the generation manifest (single source of truth).
    manifest_path = os.path.join(ph_dir, "manifest.json")
    holders = []
    if os.path.exists(manifest_path):
        man = json.load(open(manifest_path, encoding="utf-8"))
        holders = [(m["portfolio_holder"], os.path.join(ph_dir, m["file_name"]))
                   for m in man.get("holders", [])]
    else:
        log.warning("No manifest.json in %s — uploading common dashboard only.", ph_dir)

    # Step 1 = common (Bietrick) FIRST, then Step 2 = every Portfolio Holder.
    targets = [(common_user, html_file)] + holders
    summary["generated"] = len(targets)

    # Pre-flight validation (duplicates / missing files) — does not stop the upload.
    seen = set()
    for user, path in targets:
        if user in seen:
            summary["duplicates"].append(user)
        seen.add(user)
        if not os.path.exists(path):
            summary["missing"].append({"assigned_user": user, "path": path})

    conn = psycopg2.connect(**db_config)
    conn.autocommit = True                       # per-row commit -> continue-on-error
    log.info("Connected to PostgreSQL (%s@%s/%s) for upload -> %s",
             db_config.get("user"), db_config.get("host"), db_config.get("dbname"), TARGET)
    try:
        with conn.cursor() as cur:
            for user, path in targets:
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
                    log.info("  %-8s %-22s task_id=%-42s (%d bytes)",
                             action.upper(), user, task_id_for(user), len(html))
                except Exception as e:
                    summary["failed"] += 1
                    summary["failures"].append({"assigned_user": user, "error": str(e)})
                    log.error("  FAILED  %-22s : %s", user, e)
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
    # Standalone run: reuse the refresh script's config + paths (no duplicate creds).
    import sys
    from refresh_stock_dashboard import DB_CONFIG, HTML_FILE, PH_DIR
    s = upload_all(DB_CONFIG, HTML_FILE, PH_DIR)
    sys.exit(0 if s["failed"] == 0 else 1)
