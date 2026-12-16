#!/bin/bash
# One-time server setup (Ubuntu 22.04 / 24.04). Run as root from the unzipped package folder:
#     sudo bash vps/install.sh
# Run it twice: the first run installs everything and creates .env; fill in .env, then run it again
# to configure nginx and start the daily timers. Safe to run again later (e.g. after an update).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Please run with sudo"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="${APP_DIR:-/opt/quant-terminal}"

echo "== 1/5 system packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip nginx curl unzip >/dev/null

echo "== 2/5 application files -> $APP_DIR"
mkdir -p "$APP_DIR"/{site,data,state}
cp -r "$SRC/dashboard" "$SRC/vps" "$APP_DIR/"
chmod +x "$APP_DIR"/vps/*.sh
NEW_ENV=0
if [ ! -f "$APP_DIR/.env" ]; then cp "$SRC/.env.example" "$APP_DIR/.env"; NEW_ENV=1; fi
chmod 600 "$APP_DIR/.env"
[ -f "$APP_DIR/site/index.html" ] || cat > "$APP_DIR/site/index.html" <<'HTML'
<!doctype html><meta charset="utf-8"><title>Quant Terminal</title>
<body style="background:#111;color:#ccc;font-family:monospace;padding:40px">Quant Terminal — waiting for the first data load.</body>
HTML

echo "== 3/5 Python environment"
[ -d "$APP_DIR/venv" ] || python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -q --upgrade pip
"$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/dashboard/requirements.txt"

if [ "$NEW_ENV" = 1 ]; then
  echo
  echo "Created $APP_DIR/.env — fill it in now:   nano $APP_DIR/.env"
  echo "Then run this script again:              sudo bash vps/install.sh"
  exit 0
fi
set -a; . "$APP_DIR/.env"; set +a
[ "${KAGGLE_USERNAME:-your_kaggle_username}" != "your_kaggle_username" ] || { echo "Fill in KAGGLE_USERNAME / KAGGLE_KEY in $APP_DIR/.env first"; exit 1; }

echo "== 4/5 nginx for $DOMAIN"
sed -e "s#__DOMAIN__#$DOMAIN#g" -e "s#__APP_DIR__#$APP_DIR#g" "$SRC/vps/nginx/quant-terminal.conf" > /etc/nginx/sites-available/quant-terminal
ln -sf /etc/nginx/sites-available/quant-terminal /etc/nginx/sites-enabled/quant-terminal
nginx -t && systemctl reload nginx

echo "== 5/5 daily timers (Mon-Fri, New York time)"
for u in quant-kaggle-run.service quant-kaggle-run.timer quant-kaggle-sync.service quant-kaggle-sync.timer; do
  sed "s#__APP_DIR__#$APP_DIR#g" "$SRC/vps/systemd/$u" > "/etc/systemd/system/$u"
done
systemctl daemon-reload
systemctl enable --now quant-kaggle-run.timer quant-kaggle-sync.timer >/dev/null

echo
if "$APP_DIR/venv/bin/kaggle" kernels list --mine --page-size 3 >/dev/null 2>&1; then
  echo "✅ Kaggle API works for $KAGGLE_USERNAME"
else
  echo "❌ Kaggle API check failed — check KAGGLE_USERNAME / KAGGLE_KEY in $APP_DIR/.env"
fi
systemctl list-timers 'quant-kaggle-*' --no-pager
echo
echo "Next: sudo $APP_DIR/vps/set_eodhd_key.sh   (then HTTPS and the first run — see DEPLOYMENT_GUIDE.md)"
