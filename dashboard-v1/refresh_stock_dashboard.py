#!/usr/bin/env python3
"""
refresh_stock_dashboard.py
--------------------------------------------------------------------------------
Refreshes the embedded data inside stock_dashboard.html directly from the
company PostgreSQL database (NO Claude MCP, NO Flask, NO browser DB access).

It ONLY replaces the block between the markers:
    <!-- DASHBOARD_DATA_START --> ... <!-- DASHBOARD_DATA_END -->
Everything else in the HTML (layout, CSS, JavaScript, business logic) is left
byte-for-byte untouched.

Business logic is unchanged — it reproduces db_sync.py's sync_dashboard_cache()
(velocity waterfall, status thresholds, per-site title priority, holder
name-normalization) and dashboard_server.py's api_all_summary() aggregations,
using the SQL in sql/dashboard_queries.sql.

If PostgreSQL is unavailable (or any step fails) the HTML is NOT overwritten,
an error is logged, and the process exits with a non-zero status.
"""

import os
import re
import sys
import logging
import tempfile
import json
from datetime import datetime, timezone

try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    sys.stderr.write("psycopg2 is required. Install with: pip install psycopg2-binary\n")
    sys.exit(2)

# ── Paths ────────────────────────────────────────────────────────────────────
HERE     = os.path.dirname(os.path.abspath(__file__))
HTML_FILE = os.getenv("DASHBOARD_HTML", os.path.join(HERE, "stock_dashboard.html"))
SQL_FILE  = os.getenv("DASHBOARD_SQL",  os.path.join(HERE, "sql", "dashboard_queries.sql"))
PH_DIR    = os.getenv("DASHBOARD_PH_DIR", os.path.join(HERE, "portfolio_holders"))

MARKER_START = "<!-- DASHBOARD_DATA_START -->"
MARKER_END   = "<!-- DASHBOARD_DATA_END -->"

# ── Database credentials — configurable via environment variables ─────────────
DB_CONFIG = {
    "host":            os.getenv("DB_HOST",     "149.28.134.54"),
    "port":            os.getenv("DB_PORT",     "5435"),
    "dbname":          os.getenv("DB_NAME",     "order_management_copy"),
    "user":            os.getenv("DB_USER",     "temp_user"),
    "password":        os.getenv("DB_PASSWORD", "12we34rt"),
    "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "20")),
}

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s",
                    stream=sys.stdout)
log = logging.getLogger("refresh_stock_dashboard")

# ── Business logic (identical to db_sync.py) ─────────────────────────────────
CRIT, LOW, OVER = 7, 21, 90

def compute_avg(s7, s14, s30):
    s7, s14, s30 = int(s7 or 0), int(s14 or 0), int(s30 or 0)
    if s7  >= 7: return round(s7  / 7,  2)
    if s14 >= 7: return round(s14 / 14, 2)
    if s30 >= 7: return round(s30 / 30, 2)
    return 0.0

def compute_status(stock, avg):
    if avg == 0:
        return "NO DATA", None
    days = max(0, int(stock / avg))
    if days <= CRIT: return "CRITICAL", days
    if days <= LOW:  return "LOW", days
    if days <= OVER: return "HEALTHY", days
    return "OVERSTOCKED", days

# db_sync.py name_map, extended for the company order_transaction raw user_names
NAME_MAP = {
    "Tharsika(Jaffna)": "Tharsika", "Tharsika": "Tharsika",
    "Tharsiga(Nell)": "Tharshika - Nelliady", "Tharsiga(Nelli)": "Tharshika - Nelliady",
    "Tharshika - Nelliady": "Tharshika - Nelliady",
    "Thuwaraga": "Thuwaraha", "Illakkiya": "Ilakkiya",
    "Paulr": "Paulroshan", "Saranya": "Saranya Intern", "Thanucha": "Thanucha Intern",
}
def norm_holder(raw):
    raw = raw.strip().title() if raw else "UNASSIGNED"
    return NAME_MAP.get(raw, raw)

