#!/usr/bin/env bash
# Pull the latest version (if installed from GitHub) and re-install. Your data in ./data is never touched.
# Wrapped in a function so bash reads the whole script before git pull replaces it.
main() {
  set -euo pipefail
  cd "$(dirname "$0")"
  .venv/bin/python db.py backup
  if [ -d .git ]; then
    git pull --ff-only
  else
    echo "Installed from a zip: copy the new zip over and unzip it here first (your data folder is kept)."
  fi
  exec ./install.sh
}
main "$@"
