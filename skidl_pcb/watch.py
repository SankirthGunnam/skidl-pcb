"""Watch board files, refresh checks and views, and serve a live status page."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from skidl_pcb.agent_chat import snapshot as chat_snapshot, start_message
from skidl_pcb.projects import create_project

ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT / "boards"
WATCH_DIR = ROOT / ".watch"
FEEDBACK_DIR = ROOT / "feedback"
FEEDBACK_PATH = FEEDBACK_DIR / "notes.jsonl"
STATUS_PATH = WATCH_DIR / "status.json"
EVENTS_PATH = WATCH_DIR / "events.jsonl"
PID_PATH = WATCH_DIR / "watchdog.pid"
FEEDBACK_LOCK = threading.Lock()
BOARD_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
HOST = "127.0.0.1"
PORT = 8765
POLL_SECONDS = 2

PAGE_PATH = Path(__file__).resolve().parent / "web" / "index.html"


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _mtime(path: Path) -> str | None:
    if not path.is_file():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")


def _write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n")
    temporary.replace(path)


def _append_event(message: str) -> None:
    event = {"at": _now(), "message": message}
    with EVENTS_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _drc_findings(name: str) -> list[dict]:
    data = _read_json(WATCH_DIR / name / "drc.json") or {}
    findings = []
    for item in data.get("violations") or []:
        findings.append({
            "severity": str(item.get("severity") or "error"),
            "kind": str(item.get("type") or "violation"),
            "text": str(item.get("description") or "DRC violation"),
        })
    for item in data.get("unconnected_items") or []:
        findings.append({
            "severity": "error",
            "kind": "unconnected",
            "text": str(item.get("description") or "Unconnected item"),
        })
    return findings[:40]


def _erc_findings(name: str) -> list[dict]:
    data = _read_json(WATCH_DIR / name / "erc.json") or {}
    findings = []
    for sheet in data.get("sheets") or []:
        for item in sheet.get("violations") or []:
            findings.append({
                "severity": str(item.get("severity") or "warning"),
                "kind": str(item.get("type") or "erc"),
                "text": str(item.get("description") or "ERC finding"),
                "sheet": str(sheet.get("path") or "/"),
            })
    return findings[:40]


def _feedback_notes(board: str | None = None) -> list[dict]:
    if not FEEDBACK_PATH.is_file():
        return []
    notes = []
    for line in FEEDBACK_PATH.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue
        if board and item.get("board") != board:
            continue
        notes.append(item)
    notes.reverse()
    return notes


def _append_feedback(note: dict) -> None:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    with FEEDBACK_LOCK:
        with FEEDBACK_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(note) + "\n")


def _set_feedback_status(note_id: str, status: str) -> dict | None:
    with FEEDBACK_LOCK:
        notes = []
        found = None
        if FEEDBACK_PATH.is_file():
            for line in FEEDBACK_PATH.read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict) and item.get("id") == note_id:
                    item["status"] = status
                    item["updated_at"] = _now()
                    found = item
                if isinstance(item, dict):
                    notes.append(item)
        if found is None:
            return None
        temporary = FEEDBACK_PATH.with_suffix(".tmp")
        temporary.write_text("".join(json.dumps(item) + "\n" for item in notes), encoding="utf-8")
        temporary.replace(FEEDBACK_PATH)
        return found


def _recent_events(limit: int = 30) -> list[dict]:
    if not EVENTS_PATH.is_file():
        return []
    lines = EVENTS_PATH.read_text(encoding="utf-8").splitlines()
    events = []
    for line in lines[-limit:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    events.reverse()
    return events


def _board_dirs() -> list[Path]:
    if not BOARDS.is_dir():
        return []
    return sorted(
        path for path in BOARDS.iterdir()
        if path.is_dir() and (path / "board.py").is_file() and path.name != "template"
    )


def _fingerprint(board_dir: Path) -> str:
    watched = [board_dir / "board.py", board_dir / "placement.json"]
    kicad = board_dir / "kicad"
    if kicad.is_dir():
        watched.extend(sorted(kicad.glob("*.kicad_pcb")))
        watched.extend(sorted(kicad.glob("*.kicad_sch")))
    parts = []
    for path in watched:
        if path.is_file():
            stat = path.stat()
            parts.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
    return "|".join(parts)


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False)


def _run_drc(pcb: Path, report: Path) -> dict:
    completed = _run([
        "kicad-cli", "pcb", "drc",
        "--format", "json",
        "--severity-all",
        "--output", str(report),
        str(pcb),
    ])
    if not report.is_file():
        return {
            "ok": False,
            "violations": None,
            "unconnected": None,
            "error": completed.stderr.strip() or completed.stdout.strip() or "DRC did not write a report",
        }
    data = json.loads(report.read_text())
    violations = data.get("violations") or []
    unconnected = data.get("unconnected_items") or []
    return {
        "ok": not violations and not unconnected,
        "violations": len(violations),
        "unconnected": len(unconnected),
        "error": None,
    }


def _run_erc(schematic: Path, report: Path) -> dict:
    completed = _run([
        "kicad-cli", "sch", "erc",
        "--format", "json",
        "--severity-all",
        "--output", str(report),
        str(schematic),
    ])
    if not report.is_file():
        return {
            "errors": None,
            "warnings": None,
            "error": completed.stderr.strip() or "ERC did not write a report",
        }
    data = json.loads(report.read_text())
    errors = 0
    warnings = 0
    for sheet in data.get("sheets") or []:
        for violation in sheet.get("violations") or []:
            severity = str(violation.get("severity", "")).lower()
            if severity == "error":
                errors += 1
            else:
                warnings += 1
    return {"errors": errors, "warnings": warnings, "error": None}


def _view(board: str, path: Path, title: str) -> dict | None:
    if not path.is_file():
        return None
    return {
        "title": title,
        "url": f"/view/{board}/{path.name}",
        "mtime": _mtime(path),
    }


def _export_views(board_dir: Path, out_dir: Path) -> dict:
    name = board_dir.name
    pcb = board_dir / "kicad" / f"{name}.kicad_pcb"
    schematic = board_dir / "kicad" / f"{name}.kicad_sch"
    out_dir.mkdir(parents=True, exist_ok=True)

    schematic_views = []
    if schematic.is_file():
        sch_dir = out_dir / "schematic"
        if sch_dir.exists():
            shutil.rmtree(sch_dir)
        sch_dir.mkdir()
        _run([
            "kicad-cli", "sch", "export", "svg",
            "--exclude-drawing-sheet",
            "--output", str(sch_dir),
            str(schematic),
        ])
        sheets = sorted(sch_dir.glob("*.svg"), key=lambda path: (path.stem != name, path.name))
        for svg in sheets:
            target = out_dir / f"schematic-{svg.name}"
            shutil.copyfile(svg, target)
            title = "Schematic" if svg.stem == name else f"Schematic · {svg.stem.removeprefix(name + '-')}"
            item = _view(name, target, title)
            if item:
                schematic_views.append(item)

    pcb_2d = []
    if pcb.is_file():
        plots = (
            ("pcb-front.svg", "PCB front", "F.Cu,F.SilkS,F.Fab,Edge.Cuts", False),
            ("pcb-back.svg", "PCB back", "B.Cu,B.SilkS,B.Fab,Edge.Cuts", True),
            ("pcb-copper.svg", "PCB copper", "F.Cu,B.Cu,Edge.Cuts", False),
        )
        for filename, title, layers, mirror in plots:
            target = out_dir / filename
            command = [
                "kicad-cli", "pcb", "export", "svg",
                "--fit-page-to-board",
                "--exclude-drawing-sheet",
                "--mode-single",
                "--layers", layers,
                "--output", str(target),
                str(pcb),
            ]
            if mirror:
                command.insert(-1, "--mirror")
            _run(command)
            item = _view(name, target, title)
            if item:
                pcb_2d.append(item)

    pcb_3d = []
    if pcb.is_file():
        renders = (
            ("pcb-3d-top.png", "3D top", "top", ""),
            ("pcb-3d-bottom.png", "3D bottom", "bottom", ""),
            ("pcb-3d-iso.png", "3D angled", "top", "-45,0,35"),
        )
        for filename, title, side, rotate in renders:
            target = out_dir / filename
            command = [
                "kicad-cli", "pcb", "render",
                "--side", side,
                "--quality", "basic",
                "--background", "opaque",
                "--width", "1200",
                "--height", "800",
                "--output", str(target),
                str(pcb),
            ]
            if rotate:
                command[1:1] = []
                command.extend(["--perspective", "--rotate", rotate])
            _run(command)
            item = _view(name, target, title)
            if item:
                pcb_3d.append(item)

    return {"schematic": schematic_views, "pcb_2d": pcb_2d, "pcb_3d": pcb_3d}


class WatchState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.fingerprints: dict[str, str] = {}
        self.boards: dict[str, dict] = {}
        self.checked_at: str | None = None

    def snapshot(self) -> dict:
        with self.lock:
            boards = []
            for board in self.boards.values():
                item = dict(board)
                name = str(item.get("name") or "")
                item["drc_findings"] = _drc_findings(name)
                item["erc_findings"] = _erc_findings(name)
                boards.append(item)
            return {
                "checked_at": self.checked_at,
                "boards": boards,
                "events": _recent_events(),
            }


STATE = WatchState()


def check_boards(force: bool = False) -> None:
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    for board_dir in _board_dirs():
        name = board_dir.name
        fingerprint = _fingerprint(board_dir)
        previous = STATE.fingerprints.get(name)
        pcb = board_dir / "kicad" / f"{name}.kicad_pcb"
        schematic = board_dir / "kicad" / f"{name}.kicad_sch"
        out_dir = WATCH_DIR / name
        changed = force or previous != fingerprint
        current = dict(STATE.boards.get(name, {}))
        current.update({
            "name": name,
            "pcb": str(pcb) if pcb.is_file() else None,
            "pcb_mtime": _mtime(pcb),
        })
        if changed and pcb.is_file():
            out_dir.mkdir(parents=True, exist_ok=True)
            drc = _run_drc(pcb, out_dir / "drc.json")
            erc = _run_erc(schematic, out_dir / "erc.json") if schematic.is_file() else {
                "errors": None, "warnings": None, "error": "schematic missing",
            }
            views = _export_views(board_dir, out_dir)
            current.update({
                "drc_violations": drc["violations"],
                "unconnected": drc["unconnected"],
                "drc_ok": drc["ok"],
                "drc_error": drc["error"],
                "erc_errors": erc["errors"],
                "erc_warnings": erc["warnings"],
                "erc_error": erc["error"],
                "views": views,
                "checked_at": _now(),
            })
            summary = (
                f"{name}: DRC {drc['violations']} violations, "
                f"ERC {erc['errors']} errors, "
                f"{len(views['schematic'])} schematic, "
                f"{len(views['pcb_2d'])} 2D, {len(views['pcb_3d'])} 3D views"
            )
            if previous is None:
                _append_event("first check · " + summary)
            else:
                _append_event("board files changed · " + summary)
        elif not pcb.is_file():
            current.update({
                "drc_violations": None,
                "unconnected": None,
                "drc_ok": False,
                "erc_errors": None,
                "erc_warnings": None,
                "views": {"schematic": [], "pcb_2d": [], "pcb_3d": []},
                "checked_at": _now(),
            })
            if previous != fingerprint:
                _append_event(f"{name}: PCB is missing")
        STATE.fingerprints[name] = fingerprint
        results[name] = current

    with STATE.lock:
        STATE.boards = results
        STATE.checked_at = _now()
        payload = {
            "checked_at": STATE.checked_at,
            "boards": list(STATE.boards.values()),
        }
    _write_json(STATUS_PATH, payload)


def watch_loop() -> None:
    check_boards(force=True)
    while True:
        time.sleep(POLL_SECONDS)
        try:
            check_boards()
        except Exception as exc:  # Keep the GUI alive if one check fails.
            _append_event(f"watchdog check failed: {exc}")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path == "/":
            if not PAGE_PATH.is_file():
                self._send(500, b"viewer page missing", "text/plain")
                return
            self._send(200, PAGE_PATH.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/api/status":
            self._send(200, json.dumps(STATE.snapshot()).encode(), "application/json")
            return
        if path == "/api/chat":
            query = urlparse(self.path).query
            board = ""
            for part in query.split("&"):
                if part.startswith("board="):
                    board = unquote(part.split("=", 1)[1])
            try:
                chat = chat_snapshot(board)
            except ValueError as exc:
                self._send(400, str(exc).encode(), "text/plain")
                return
            self._send(200, json.dumps(chat).encode(), "application/json")
            return
        if path == "/api/feedback":
            query = urlparse(self.path).query
            board = None
            for part in query.split("&"):
                if part.startswith("board="):
                    board = unquote(part.split("=", 1)[1])
            self._send(200, json.dumps({"notes": _feedback_notes(board)}).encode(), "application/json")
            return
        if path.startswith("/view/"):
            parts = Path(path).parts
            if len(parts) == 4:
                board, filename = parts[2], parts[3]
                target = (WATCH_DIR / board / filename).resolve()
                root = (WATCH_DIR / board).resolve()
                if target.is_file() and target.parent == root:
                    content_type = "image/png" if target.suffix == ".png" else "image/svg+xml"
                    self._send(200, target.read_bytes(), content_type)
                    return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        path = unquote(urlparse(self.path).path)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 20000:
            self._send(400, b"invalid body", "text/plain")
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            self._send(400, b"invalid json", "text/plain")
            return
        if not isinstance(payload, dict):
            self._send(400, b"invalid json", "text/plain")
            return
        if path == "/api/projects":
            name = str(payload.get("name") or "").strip()
            try:
                create_project(name)
            except ValueError as exc:
                self._send(400, str(exc).encode(), "text/plain")
                return
            self._send(200, json.dumps({"name": name}).encode(), "application/json")
            return
        if path == "/api/chat":
            message = str(payload.get("message") or "")
            board = str(payload.get("board") or "")
            try:
                chat = start_message(message, board)
            except ValueError as exc:
                self._send(400, str(exc).encode(), "text/plain")
                return
            except RuntimeError as exc:
                self._send(409, str(exc).encode(), "text/plain")
                return
            self._send(200, json.dumps(chat).encode(), "application/json")
            return
        if path == "/api/feedback":
            board = str(payload.get("board") or "")
            text = str(payload.get("text") or "").strip()
            severity = str(payload.get("severity") or "note").lower()
            if not board or any(char not in BOARD_NAME for char in board) or not (BOARDS / board / "board.py").is_file():
                self._send(400, b"unknown board", "text/plain")
                return
            if not text or len(text) > 2000:
                self._send(400, b"note text required", "text/plain")
                return
            if severity not in {"error", "warning", "info", "note"}:
                severity = "note"
            note = {
                "id": f"{int(time.time() * 1000)}-{os.getpid()}",
                "at": _now(),
                "board": board,
                "severity": severity,
                "text": text,
                "status": "open",
            }
            _append_feedback(note)
            self._send(200, json.dumps(note).encode(), "application/json")
            return
        if path == "/api/feedback/status":
            note_id = str(payload.get("id") or "")
            status = str(payload.get("status") or "")
            if status not in {"open", "done"}:
                self._send(400, b"invalid status", "text/plain")
                return
            note = _set_feedback_status(note_id, status)
            if note is None:
                self._send(404, b"note not found", "text/plain")
                return
            self._send(200, json.dumps(note).encode(), "application/json")
            return
        self._send(404, b"not found", "text/plain")


def main() -> None:
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(str(os.getpid()) + "\n")
    thread = threading.Thread(target=watch_loop, name="pcb-watch", daemon=True)
    thread.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"PCB watchdog GUI: http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