def get_title(uk, us, de, g, loc):
    uk, us, de, g = (uk or ""), (us or ""), (de or ""), (g or "")
    if   loc == "UK":      title = uk or us or de or g
    elif loc == "Germany": title = de or uk or us or g
    elif loc == "US":      title = us or uk or de or g
    else:                  title = uk or us or de or g
    # Keep the FULL title — the table cell truncates visually with CSS ellipsis
    # and shows the complete name via its title= tooltip on hover.
    return title.strip()

SORT = {"CRITICAL": 0, "LOW": 1, "HEALTHY": 2, "OVERSTOCKED": 3}


# ── SQL file parser (splits on "-- @query: <name>") ──────────────────────────
def load_queries(path):
    text = open(path, encoding="utf-8").read()
    queries, name, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"\s*--\s*@query:\s*(\S+)", line)
        if m:
            if name:
                queries[name] = "\n".join(buf).strip()
            name, buf = m.group(1), []
        elif name is not None:
            buf.append(line)
    if name:
        queries[name] = "\n".join(buf).strip()
    return queries


# ── Build the dashboard datasets (reproduces sync_dashboard_cache + api_all_summary) ─
def build_dashboard_data(base_rows, updated_at):
    buckets = {"ALL": [], "UK": [], "US": [], "Germany": []}
    for r in base_rows:
        sku      = r["sku"]
        holder   = norm_holder(r["holder_raw"])
        avg      = compute_avg(r["s7"], r["s14"], r["s30"])
        platform = (r["platform"] or "")
        uk_t, us_t, de_t, g = r["uk_title"], r["us_title"], r["de_title"], r["gtitle"]
        stock_by = {"UK": int(r["uk"] or 0), "US": int(r["us"] or 0),
                    "Germany": int(r["de"] or 0), "ALL": int(r["total"] or 0)}
        for loc in ("UK", "US", "Germany", "ALL"):
            st = stock_by[loc]
            status, days = compute_status(st, avg)
            pname = get_title(uk_t, us_t, de_t, g, loc) or sku
            row = {"sku": sku, "product_name": pname, "platform": platform,
                   "stock": st, "inbound": 0, "reorder_point": 0,
                   "avg_per_day": avg, "days_remaining": days,
                   "status": status, "holder": holder}
            buckets[loc].append((SORT.get(status, 4), sku, row))

    stock = {}
    for loc, lst in buckets.items():
        lst.sort(key=lambda x: (x[0], x[1]))          # ORDER BY sort_order, sku
        stock[loc] = [row for _, _, row in lst]

    # Summary Cards / Marketplace Summary / Status Counts (api_all_summary GROUP BYs)
    def summarize(rows_):
        c = {"CRITICAL": 0, "LOW": 0, "HEALTHY": 0, "OVERSTOCKED": 0, "NO DATA": 0, "TOTAL": len(rows_)}
        for r in rows_:
            c[r["status"]] = c.get(r["status"], 0) + 1
        return c
    mp_summary = {loc: summarize(stock[loc]) for loc in ("ALL", "UK", "US", "Germany")}

    # Portfolio Holders (name, total, critical) per marketplace
    def holders_for(rows_):
        hc, crit = {}, {}
        for r in rows_:
            h = r["holder"]; hc[h] = hc.get(h, 0) + 1
            if r["status"] == "CRITICAL":
                crit[h] = crit.get(h, 0) + 1
        return [{"name": k, "total": v, "critical": crit.get(k, 0)}
                for k, v in sorted(hc.items(), key=lambda kv: kv[0])]

    all_summary = {loc: {"marketplace_summary": mp_summary,
                         "counts": mp_summary[loc],
                         "holders": holders_for(stock[loc]),
                         "updated_at": updated_at}
                   for loc in ("ALL", "UK", "US", "Germany")}

    return {"stock": stock, "allSummary": all_summary}, mp_summary


