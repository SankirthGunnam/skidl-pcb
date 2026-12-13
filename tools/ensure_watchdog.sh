#!/usr/bin/env bash
# Start the PCB watchdog if it is not already running.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WATCH="$ROOT/.watch"
PIDFILE="$WATCH/watchdog.pid"
LOG="$WATCH/watchdog.log"
mkdir -p "$WATCH"

if [[ -f "$PIDFILE" ]]; then
  pid="$(tr -d '[:space:]' < "$PIDFILE")"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    if tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q "skidl_pcb.watch"; then
      exit 0
    fi
  fi
fi

cd "$ROOT"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  "$ROOT/.venv/bin/python" -m skidl_pcb.cli run >/dev/null
else
  /usr/bin/python3 -m skidl_pcb.cli run >/dev/null
fi
