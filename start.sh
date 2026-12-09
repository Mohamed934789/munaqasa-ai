#!/usr/bin/env bash
# Linux / macOS: first run creates the environment and installs packages; later runs just start the app.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  PY=""
  for c in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11, 5) else 1)'; then PY="$c"; break; fi
  done
  [ -n "$PY" ] || { echo "Python 3.11.5 or newer is required (python.org, or your package manager: python3.12 and python3.12-venv)."; exit 1; }
  "$PY" -m venv .venv || { echo "Could not create .venv. On Debian/Ubuntu: sudo apt install python3-venv"; exit 1; }
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt -c constraints.txt
fi
[ -f .env ] || { cp .env.example .env; echo "Created .env — put your OPENAI_API_KEY in it to enable the agents."; }
exec .venv/bin/python run.py
