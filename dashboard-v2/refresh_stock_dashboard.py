#!/usr/bin/env python3
"""
refresh_stock_dashboard.py  — DASHBOARD VERSION 2 (Remap Integration)
--------------------------------------------------------------------------------
Refreshes the embedded data inside dashboard-v2/stock_dashboard.html directly
from the company PostgreSQL database (direct psycopg2 — NO Claude MCP, NO Flask,
NO browser DB access), following the SAME architecture as Dashboard V1:

    Database -> Python -> JavaScript embedded data -> HTML rendering

It ONLY replaces the block between the markers
    <!-- DASHBOARD_DATA_START --> ... <!-- DASHBOARD_DATA_END -->
Everything else in the HTML (layout, CSS, JavaScript, business logic) is left
byte-for-byte untouched.

V2 adds, on top of V1's stock dashboard datasets (stock + allSummary), two new
embedded keys:
    remap         : per-location (UK/US/Germany) out-of-stock -> suggested-replacement
                    rows, reproducing scripts/remap_server.py REMAP_QUERY exactly.
    productDetail : per-SKU detail (image/ASIN/title/price/status/stock/holder/
                    bullets) for every SKU shown in the remap tables, reproducing
                    scripts/product_detail_card.py / api/product-detail.

Business logic, thresholds and SQL come straight from sql/dashboard_queries.sql;
nothing is simplified or re-thresholded relative to V1 / db_sync.py / remap_server.py.

OUT OF SCOPE for V2 (next phase): hourly cron, per-holder dashboards, manifest.json,
upload into tech_team_outputs.ph_task. This script only refreshes the single V2 HTML.
"""

import os
import re
import sys
import json
import logging
import tempfile
from datetime import datetime, timezone

try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    sys.stderr.write("psycopg2 is required. Install with: pip install psycopg2-binary\n")
    sys.exit(2)

# ── Paths ────────────────────────────────────────────────────────────────────
HERE      = os.path.dirname(os.path.abspath(__file__))
HTML_FILE = os.getenv("DASHBOARD_HTML", os.path.join(HERE, "stock_dashboard.html"))
SQL_FILE  = os.getenv("DASHBOARD_SQL",  os.path.join(HERE, "sql", "dashboard_queries.sql"))
PH_DIR    = os.getenv("DASHBOARD_PH_DIR", os.path.join(HERE, "portfolio_holders"))

MARKER_START = "<!-- DASHBOARD_DATA_START -->"
MARKER_END   = "<!-- DASHBOARD_DATA_END -->"

# Remap runs per stock location (as in remap_server.py; 'ALL' is unsupported there).
REMAP_LOCATIONS = ("UK", "US", "Germany")
# Legacy thresholds (remap_server.OUT_OF_STOCK_THRESHOLD / MIN_ALT_STOCK) — unchanged.
OOS_THRESHOLD = int(os.getenv("REMAP_OOS_THRESHOLD", "5"))
MIN_ALT_STOCK = int(os.getenv("REMAP_MIN_ALT_STOCK", "10"))

# ── Database credentials — SAME as Dashboard V1 (env-overridable) ─────────────
DB_CONFIG = {
    "host":            os.getenv("DB_HOST",     "149.28.134.54"),
    "port":            os.getenv("DB_PORT",     "5435"),
    "dbname":          os.getenv("DB_NAME",     "order_management_copy"),
    "user":            os.getenv("DB_USER",     "temp_user"),
    "password":        os.getenv("DB_PASSWORD", "12we34rt"),
    "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "20")),
}

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s", stream=sys.stdout)
log = logging.getLogger("refresh_stock_dashboard_v2")

# ── Business logic (identical to db_sync.py / Dashboard V1) ───────────────────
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


# ── Stock dashboard datasets (V1 — unchanged) ────────────────────────────────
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
        lst.sort(key=lambda x: (x[0], x[1]))
        stock[loc] = [row for _, _, row in lst]

    def summarize(rows_):
        c = {"CRITICAL": 0, "LOW": 0, "HEALTHY": 0, "OVERSTOCKED": 0, "NO DATA": 0, "TOTAL": len(rows_)}
        for r in rows_:
            c[r["status"]] = c.get(r["status"], 0) + 1
        return c
    mp_summary = {loc: summarize(stock[loc]) for loc in ("ALL", "UK", "US", "Germany")}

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


# ── V2 Remap dataset (reproduces remap_server.REMAP_QUERY, per location) ──────
def _int(x):  return int(x) if x is not None else 0
def _flt(x):  return float(x) if x is not None else 0.0