# ── HTML-safe JSON (prevents any embedded </script> from breaking the page) ──
def safe_json(obj):
    s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    return s.replace("<", "\\u003c").replace(">", "\\u003e")


# ── Helpers shared by common + per-holder generation ─────────────────────────
def _data_block(dashboard_data):
    """The exact marker block the common refresh writes (same variable name)."""
    return (MARKER_START + "\n<script>\nvar EMBEDDED_DASHBOARD_DATA = "
            + safe_json(dashboard_data) + ";\n</script>\n" + MARKER_END)

def _atomic_write(path, content):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except Exception:
        try: os.remove(tmp)
        except Exception: pass
        raise

def ph_slug(name):
    """Canonical Portfolio-Holder name -> file-safe slug (no second mapping).
       'Tharshika - Nelliady' -> 'tharshika_nelliady'; 'Saranya Intern' -> 'saranya_intern'."""
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")


# ── Individual-dashboard holder selector (UX) ────────────────────────────────
# An individual dashboard contains ONLY one holder, so the "All Holders" tab is
# redundant (identical output) and misleading (implies other holders exist).
# For INDIVIDUAL files only, drop "All Holders" and show just this holder as the
# active tab. Applied to the generated per-holder HTML only — the common
# stock_dashboard.html is never touched. No filtering/calculation/layout change:
# the holder buttons rendered change, nothing else.
_SEL_STATIC_OLD = '<button class="hbtn active" data-h="ALL" onclick="filterHolder(this)">All Holders</button>'
_SEL_BUILD_OLD  = ("var html='<button class=\"hbtn'+(active==='ALL'?' active':'')+'\" "
                   "data-h=\"ALL\" onclick=\"filterHolder(this)\">All Holders</button>';")
# buildHolderTabs: no "All Holders" button; mark this holder active (visual only —
# activeHolder/filtering is untouched, and single-holder data is identical anyway).
_SEL_BUILD_NEW  = "var html='';active=holders.length?holders[0].name:active;"

