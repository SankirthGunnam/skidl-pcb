"""Command line for the SKiDL PCB editor."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / ".watch"
PID_PATH = WATCH / "watchdog.pid"
LOG_PATH = WATCH / "watchdog.log"
URL = "http://127.0.0.1:8765"


def _pid() -> int | None:
    if not PID_PATH.is_file():
        return None
    text = PID_PATH.read_text().strip()
    if not text.isdigit():
        return None
    return int(text)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    cmdline = Path(f"/proc/{pid}/cmdline")
    if not cmdline.is_file():
        return False
    command = cmdline.read_bytes().replace(b"\x00", b" ").decode(errors="replace")
    return "skidl_pcb.watch" in command or "skidl_pcb.app" in command


def server_up() -> bool:
    try:
        with urllib.request.urlopen(URL, timeout=1) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def running_pid() -> int | None:
    pid = _pid()
    if pid and _alive(pid):
        return pid
    return None


def _python() -> str:
    venv = ROOT / ".venv" / "bin" / "python"
    if venv.is_file():
        return str(venv)
    return sys.executable


def start_detached() -> int:
    WATCH.mkdir(parents=True, exist_ok=True)
    log = LOG_PATH.open("a", encoding="utf-8")
    process = subprocess.Popen(
        [_python(), "-m", "skidl_pcb.watch"],
        cwd=ROOT,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    PID_PATH.write_text(str(process.pid) + "\n")
    deadline = time.time() + 8
    while time.time() < deadline:
        if server_up():
            return process.pid
        if process.poll() is not None:
            break
        time.sleep(0.2)
    raise SystemExit(f"Server did not start. See {LOG_PATH}")


def cmd_run(foreground: bool) -> int:
    pid = running_pid()
    if server_up() and pid:
        label = f" (pid {pid})"
        print(f"SKiDL PCB is already running at {URL}{label}")
        return 0
    # Avoid two watchdogs racing exports (stale PNG vs SVG).
    if pid:
        print(f"Stopping stale watchdog pid {pid}")
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        time.sleep(0.5)
    if foreground:
        from skidl_pcb.watch import main

        main()
        return 0
    started = start_detached()
    print(f"SKiDL PCB started at {URL} (pid {started})")
    return 0


def cmd_status() -> int:
    pid = running_pid()
    if server_up():
        label = f"pid {pid} " if pid else ""
        print(f"running {label}at {URL}")
        return 0
    print("stopped")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skidl-pcb")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="Start the PCB editor server")
    run.add_argument("--foreground", action="store_true", help="Keep the server attached to this terminal")
    sub.add_parser("status", help="Show whether the server is running")
    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run(args.foreground)
    if args.command == "status":
        return cmd_status()
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