def build_remap_data(cur, remap_sql):
    """Run the remap query for each location; return {loc: {results, thresholds,
       critical, nodata_oos, total, remap_available}} + the SKU universe to detail."""
    remap = {}
    sku_universe = set()
    for loc in REMAP_LOCATIONS:
        cur.execute(remap_sql, {"location": loc, "oos": OOS_THRESHOLD, "min_alt": MIN_ALT_STOCK})
        rows = cur.fetchall()
        results, crit, nod, avail = [], 0, 0, 0
        for r in rows:
            oos_sku = r["out_of_stock_sku"]; sug = r["suggested_sku"]
            sku_universe.add(oos_sku)
            if sug:
                sku_universe.add(sug)
            if r["dashboard_status"] == "CRITICAL": crit += 1
            elif r["dashboard_status"] == "NO DATA": nod += 1
            if r["remap_status"] == "REMAP_AVAILABLE": avail += 1
            results.append({
                "out_of_stock_sku": oos_sku, "current_stock": _int(r["current_stock"]),
                "avg_per_day": _flt(r["avg_per_day"]), "dashboard_status": r["dashboard_status"],
                "product_name": r["product_name"] or oos_sku,
                "current_asin": r["current_asin"] or "", "current_color": r["current_color"] or "",
                "holder_name": r["holder_name"], "parent_sku": r["parent_sku"] or "",
                "suggested_sku": sug or "", "suggested_stock": _int(r["suggested_stock"]),
                "suggested_color": r["suggested_color"] or "", "suggested_asin": r["suggested_asin"] or "",
                "suggested_name": r["suggested_name"] or "", "remap_status": r["remap_status"],
            })
        remap[loc] = {"results": results, "total": len(results),
                      "critical": crit, "nodata_oos": nod, "remap_available": avail,
                      "thresholds": {"out_of_stock_at_or_below": OOS_THRESHOLD,
                                     "alternative_above": MIN_ALT_STOCK}}
        log.info("  Remap %-8s : total=%d critical=%d nodata_oos=%d remap_available=%d",
                 loc, len(results), crit, nod, avail)
    return remap, sku_universe


def build_product_detail(cur, detail_sql, skus):
    """Per-SKU Product Detail for every SKU in the remap tables (reproduces
       product_detail_card.py). Returns {sku: {...}}."""
    detail = {}
    if not skus:
        return detail
    cur.execute(detail_sql, {"skus": sorted(skus)})
    for r in cur.fetchall():
        bullets = [b for b in (r["bullet_points"].split("|~|") if r["bullet_points"] else []) if b.strip()]
        # Per-site titles are embedded so the Product Detail card can apply the SAME
        # location-aware chain as get_title(); "title" is the ALL-marketplace default.
        uk_t, us_t, de_t, g_t = r["uk_title"], r["us_title"], r["de_title"], r["gtitle"]

        # Variations chips — same parse as product_detail_card.py: selected_variations is a
        # JSON list of {"name": ..., "value": ...}; keep the entries that have a value.
        variations = []
        try:
            for v in (json.loads(r["variations"]) if r["variations"] else []):
                if isinstance(v, dict) and str(v.get("value") or "").strip():
                    variations.append({"name": str(v.get("name") or "").strip(),
                                       "value": str(v.get("value")).strip()})
        except Exception:
            variations = []

        # Image gallery — the card renders [main_image_url] + sub_images (deduped), so send
        # the SKU's OTHER distinct product images. (No product_sub_images table exists.)
        main_img = r["image_url"] or ""
        sub_images = [u for u in (r["sub_images"] or []) if u and u != main_img]

        detail[r["sku"]] = {
            "sku": r["sku"],
            "title":    get_title(uk_t, us_t, de_t, g_t, "ALL") or r["sku"],
            "uk_title": uk_t or "", "us_title": us_t or "", "de_title": de_t or "", "gtitle": g_t or "",
            "asin": r["asin"] or "",
            "image_url": main_img, "price": _flt(r["price"]), "currency": r["currency"] or "GBP",
            "status": r["status"] or "", "description": r["description"] or "", "channel": r["channel"] or "amazon",
            "uk_asin": r["uk_asin"] or "", "us_asin": r["us_asin"] or "", "de_asin": r["de_asin"] or "",
            # real per-site listing URLs (listing_url is now a populated column)
            "uk_listing_url": r["uk_listing_url"] or "", "us_listing_url": r["us_listing_url"] or "",
            "de_listing_url": r["de_listing_url"] or "", "listing_url": r["listing_url"] or "",
            "variations": variations, "sub_images": sub_images,
            "stock_by_loc": {"UK": _int(r["uk_stock"]), "US": _int(r["us_stock"]), "Germany": _int(r["de_stock"])},
            "stock": _int(r["total_stock"]), "sold_7d": _int(r["sold_7d"]), "sold_30d": _int(r["sold_30d"]),
            "holder": norm_holder(r["holder"]) if r["holder"] else "", "bullet_points": bullets,
        }
    log.info("  Product detail: %d/%d SKUs resolved from listing_data + bullet_points", len(detail), len(skus))
    return detail


