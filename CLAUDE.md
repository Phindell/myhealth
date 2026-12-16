# MyHealth: notes for Claude

A personal GLP-1 progress tracker. It runs on the owner's Raspberry Pi and is used mostly from an iPhone/iPad as a home-screen web app. Read this file before changing anything.

## The owner
- Works on a Windows PC, an iPhone and an iPad. The Raspberry Pi is the main system. Keep explanations short.
- Not a developer. Give exact commands to copy, one per code block, and say **where** each one runs (PowerShell on the PC, or on the Pi).
- **Whenever a task needs the Pi, always give the SSH command first:** `ssh pi@192.168.0.100` (from PowerShell on the PC). If they are already on the Pi (their prompt shows `pi@raspberrypi`), say so and skip it.
- They often run commands in a terminal on the Pi itself, or ask Claude on the Pi to do things.

## How it is deployed (live setup)
| What | Where |
|---|---|
| Code on the Pi | `~/myhealth` (git clone of `Phindell/myhealth`, branch `main`) |
| App, local network | `http://192.168.0.100:8081`. Port 8080 is taken by their **calendar page for the morning TV (Home Assistant)**; don't touch it. |
| App, anywhere (Tailscale) | `https://raspberrypi.tail0cd87e.ts.net` via `sudo tailscale serve --bg 8081` (Pi Tailscale IP 100.83.96.15). iPhone/iPad use the Tailscale app. |
| Data | `~/myhealth/data/myhealth.db` (SQLite, git-ignored); nightly backups in `data/backups/` (keeps 30) |
| Settings/secrets | `~/myhealth/.env` (`MYHEALTH_SECRET`, `MYHEALTH_PORT=8081`), git-ignored |
| Garmin login tokens | `~/.garminconnect` (no password is stored) |
| Services | `myhealth.service` (web app), `myhealth-sync.timer` (every 2 h), `myhealth-backup.timer` (03:15) |

The Mi scale → Garmin upload is a **separate, existing script** on the Pi: `~/ble-scale-sync` (not a systemd unit). MyHealth only reads from Garmin Connect; never modify that script from this repo. If weigh-ins are missing in MyHealth, first check whether Garmin has them (Dec 2026: the owner's readings stopped reaching Garmin while a child's got through; it was fixed in ble-scale-sync's own settings, with Claude on the Pi).

## Shipping a change
1. Edit, test locally (below), commit, and push to `main` on `Phindell/myhealth`. The repo is **public**: never commit health data, `.env`, tokens or the owner's email.
2. The owner updates the Pi:
   ```
   ssh pi@192.168.0.100
   cd ~/myhealth && ./update.sh
   ```
   `update.sh` backs up the database, runs `git pull`, and re-runs `install.sh`. `install.sh` is idempotent: it keeps `.env`, the port and the data.
3. Database changes must be **additive** (`CREATE TABLE IF NOT EXISTS`, or `ALTER TABLE ... ADD COLUMN` guarded by a check) because the live database already has data. Do it in `db.init_db()`, which runs at app start.

## Architecture
- `app.py`: Flask app, served by waitress. Server-rendered Jinja pages plus `/api/series` JSON for charts. It also holds the PIN lock (`before_request`), the Garmin web login (`/garmin/login` and `/garmin/mfa`), CSV export, `/report` and `/report.pdf`.
- `db.py`: schema, settings key/value table, lab presets (UK and US units), and backup. `python db.py backup` and `python db.py reset-pin` work from the command line.
- `garmin_sync.py`: uses `garminconnect` (0.3.x API). It pulls body composition (grams to kg) and daily steps, sleep and resting HR. Rows with `source='manual'` in `weights` are never overwritten. **Weigh-ins under `settings.ignore_below_kg` (default 145 lb = 65.77 kg) are skipped**: those are the owner's kids using the same scale. The owner's goal is 150 lb, so the cutoff must stay below that. Changing the cutoff deletes synced rows under it and re-checks 2 years of history once.
- **Period log** (`/period`, table `periods`): start date, end date and flow (Spotting/Light/Medium/Heavy) only. Cycles are irregular. The owner explicitly does **not** want symptom tracking, reminders or predictions here. It is not in the doctor PDF (privacy); it is in the CSV export.
- `pdf_report.py`: the doctor summary PDF, made with fpdf2 and DejaVu fonts. It falls back to plain ASCII if the fonts are missing.
- `templates/`: one page per tab (Home, Dose, Feel, BP, Labs, Trends) plus Settings, report, PIN and Garmin login.
- `static/app.js`: Chart.js helpers (`GLP.weightChart`, `bpChart`, `labChart`, `trends`, `sharePdf`). Dose-change markers and reference bands are drawn by custom plugins. Chart.js is vendored in `static/vendor/`.
- `static/style.css`: mobile-first, light and dark mode, chart colours `--s1`/`--s2`/`--s3` and status colours.
- `myhealth`: helper CLI (`status`, `sync`, `logs`, `url`, `update`, `backup`, `reset-pin`, `uninstall`).
- Weights are stored in kg. Display units (kg or lb) come from `settings.weight_unit` through `to_disp()` and `from_disp()`.

## Test locally before pushing
```
python3 -m venv /tmp/v && /tmp/v/bin/pip install -r requirements.txt
MYHEALTH_DATA=/tmp/mh MYHEALTH_PORT=8765 /tmp/v/bin/python scripts/seed_demo.py
MYHEALTH_DATA=/tmp/mh MYHEALTH_PORT=8765 /tmp/v/bin/python app.py
```
Then check the pages at iPhone size (Playwright `devices['iPhone 13']`), in both light and dark mode. Garmin can't be reached from Claude's cloud sandbox, so sync is only tested on the Pi.

## History
- Built Dec 2026: doses, side effects, weight and body composition from Garmin, BP, blood tests, trends, CSV and PDF doctor summary, PIN lock. Originally called "GLP-1 Tracker" and renamed to MyHealth.
- Installed on the Pi, Garmin connected and syncing, Tailscale HTTPS set up.
- Added period log and the under-145-lb weigh-in filter.
- `scripts/import_history.py` imports past weights/doses/settings from a CSV pasted on the Pi (personal data is never committed). Used once to load the owner's Zepbound history (Sep–Dec 2026 weekly averages as manual weigh-ins with notes; doses only on the 3 dates they gave). `weights.notes` column added for this.
- Ideas not done yet: making the Pi a Tailscale subnet router to reach the whole home network.
