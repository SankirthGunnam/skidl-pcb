#!/usr/bin/env bash
# Create the project virtualenv and install the FastAPI editor.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! python3 -c "import venv" >/dev/null 2>&1; then
  echo "python3 venv support is missing. On Debian/Ubuntu: sudo apt install python3-venv" >&2
  exit 1
fi

python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install -e .

if command -v npm >/dev/null 2>&1; then
  npm --prefix frontend install
  npm --prefix frontend run build
fi

echo
echo "Setup complete."
echo "Start the editor with:  .venv/bin/python -m skidl_pcb.cli run --foreground"
echo "Or:                     .venv/bin/skidl-pcb run --foreground"
echo "Open:                   http://127.0.0.1:8765"
echo "API docs:               http://127.0.0.1:8765/docs"
