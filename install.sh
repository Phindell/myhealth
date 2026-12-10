#!/usr/bin/env bash
# MyHealth installer for Raspberry Pi OS (Debian). Safe to run again.
set -euo pipefail
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
RUN_USER="$(id -un)"
PORT="${MYHEALTH_PORT:-8080}"

say() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user (not with sudo). It will ask for sudo when needed."; exit 1
fi

say "Checking free space"
free_mb=$(df -Pm . | awk 'NR==2 {print $4}')
if [ "${free_mb:-0}" -lt 400 ]; then
  echo "Only ${free_mb} MB free on this disk. The app needs about 150 MB, plus room to download it (400 MB free to be safe)."
  echo "Free some space (for example: sudo apt-get clean) and run ./install.sh again."
  exit 1
fi
echo "${free_mb} MB free: OK"

say "Checking system packages"
need=()
python3 -c 'import venv, ensurepip' 2>/dev/null || need+=(python3-venv)
command -v git >/dev/null || need+=(git)
command -v curl >/dev/null || need+=(curl)
[ -f /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf ] || need+=(fonts-dejavu-core)
if [ ${#need[@]} -gt 0 ]; then
  sudo apt-get update -qq
  sudo apt-get install -y "${need[@]}"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || { echo "Python 3.9 or newer is needed."; exit 1; }

say "Setting up Python environment (.venv)"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet --no-cache-dir -r requirements.txt

say "Preparing database"
mkdir -p data
chmod 700 data
.venv/bin/python db.py

if [ ! -f .env ]; then
  umask 077
  printf 'MYHEALTH_SECRET=%s\nMYHEALTH_PORT=%s\n' "$(.venv/bin/python -c 'import secrets;print(secrets.token_hex(24))')" "$PORT" > .env
fi
PORT="$(grep -E '^MYHEALTH_PORT=' .env | cut -d= -f2)"

# Is the port taken by something other than us?
if ss -ltnH "sport = :$PORT" 2>/dev/null | grep -q . && ! systemctl is-active --quiet myhealth; then
  for p in 8081 8082 8090 8181 8888; do
    if ! ss -ltnH "sport = :$p" | grep -q .; then
      echo "Port $PORT is in use, using $p instead."
      sed -i "s/^MYHEALTH_PORT=.*/MYHEALTH_PORT=$p/" .env; PORT=$p; break
    fi
  done
fi
chmod +x myhealth update.sh backup.sh

say "Installing background services (needs sudo)"
tmp="$(mktemp -d)"
for f in deploy/*.service deploy/*.timer; do
  sed -e "s#@APP_DIR@#$APP_DIR#g" -e "s#@USER@#$RUN_USER#g" "$f" > "$tmp/$(basename "$f")"
done
sudo install -m 644 "$tmp"/* /etc/systemd/system/
rm -rf "$tmp"
sudo systemctl daemon-reload
sudo systemctl enable --now myhealth.service myhealth-sync.timer myhealth-backup.timer
sudo systemctl restart myhealth.service

say "Checking the app is up"
for i in $(seq 1 20); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [ "${ok:-}" != 1 ]; then
  echo "The app did not start. Recent log:"; sudo journalctl -u myhealth -n 30 --no-pager; exit 1
fi

HOST="$(hostname)"
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
cat <<MSG

✅ MyHealth is running.

Open on your iPhone/iPad (same Wi-Fi):
    http://$HOST.local:$PORT
    http://$IP:$PORT        (if the first one doesn't load)

Then in Safari: Share → Add to Home Screen.
First time: tap "Connect your Garmin account" on the Home page.
MSG
