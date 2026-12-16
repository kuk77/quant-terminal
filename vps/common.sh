#!/bin/bash
# Shared settings for the server scripts: loads .env and defines helpers.
set -u
APP_DIR_DEFAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$APP_DIR_DEFAULT/.env}"
[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE - copy .env.example to .env and fill it in"; exit 1; }
set -a; . "$ENV_FILE"; set +a
APP_DIR="${APP_DIR:-$APP_DIR_DEFAULT}"
K="$APP_DIR/venv/bin/kaggle"
PY="$APP_DIR/venv/bin/python"
SLUG="$KAGGLE_USERNAME/$KAGGLE_NOTEBOOK"
KEYS_REF="$KAGGLE_USERNAME/$KEYS_DATASET"
DATA_DIR="$APP_DIR/data"
SITE_DIR="$APP_DIR/site"
STATUS_FILE="$DATA_DIR/Quant_Dashboard_Data/1_Reference/data_status.json"
log(){ echo "[$(date '+%F %T %Z')] $*"; }
