#!/bin/bash
# Asks for the EODHD API key, checks it against EODHD, then saves it (keys/eodhd_key.txt, root only)
# and uploads it to your PRIVATE Kaggle dataset, which the daily notebook reads.
. "$(dirname "$0")/common.sh"
KD="$APP_DIR/keys"; mkdir -p "$KD" && chmod 700 "$KD"
read -s -p "Paste your EODHD API key: " KEY; echo
KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
CODE=$(curl -s -o /dev/null -w "%{http_code}" "https://eodhd.com/api/eod/AAPL.US?from=$(date -d '-10 days' +%F)&api_token=$KEY&fmt=json")
if [ "$CODE" != "200" ]; then echo "❌ EODHD answered HTTP $CODE - key not accepted, nothing saved."; unset KEY; exit 1; fi
printf '%s' "$KEY" > "$KD/eodhd_key.txt" && chmod 600 "$KD/eodhd_key.txt"; unset KEY
printf '{"title": "%s", "id": "%s", "licenses": [{"name": "other"}]}\n' "$KEYS_DATASET" "$KEYS_REF" > "$KD/dataset-metadata.json"
if $K datasets files "$KEYS_REF" >/dev/null 2>&1; then
  $K datasets version -p "$KD" -m "key update" >/dev/null && echo "✅ key OK - new version of $KEYS_REF published"
else
  $K datasets create -p "$KD" >/dev/null && echo "✅ key OK - private dataset $KEYS_REF created"   # private by default
fi
