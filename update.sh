#!/usr/bin/env bash
# Pull the latest version and restart. Your data in ./data is never touched.
# Wrapped in a function so bash reads the whole script before git pull replaces it.
main() {
  set -euo pipefail
  cd "$(dirname "$0")"
  .venv/bin/python db.py backup
  git pull --ff-only
  exec ./install.sh
}
main "$@"
