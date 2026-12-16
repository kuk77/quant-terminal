#!/bin/bash
# 1h15 after the US close: wait for the Kaggle run, download its output, rebuild the terminal.
# Retries automatically (MAX_RETRIES per day) if the data is not today's or not from EODHD.
. "$(dirname "$0")/common.sh"
STATE_DIR="$APP_DIR/state"; mkdir -p "$STATE_DIR"
TODAY_ET=$(TZ=America/New_York date +%F); DOW_ET=$(TZ=America/New_York date +%u)
exec 9>"$STATE_DIR/sync.lock"; flock -n 9 || { log "sync already running"; exit 0; }

retry(){
  local n; n=$(cat "$STATE_DIR/retries_$TODAY_ET" 2>/dev/null || echo 0)
  if [ "$n" -ge "${MAX_RETRIES:-2}" ]; then log "no more retries today ($1) - market holiday, or needs a look"; return; fi
  echo $((n + 1)) > "$STATE_DIR/retries_$TODAY_ET"
  log "$1 -> automatic retry $((n + 1))/${MAX_RETRIES:-2}: new run in 5 min, sync in 50 min"
  systemd-run --quiet --on-active=5min  --unit="qt-retry-run-$TODAY_ET-$n"  systemctl start quant-kaggle-run.service
  systemd-run --quiet --on-active=50min --unit="qt-retry-sync-$TODAY_ET-$n" systemctl start quant-kaggle-sync.service
}

for i in $(seq 1 60); do                                   # wait up to 60 minutes
  S=$($K kernels status "$SLUG" 2>/dev/null)
  case "$S" in
    *COMPLETE*) break ;;
    *ERROR*|*CANCEL*) log "run failed: $S - dashboard keeps the previous data"; retry "run failed"; exit 1 ;;
  esac
  [ "$i" -eq 1 ] && log "run not finished yet - waiting"
  sleep 60
done
echo "$S" | grep -q COMPLETE || { log "run still not finished - dashboard keeps the previous data"; exit 1; }

# download into a fresh folder, then swap, so a broken download never replaces good data
NEW="$APP_DIR/data.new"; rm -rf "$NEW" && mkdir -p "$NEW"
$K kernels output "$SLUG" -p "$NEW" -o >/dev/null 2>&1
[ -f "$NEW/Quant_Dashboard_Data/1_Reference/data_status.json" ] || { log "download incomplete"; retry "download incomplete"; exit 1; }
rm -rf "$APP_DIR/data.old"; [ -d "$DATA_DIR" ] && mv "$DATA_DIR" "$APP_DIR/data.old"; mv "$NEW" "$DATA_DIR"

cd "$APP_DIR/dashboard" && "$PY" build_terminal.py --base-dir "$DATA_DIR/Quant_Dashboard_Data" --out "$SITE_DIR" \
   || { log "TERMINAL BUILD FAILED - site not updated"; exit 1; }

LAST=$("$PY" -c "import json;print(json.load(open('$STATUS_FILE'))['data_last_date'])")
MODE=$("$PY" -c "import json;print(json.load(open('$STATUS_FILE'))['mode'])")
log "done - data_last_date $LAST, mode $MODE"
if [ "$DOW_ET" -le 5 ] && [ "$LAST" != "$TODAY_ET" ]; then retry "data ends $LAST, expected $TODAY_ET"
elif [ "$MODE" != "eodhd" ]; then retry "run was on $MODE, not EODHD"
fi
