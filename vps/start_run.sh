#!/bin/bash
# 15 min after the US close: start a new run of the daily notebook on Kaggle (does not wait).
. "$(dirname "$0")/common.sh"
W="$APP_DIR/kaggle_push"
S=$($K kernels status "$SLUG" 2>/dev/null)
case "$S" in *RUNNING*|*QUEUED*) log "a run is already in progress - not starting another"; exit 0 ;; esac
rm -rf "$W" && mkdir -p "$W"
$K kernels pull "$SLUG" -p "$W" -m >/dev/null 2>&1 || { log "pull of $SLUG failed"; exit 1; }
# runs started through the API get no Kaggle Secrets -> attach the private dataset that holds the EODHD key
"$PY" - "$W/kernel-metadata.json" "$KEYS_REF" <<'PY'
import json, sys
p, ds = sys.argv[1], sys.argv[2]; m = json.load(open(p))
src = m.setdefault("dataset_sources", [])
if ds not in src:
    src.append(ds)
json.dump(m, open(p, "w"), indent=1)
PY
grep -q "$KEYS_REF" "$W/kernel-metadata.json" || { log "could not attach $KEYS_REF - not starting"; exit 1; }
$K kernels push -p "$W" 2>&1 | grep -v Warning
log "run started ($SLUG, key dataset attached)"
