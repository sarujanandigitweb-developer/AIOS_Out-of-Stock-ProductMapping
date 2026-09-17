#!/usr/bin/env bash
# =============================================================================
# run_hourly.sh — hourly runner for the Portfolio Stock Level Dashboard.
# Calls the EXISTING refresh_stock_dashboard.py (connect -> refresh -> generate
# common + per-holder dashboards -> upload all -> print summary).
# It does NOT change any generation, upload, or SQL logic — it only orchestrates
# the scheduled run: sets the working dir + env, prevents overlapping runs, and
# appends a full record (start/end/duration + generated/uploaded/inserted/
# updated/failed + status) to logs/dashboard_refresh.log.
# =============================================================================
set -u

# Resolve the directory this script lives in, so moving the project does not
# break the scheduled run (no absolute path is baked in).
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$HERE/logs"
LOG="$LOG_DIR/dashboard_refresh.log"
LOCK="$LOG_DIR/.refresh.lock"
PY="/usr/bin/python3"

mkdir -p "$LOG_DIR"
cd "$HERE" || { echo "[$(date '+%F %T')] FATAL: cannot cd to $HERE" >>"$LOG"; exit 1; }

# Cron has a minimal environment. Make the user site-packages (psycopg2) findable
# and allow optional credential overrides from an .env file (defaults are already
# baked into the script, so .env is optional).
export HOME="/home/led-247"
export PATH="/usr/local/bin:/usr/bin:/bin"
[ -f "$HERE/.env" ] && { set -a; . "$HERE/.env"; set +a; }

# ── Prevent overlapping runs (a run takes only minutes; interval is 1h) ──────
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "[$(date '+%F %T %Z')] RUN SKIPPED — previous execution still active" >>"$LOG"
  exit 0
fi

start_epoch=$(date +%s)
start_ts=$(date '+%F %T %Z')
echo "===================================================================" >>"$LOG"
echo "RUN START     : $start_ts" >>"$LOG"

# Run the existing workflow; capture output for the log AND for field parsing.
tmp="$(mktemp)"
"$PY" refresh_stock_dashboard.py >"$tmp" 2>&1
rc=$?
cat "$tmp" >>"$LOG"

end_epoch=$(date +%s)
dur=$(( end_epoch - start_epoch ))

# Pull the fields from the script's own summary lines.
sum="$(grep -E 'Upload summary:' "$tmp" | tail -1)"
field(){ echo "$sum" | grep -oE "$1=[0-9]+" | cut -d= -f2; }
gen="$(field generated)"; up="$(field uploaded)"; ins="$(field inserted)"
upd="$(field updated)";   fail="$(field failed)"
: "${gen:=?}" "${up:=?}" "${ins:=?}" "${upd:=?}" "${fail:=?}"
rm -f "$tmp"

if   [ "$rc" -eq 0 ]; then status="SUCCESS"
else                        status="FAILED (exit $rc)"; fi

echo "RUN END       : $(date '+%F %T %Z')" >>"$LOG"
echo "DURATION      : ${dur}s" >>"$LOG"
echo "GENERATED     : $gen" >>"$LOG"
echo "UPLOADED      : $up" >>"$LOG"
echo "INSERTED      : $ins" >>"$LOG"
echo "UPDATED       : $upd" >>"$LOG"
echo "FAILED        : $fail" >>"$LOG"
echo "EXIT CODE     : $rc" >>"$LOG"
echo "FINAL STATUS  : $status" >>"$LOG"
echo "" >>"$LOG"

# Return the script's exit code so cron/monitoring sees failures; a non-zero exit
# does NOT stop the next scheduled run (cron always fires again next hour).
exit "$rc"