def _individualize_selector(hhtml, holder):
    esc = (holder or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    static_new = '<button class="hbtn active" data-h="ALL" onclick="filterHolder(this)">' + esc + '</button>'
    n1 = hhtml.count(_SEL_STATIC_OLD)
    n2 = hhtml.count(_SEL_BUILD_OLD)
    hhtml = hhtml.replace(_SEL_STATIC_OLD, static_new, 1)
    hhtml = hhtml.replace(_SEL_BUILD_OLD,  _SEL_BUILD_NEW, 1)
    return hhtml, (n1 == 1 and n2 == 1)


# ── Per-Portfolio-Holder standalone dashboards ───────────────────────────────
# Same template HTML/CSS/JS, same transforms — only the embedded data is filtered
# to a single holder. Filenames use the EXISTING norm_holder() canonical name.
def generate_holder_dashboards(template_html, base_rows, updated_at):
    os.makedirs(PH_DIR, exist_ok=True)
    # Portfolio-Holder list derived from the SAME normalization as the dashboard
    # (order_transaction.user_name -> norm_holder). No second mapping. UNASSIGNED
    # never reaches here (base query already inner-joins a non-empty holder), but
    # exclude it defensively so it is never generated.
    holders = sorted({norm_holder(r["holder_raw"]) for r in base_rows} - {"UNASSIGNED", ""})
    pattern = re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest, valid_files = [], set()
    for h in holders:
        filtered = [r for r in base_rows if norm_holder(r["holder_raw"]) == h]
        # EXACT raw Portfolio-Holder name as stored in the database
        # (order_transaction.user_name == analytics.ph_segment.user_name). This is
        # the value the DB upload MUST use verbatim for assigned_user — never the
        # normalized display name. No NAME_MAP / norm_holder is applied to it.
        raw_counts = {}
        for r in filtered:
            raw_counts[r["holder_raw"]] = raw_counts.get(r["holder_raw"], 0) + 1
        assigned_user_raw = sorted(raw_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        if len(raw_counts) > 1:
            log.warning("Holder '%s' groups multiple raw DB names %s -> assigned_user='%s'",
                        h, sorted(raw_counts), assigned_user_raw)
        hdata, hmp = build_dashboard_data(filtered, updated_at)   # SAME calculations
        block = _data_block(hdata)
        hhtml = re.sub(pattern, lambda _m: block, template_html, count=1, flags=re.DOTALL)
        hhtml, sel_ok = _individualize_selector(hhtml, h)         # show only THIS holder
        if not sel_ok:
            log.warning("Holder-selector markers not found for %s — file will still show 'All Holders'.", h)
        fname = ph_slug(h) + "_stock_dashboard.html"
        _atomic_write(os.path.join(PH_DIR, fname), hhtml)
        valid_files.add(fname)
        manifest.append({
            "portfolio_holder": h,            # normalized display name (dashboard label / filename)
            "assigned_user":    assigned_user_raw,  # EXACT raw DB user_name -> ph_task.assigned_user
            "file_name":        fname,        # generated file name
            "file_path":        os.path.join("portfolio_holders", fname),
            "generated_at":     generated_at, # generated timestamp
            "total_skus":       hmp["ALL"]["TOTAL"],
            "critical":         hmp["ALL"]["CRITICAL"],
        })
        log.info("  PH dashboard: %-22s -> %-40s (%d SKUs, %d critical)",
                 h, fname, hmp["ALL"]["TOTAL"], hmp["ALL"]["CRITICAL"])

    # Remove stale dashboards for holders that no longer exist (auto de-provision).
    removed = []
    for f in os.listdir(PH_DIR):
        if f.endswith("_stock_dashboard.html") and f not in valid_files:
            try:
                os.remove(os.path.join(PH_DIR, f)); removed.append(f)
            except Exception:
                pass
    if removed:
        log.info("  Removed %d stale PH dashboard(s): %s", len(removed), ", ".join(sorted(removed)))

    # Metadata manifest for the NEXT phase (PostgreSQL HTML storage). Not uploaded here.
    _atomic_write(os.path.join(PH_DIR, "manifest.json"),
                  json.dumps({"generated_at": generated_at,
                              "common_dashboard": "stock_dashboard.html",
                              "holder_count": len(holders),
                              "holders": manifest}, indent=2, ensure_ascii=False))
    return {"count": len(holders), "holders": holders, "removed": removed}


def main():
    # 1. Read the current HTML up-front and confirm the markers exist BEFORE we
    #    touch the database — if they are missing we must not overwrite anything.
    if not os.path.exists(HTML_FILE):
        log.error("HTML file not found: %s", HTML_FILE); return 1
    html = open(HTML_FILE, encoding="utf-8").read()
    if MARKER_START not in html or MARKER_END not in html:
        log.error("Data markers not found in %s (expected %s ... %s). Not modifying.",
                  HTML_FILE, MARKER_START, MARKER_END); return 1

    if not os.path.exists(SQL_FILE):
        log.error("SQL file not found: %s", SQL_FILE); return 1
    queries = load_queries(SQL_FILE)
    if "base_product_dataset" not in queries:
        log.error("SQL file missing '-- @query: base_product_dataset'."); return 1

    # 2. Connect + query. Any failure => keep previous HTML, non-zero exit.
    conn = None
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        log.info("Connected to PostgreSQL (%s:%s/%s as %s)",
                 DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["dbname"], DB_CONFIG["user"])
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(queries["base_product_dataset"])
            base_rows = cur.fetchall()
            log.info("Loaded product table (%d SKUs from location_wise_inv_stock ∩ holder ∩ amazon listing)",
                     len(base_rows))
            if "updated_at" in queries:
                cur.execute(queries["updated_at"])
                updated_at = cur.fetchone()["updated_at"]
            else:
                updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception as e:
        log.error("Database error — keeping previous embedded data. Details: %s", e)
        return 1
    finally:
        if conn is not None:
            conn.close()

    if not base_rows:
        log.error("Query returned 0 rows — refusing to overwrite the dashboard with empty data.")
        return 1

    # 3. Build datasets (reuses db_sync transformations).
    try:
        dashboard_data, mp = build_dashboard_data(base_rows, updated_at)
    except Exception as e:
        log.error("Failed to build dashboard data — keeping previous embedded data. Details: %s", e)
        return 1
    log.info("Loaded summary cards        (ALL: CRIT=%d LOW=%d HEALTHY=%d OVER=%d NODATA=%d TOTAL=%d)",
             mp["ALL"]["CRITICAL"], mp["ALL"]["LOW"], mp["ALL"]["HEALTHY"],
             mp["ALL"]["OVERSTOCKED"], mp["ALL"]["NO DATA"], mp["ALL"]["TOTAL"])
    log.info("Loaded portfolio holders    (%d holders)", len(dashboard_data["allSummary"]["ALL"]["holders"]))
    log.info("Loaded marketplace summary  (UK/US/Germany/ALL status counts)")

    # 4. Build the replacement block (variable name unchanged: EMBEDDED_DASHBOARD_DATA).
    block = (MARKER_START + "\n<script>\nvar EMBEDDED_DASHBOARD_DATA = "
             + safe_json(dashboard_data) + ";\n</script>\n" + MARKER_END)
    log.info("Generated embedded dashboard data (%.1f KB)", len(block) / 1024)

    # 5. Replace ONLY between the markers; write atomically.
    new_html = re.sub(re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END),
                      lambda _m: block, html, count=1, flags=re.DOTALL)
    if new_html == html:
        log.error("Marker block replacement produced no change — aborting."); return 1
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HTML_FILE), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new_html)
        os.replace(tmp, HTML_FILE)     # atomic
    except Exception as e:
        log.error("Failed to write HTML: %s", e)
        try: os.remove(tmp)
        except Exception: pass
        return 1
    log.info("Updated stock_dashboard.html (common — all portfolio holders)")

    # 6. Generate one standalone dashboard per Portfolio Holder (filtered data only).
    #    The common dashboard is already written; a failure here does not corrupt it.
    try:
        # Use the ORIGINAL template (identical HTML/CSS/JS) so per-holder files differ
        # from the common dashboard ONLY in the embedded data block.
        gen = generate_holder_dashboards(html, base_rows, updated_at)
        log.info("Generated %d portfolio-holder dashboards -> %s (manifest.json written)",
                 gen["count"], PH_DIR)
    except Exception as e:
        log.error("Per-holder generation failed (common dashboard is intact): %s", e)
        return 1

    # 7. Upload phase — push common + per-holder dashboards into tech_team_outputs.ph_task.
    #    Reuses the SAME DB_CONFIG. Set DASHBOARD_UPLOAD=0 to generate without uploading.
    if os.getenv("DASHBOARD_UPLOAD", "1") != "0":
        try:
            import upload_stock_dashboards as up
            # assigned_user comes straight from the DB (raw order_transaction.user_name);
            # pass the sku -> raw user_name map from this run's rows (no re-query, no NAME_MAP).
            sku_user_map = {r["sku"]: r["holder_raw"] for r in base_rows}
            s = up.upload_all(DB_CONFIG, HTML_FILE, PH_DIR, sku_user_map=sku_user_map)
            log.info("Upload phase: uploaded=%d inserted=%d updated=%d failed=%d (of %d generated)",
                     s["uploaded"], s["inserted"], s["updated"], s["failed"], s["generated"])
            if s["failed"]:
                log.warning("%d dashboard upload(s) failed: %s", s["failed"], s["failures"])
        except Exception as e:
            log.error("Upload phase failed (dashboards were generated): %s", e)
            return 1
    else:
        log.info("Upload phase skipped (DASHBOARD_UPLOAD=0)")

    log.info("Refresh completed successfully")
    return 0


if __name__ == "__main__":
    sys.exit(main())
