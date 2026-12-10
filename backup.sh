#!/usr/bin/env bash
# Copy the database to data/backups (keeps the last 30). Run nightly by glp1-backup.timer.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/python db.py backup