# ── HTML-safe JSON (prevents any embedded </script> from breaking the page) ──
def safe_json(obj):
    s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    return s.replace("<", "\\u003c").replace(">", "\\u003e")


# ── Per-Portfolio-Holder generation (REUSED VERBATIM from Dashboard V1) ──────
def _data_block(embedded):
    """The exact marker block written into each dashboard (same variable name)."""
    return (MARKER_START + "\n<script>\nvar EMBEDDED_DASHBOARD_DATA = "
            + safe_json(embedded) + ";\n</script>\n" + MARKER_END)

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
    """Canonical Portfolio-Holder name -> file-safe slug (identical to Dashboard V1).
       'Tharshika - Nelliady' -> 'tharshika_nelliady'; 'Saranya Intern' -> 'saranya_intern'."""
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")

# Individual-dashboard holder selector (identical to Dashboard V1): an individual file
# contains ONLY one holder, so drop the "All Holders" tab and show just this holder.
_SEL_STATIC_OLD = '<button class="hbtn active" data-h="ALL" onclick="filterHolder(this)">All Holders</button>'
_SEL_BUILD_OLD  = ("var html='<button class=\"hbtn'+(active==='ALL'?' active':'')+'\" "
                   "data-h=\"ALL\" onclick=\"filterHolder(this)\">All Holders</button>';")
_SEL_BUILD_NEW  = "var html='';active=holders.length?holders[0].name:active;"

def _individualize_selector(hhtml, holder):
    esc = (holder or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    static_new = '<button class="hbtn active" data-h="ALL" onclick="filterHolder(this)">' + esc + '</button>'
    n1 = hhtml.count(_SEL_STATIC_OLD)
    n2 = hhtml.count(_SEL_BUILD_OLD)
    hhtml = hhtml.replace(_SEL_STATIC_OLD, static_new, 1)
    hhtml = hhtml.replace(_SEL_BUILD_OLD,  _SEL_BUILD_NEW, 1)
    return hhtml, (n1 == 1 and n2 == 1)


# ── V2-only: filter the (already-built) Remap + Product-Detail data to one holder ────
def filter_remap_for(remap, raw_names):
    """Keep only this holder's rows per location; recompute the same counts remap_server
       produces. raw_names = the exact DB user_name(s) that make up this display holder."""
    out = {}
    for loc, d in remap.items():
        res = [r for r in d["results"] if r["holder_name"] in raw_names]
        out[loc] = {
            "results": res, "total": len(res),
            "critical":        sum(1 for r in res if r["dashboard_status"] == "CRITICAL"),
            "nodata_oos":      sum(1 for r in res if r["dashboard_status"] == "NO DATA"),
            "remap_available": sum(1 for r in res if r["remap_status"] == "REMAP_AVAILABLE"),
            "thresholds":      d["thresholds"],
        }
    return out

def filter_pd_for(product_detail, holder_remap):
    """Only the Product-Detail records referenced by this holder's remap rows (OOS + suggested)."""
    skus = set()
    for d in holder_remap.values():
        for r in d["results"]:
            skus.add(r["out_of_stock_sku"])
            if r["suggested_sku"]:
                skus.add(r["suggested_sku"])
    return {s: product_detail[s] for s in skus if s in product_detail}


def generate_holder_dashboards(template_html, base_rows, updated_at, remap, product_detail):
    """One standalone Dashboard V2 per Portfolio Holder. Same template HTML/CSS/JS/Remap/
       Product-Detail — ONLY the embedded data block is filtered to a single holder. Filenames,
       assigned_user (exact raw DB name), manifest and cleanup are IDENTICAL to Dashboard V1."""
    os.makedirs(PH_DIR, exist_ok=True)
    holders = sorted({norm_holder(r["holder_raw"]) for r in base_rows} - {"UNASSIGNED", ""})
    pattern = re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    manifest, valid_files = [], set()
    for h in holders:
        filtered = [r for r in base_rows if norm_holder(r["holder_raw"]) == h]
        # EXACT raw Portfolio-Holder name as stored in the database (order_transaction.user_name
        # == analytics.ph_segment.user_name). This is what the upload MUST use verbatim for
        # assigned_user — never the normalized display name. No NAME_MAP / norm_holder applied.
        raw_counts = {}
        for r in filtered:
            raw_counts[r["holder_raw"]] = raw_counts.get(r["holder_raw"], 0) + 1
        assigned_user_raw = sorted(raw_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        if len(raw_counts) > 1:
            log.warning("Holder '%s' groups multiple raw DB names %s -> assigned_user='%s'",
                        h, sorted(raw_counts), assigned_user_raw)

        hdata, hmp = build_dashboard_data(filtered, updated_at)          # SAME calculations
        hremap = filter_remap_for(remap, set(raw_counts.keys()))         # this holder's remap
        hpd    = filter_pd_for(product_detail, hremap)                   # its product details
        hembedded = {"stock": hdata["stock"], "allSummary": hdata["allSummary"],
                     "remap": hremap, "productDetail": hpd,
                     "meta": {"version": "V2", "updated_at": updated_at,
                              "remap_locations": list(REMAP_LOCATIONS),
                              "portfolio_holder": h, "assigned_user": assigned_user_raw}}

        block = _data_block(hembedded)
        hhtml = re.sub(pattern, lambda _m: block, template_html, count=1, flags=re.DOTALL)
        hhtml, sel_ok = _individualize_selector(hhtml, h)               # show only THIS holder
        if not sel_ok:
            log.warning("Holder-selector markers not found for %s — file will still show 'All Holders'.", h)
        fname = ph_slug(h) + "_stock_dashboard.html"
        _atomic_write(os.path.join(PH_DIR, fname), hhtml)
        valid_files.add(fname)
        # remap_count = this holder's remap rows across every location (UK + US + Germany).
        remap_count = sum(hremap[loc]["total"] for loc in REMAP_LOCATIONS if loc in hremap)
        manifest.append({
            "portfolio_holder": h,                  # normalized display name (dashboard label / filename)
            "assigned_user":    assigned_user_raw,  # EXACT raw DB user_name -> ph_task.assigned_user
            "file_name":        fname,
            "file_path":        os.path.join("portfolio_holders", fname),
            "generated_at":     generated_at,
            "total_skus":       hmp["ALL"]["TOTAL"],
            "remap_count":      remap_count,
            "critical_count":   hmp["ALL"]["CRITICAL"],
        })
        log.info("  PH dashboard V2: %-22s -> %-42s (%d SKUs, %d critical, %d remap rows)",
                 h, fname, hmp["ALL"]["TOTAL"], hmp["ALL"]["CRITICAL"], remap_count)

    # Remove stale dashboards for holders that no longer exist (auto de-provision) — as in V1.
    removed = []
    for f in os.listdir(PH_DIR):
        if f.endswith("_stock_dashboard.html") and f not in valid_files:
            try:
                os.remove(os.path.join(PH_DIR, f)); removed.append(f)
            except Exception:
                pass
    if removed:
        log.info("  Removed %d stale PH dashboard(s): %s", len(removed), ", ".join(sorted(removed)))

    _atomic_write(os.path.join(PH_DIR, "manifest.json"),
                  json.dumps({"generated_at": generated_at,
                              "common_dashboard": "stock_dashboard.html",
                              "holder_count": len(holders),
                              "holders": manifest}, indent=2, ensure_ascii=False))
    return {"count": len(holders), "holders": holders, "removed": removed}


def main():
    if not os.path.exists(HTML_FILE):
        log.error("HTML file not found: %s", HTML_FILE); return 1
    html = open(HTML_FILE, encoding="utf-8").read()
    if MARKER_START not in html or MARKER_END not in html:
        log.error("Data markers not found in %s. Not modifying.", HTML_FILE); return 1
    if not os.path.exists(SQL_FILE):
        log.error("SQL file not found: %s", SQL_FILE); return 1
    queries = load_queries(SQL_FILE)
    for q in ("base_product_dataset", "t_av_build", "remap_dataset", "product_detail_dataset"):
        if q not in queries:
            log.error("SQL file missing '-- @query: %s'.", q); return 1

    conn = None
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        log.info("Connected to PostgreSQL (%s:%s/%s as %s)  [Dashboard V2 — direct psycopg2, no MCP]",
                 DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["dbname"], DB_CONFIG["user"])
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(queries["base_product_dataset"])
            base_rows = cur.fetchall()
            log.info("Loaded product table (%d SKUs from location_wise_inv_stock ∩ holder ∩ amazon listing)",
                     len(base_rows))
            if "updated_at" in queries:
                cur.execute(queries["updated_at"]); updated_at = cur.fetchone()["updated_at"]
            else:
                updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            if not base_rows:
                log.error("Base query returned 0 rows — refusing to overwrite with empty data."); return 1
            dashboard_data, mp = build_dashboard_data(base_rows, updated_at)
            log.info("Loaded summary cards        (ALL: CRIT=%d LOW=%d HEALTHY=%d OVER=%d NODATA=%d TOTAL=%d)",
                     mp["ALL"]["CRITICAL"], mp["ALL"]["LOW"], mp["ALL"]["HEALTHY"],
                     mp["ALL"]["OVERSTOCKED"], mp["ALL"]["NO DATA"], mp["ALL"]["TOTAL"])
            log.info("Loaded portfolio holders    (%d holders)",
                     len(dashboard_data["allSummary"]["ALL"]["holders"]))

            # Stage the already-loaded base dataset + variant hierarchy into TEMP tables so the
            # per-location remap query does NOT re-scan order_transaction / location_wise_inv_stock.
            # t_base carries the per-site titles too, so the remap + product-detail queries can
            # apply the SAME location-aware title chain as db_sync.get_title() / remap_server.py.
            cur.execute("""CREATE TEMP TABLE t_base (sku text PRIMARY KEY, uk int, us int, de int,
                           total int, s7 int, s14 int, s30 int, holder_raw text, item_id text,
                           gtitle text, uk_title text, us_title text, de_title text) ON COMMIT DROP;""")
            psycopg2.extras.execute_values(cur,
                "INSERT INTO t_base (sku,uk,us,de,total,s7,s14,s30,holder_raw,item_id,gtitle,"
                "uk_title,us_title,de_title) VALUES %s",
                [(r["sku"], r["uk"], r["us"], r["de"], r["total"], r["s7"], r["s14"], r["s30"],
                  r["holder_raw"], r["item_id"], r["gtitle"],
                  r["uk_title"], r["us_title"], r["de_title"]) for r in base_rows])
            cur.execute(queries["t_av_build"])
            cur.execute("ANALYZE t_base;")
            cur.execute("ANALYZE t_av;")
            log.info("Staged temp tables for fast remap (t_base=%d rows + t_av variant hierarchy)", len(base_rows))

            remap, sku_universe = build_remap_data(cur, queries["remap_dataset"])
            product_detail = build_product_detail(cur, queries["product_detail_dataset"], sku_universe)
    except Exception as e:
        log.error("Database/build error — keeping previous embedded data. Details: %s", e)
        return 1
    finally:
        if conn is not None:
            conn.close()

    embedded = {"stock": dashboard_data["stock"], "allSummary": dashboard_data["allSummary"],
                "remap": remap, "productDetail": product_detail,
                "meta": {"version": "V2", "updated_at": updated_at,
                         "remap_locations": list(REMAP_LOCATIONS)}}

    block = (MARKER_START + "\n<script>\nvar EMBEDDED_DASHBOARD_DATA = "
             + safe_json(embedded) + ";\n</script>\n" + MARKER_END)
    log.info("Generated embedded data (%.1f KB)  [stock + allSummary + remap(%d loc) + productDetail(%d SKUs)]",
             len(block) / 1024, len(REMAP_LOCATIONS), len(product_detail))

    new_html = re.sub(re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END),
                      lambda _m: block, html, count=1, flags=re.DOTALL)
    if new_html == html:
        log.error("Marker block replacement produced no change — aborting."); return 1
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HTML_FILE), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new_html)
        os.replace(tmp, HTML_FILE)
    except Exception as e:
        log.error("Failed to write HTML: %s", e)
        try: os.remove(tmp)
        except Exception: pass
        return 1
    log.info("Updated dashboard-v2/stock_dashboard.html (stock dashboard + Remap + Product Detail)")

    # Generate one standalone Dashboard V2 per Portfolio Holder (filtered data only).
    # The common dashboard is already written; a failure here does not corrupt it.
    # Uses the ORIGINAL template so per-holder files differ ONLY in the embedded data block.
    try:
        gen = generate_holder_dashboards(html, base_rows, updated_at, remap, product_detail)
        log.info("Generated %d portfolio-holder Dashboard V2 files -> %s (manifest.json written)",
                 gen["count"], PH_DIR)
    except Exception as e:
        log.error("Per-holder generation failed (common dashboard is intact): %s", e)
        return 1

    log.info("Refresh completed successfully")
    return 0


if __name__ == "__main__":
    sys.exit(main())
