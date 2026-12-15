"""Watch board files, refresh checks and views, and serve a live status page."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_DIR = ROOT / "previews"


def directory_writable(directory: Path) -> bool:
    created = False
    try:
        if not directory.is_dir():
            directory.mkdir(parents=True, exist_ok=True)
            created = True
        probe = directory / ".skidl-write-probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False
    finally:
        if created:
            try:
                directory.rmdir()
            except OSError:
                pass


def state_base() -> Path:
    if directory_writable(ROOT):
        return ROOT
    base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / "skidl-pcb"
    base.mkdir(parents=True, exist_ok=True)
    return base


STATE_BASE = state_base()
BOARDS = ROOT / "boards"
WATCH_DIR = STATE_BASE / ".watch"
FEEDBACK_DIR = ROOT / "feedback" if STATE_BASE == ROOT else STATE_BASE / "feedback"
FEEDBACK_PATH = FEEDBACK_DIR / "notes.jsonl"
STATUS_PATH = WATCH_DIR / "status.json"
EVENTS_PATH = WATCH_DIR / "events.jsonl"
PID_PATH = WATCH_DIR / "watchdog.pid"
FEEDBACK_LOCK = threading.Lock()
BOARD_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
HOST = "127.0.0.1"
PORT = 8765
POLL_SECONDS = 2
WEB_DIR = Path(__file__).resolve().parent / "web"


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


def _report_file(name: str, filename: str) -> Path:
    live = WATCH_DIR / name / filename
    if live.is_file():
        return live
    return PREVIEW_DIR / name / filename


def _drc_findings(name: str) -> list[dict]:
    data = _read_json(_report_file(name, "drc.json")) or {}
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
    data = _read_json(_report_file(name, "erc.json")) or {}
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


def note_count() -> int:
    if not FEEDBACK_PATH.is_file():
        return 0
    return sum(1 for line in FEEDBACK_PATH.read_text(encoding="utf-8").splitlines() if line.strip())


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
    from skidl_pcb.projects import iter_board_dirs

    return iter_board_dirs()


def _fingerprint(board_dir: Path) -> str:
    watched = [board_dir / "board.py", board_dir / "placement.json"]
    kicad = board_dir / "kicad"
    if kicad.is_dir():
        watched.extend(sorted(kicad.glob("*.kicad_pcb")))
        watched.extend(sorted(kicad.glob("*.kicad_dru")))
        watched.extend(sorted(kicad.glob("*.kicad_sch")))
    parts = []
    for path in watched:
        if path.is_file():
            stat = path.stat()
            parts.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
    return "|".join(parts)


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(command, 127, "", str(exc))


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
    violations = list(data.get("violations") or [])
    unconnected = data.get("unconnected_items") or []
    try:
        from skidl_pcb.track_rules import check_board

        for item in check_board(pcb):
            violations.append({
                "type": "track_heading",
                "severity": "error",
                "description": item["description"],
                "items": [{
                    "description": item["description"],
                    "pos": {"x": item["start"][0], "y": item["start"][1]},
                }],
            })
        data["violations"] = violations
        report.write_text(json.dumps(data, indent=2) + "\n")
    except Exception as exc:  # noqa: BLE001 — keep watchdog alive if pcbnew fails
        return {
            "ok": False,
            "violations": len(violations),
            "unconnected": len(unconnected),
            "error": f"track heading check failed: {exc}",
        }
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
    try:
        from skidl_pcb.panel_rules import check_schematic

        panel_findings = check_schematic(schematic)
        if panel_findings:
            sheets = data.setdefault("sheets", [{"path": "/", "violations": []}])
            if not sheets:
                sheets.append({"path": "/", "violations": []})
            for item in panel_findings:
                sheets[0].setdefault("violations", []).append({
                    "type": "panel_edge",
                    "severity": "error",
                    "description": item["description"],
                })
                errors += 1
            report.write_text(json.dumps(data, indent=2) + "\n")
    except Exception as exc:  # noqa: BLE001
        return {
            "errors": errors,
            "warnings": warnings,
            "error": f"panel check failed: {exc}",
        }
    return {"errors": errors, "warnings": warnings, "error": None}


def _view(board: str, path: Path, title: str) -> dict | None:
    if not path.is_file():
        return None
    return {
        "title": title,
        "url": f"/view/{board}/{path.name}",
        "mtime": _mtime(path),
    }


def _views_empty(views: dict | None) -> bool:
    if not views:
        return True
    return not any(views.get(key) for key in ("schematic", "pcb_2d", "pcb_3d"))


def _preferred_view(board: str, folder: Path, stem: str, title: str) -> dict | None:
    """Prefer SVG; fall back to raster only when no SVG exists."""
    for ext in (".svg", ".png", ".jpg", ".jpeg"):
        item = _view(board, folder / f"{stem}{ext}", title)
        if item:
            return item
    return None


def folder_views(name: str, folder: Path) -> dict:
    """Collect views from a folder, preferring SVG over raster for each stem."""
    schematic = []
    if folder.is_dir():
        sheets = sorted(
            folder.glob("schematic-*.svg"),
            key=lambda path: (path.stem != f"schematic-{name}", path.name),
        )
        for svg in sheets:
            title = "Schematic" if svg.stem == f"schematic-{name}" else f"Schematic · {svg.stem.removeprefix('schematic-' + name + '-')}"
            item = _view(name, svg, title)
            if item:
                schematic.append(item)
    pcb_2d = []
    for stem, title in (
        ("pcb-front", "PCB front"),
        ("pcb-back", "PCB back"),
        ("pcb-copper", "PCB copper"),
        ("floorplan", "Floorplan"),
    ):
        item = _preferred_view(name, folder, stem, title)
        if item:
            pcb_2d.append(item)
    pcb_3d = []
    for stem, title in (
        ("pcb-3d-top", "3D top"),
        ("pcb-3d-bottom", "3D bottom"),
        ("pcb-3d-iso", "3D angled"),
    ):
        item = _preferred_view(name, folder, stem, title)
        if item:
            pcb_3d.append(item)
    return {"schematic": schematic, "pcb_2d": pcb_2d, "pcb_3d": pcb_3d}


def saved_views(name: str) -> dict:
    live = WATCH_DIR / name
    if live.is_dir() and not _views_empty(folder_views(name, live)):
        return folder_views(name, live)
    return folder_views(name, PREVIEW_DIR / name)


def _saved_checks(name: str) -> dict:
    drc = _read_json(_report_file(name, "drc.json"))
    erc = _read_json(_report_file(name, "erc.json"))
    violations = None if drc is None else len(drc.get("violations") or [])
    unconnected = None if drc is None else len(drc.get("unconnected_items") or [])
    errors = warnings = None
    if erc is not None:
        errors = warnings = 0
        for sheet in erc.get("sheets") or []:
            for violation in sheet.get("violations") or []:
                if str(violation.get("severity", "")).lower() == "error":
                    errors += 1
                else:
                    warnings += 1
    return {
        "drc_violations": violations,
        "unconnected": unconnected,
        "drc_ok": drc is not None and not violations and not unconnected,
        "drc_error": None if drc is not None else "DRC report missing",
        "erc_errors": errors,
        "erc_warnings": warnings,
        "erc_error": None if erc is not None else "ERC report missing",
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
            "--output", str(sch_dir),
            str(schematic),
        ])
        sheets = sorted(sch_dir.glob("*.svg"), key=lambda path: (path.stem != name, path.name))
        for svg in sheets:
            target = out_dir / f"schematic-{svg.name}"
            try:
                shutil.copyfile(svg, target)
            except OSError:
                continue
            title = "Schematic" if svg.stem == name else f"Schematic · {svg.stem.removeprefix(name + '-')}"
            item = _view(name, target, title)
            if item:
                schematic_views.append(item)

    def export_pcb_svg(filename: str, layers: str, *, mirror: bool = False) -> Path | None:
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
        return target if target.is_file() else None

    pcb_2d = []
    if pcb.is_file():
        plots = (
            ("pcb-front.svg", "PCB front", "F.Cu,F.SilkS,F.Mask,F.Fab,Edge.Cuts", False),
            ("pcb-back.svg", "PCB back", "B.Cu,B.SilkS,B.Mask,B.Fab,Edge.Cuts", True),
            ("pcb-copper.svg", "PCB copper", "F.Cu,B.Cu,Edge.Cuts", False),
        )
        for filename, title, layers, mirror in plots:
            target = export_pcb_svg(filename, layers, mirror=mirror)
            item = _view(name, target, title) if target else None
            if item:
                pcb_2d.append(item)

    plan_path = board_dir / "placement.json"
    if plan_path.is_file():
        try:
            plan = json.loads(plan_path.read_text())
        except (OSError, json.JSONDecodeError):
            plan = {}
        if isinstance(plan, dict) and plan.get("groups"):
            python = "/usr/bin/python3" if Path("/usr/bin/python3").is_file() else "python3"
            exported = _run([python, "-m", "skidl_pcb.place", str(board_dir), "--floorplan"])
            if exported.returncode != 0:
                detail = (exported.stderr or exported.stdout or "floorplan export failed").strip().splitlines()
                _append_event(f"{name}: {detail[-1] if detail else 'floorplan export failed'}")
            source = board_dir / "floorplan.svg"
            if source.is_file():
                target = out_dir / "floorplan.svg"
                try:
                    shutil.copyfile(source, target)
                except OSError:
                    target = source
                item = _view(name, target, "Floorplan")
                if item:
                    pcb_2d.append(item)

    # Views prefer SVG. KiCad's raytraced 3D render is PNG/JPEG only, so top/bottom
    # use SVG plots and the angled view falls back to PNG.
    pcb_3d = []
    if pcb.is_file():
        for filename, title, layers, mirror in (
            ("pcb-3d-top.svg", "3D top", "F.Cu,F.SilkS,F.Mask,F.Fab,Edge.Cuts", False),
            ("pcb-3d-bottom.svg", "3D bottom", "B.Cu,B.SilkS,B.Mask,B.Fab,Edge.Cuts", True),
        ):
            target = export_pcb_svg(filename, layers, mirror=mirror)
            item = _view(name, target, title) if target else None
            if item:
                pcb_3d.append(item)
            # Drop stale PNG siblings so preferred-view logic stays on SVG.
            stale = out_dir / filename.replace(".svg", ".png")
            if item and stale.is_file():
                try:
                    stale.unlink()
                except OSError:
                    pass

        iso = out_dir / "pcb-3d-iso.png"
        command = [
            "kicad-cli", "pcb", "render",
            "--side", "top",
            "--quality", "basic",
            "--background", "opaque",
            "--width", "1200",
            "--height", "800",
            "--perspective",
            "--rotate", "-45,0,35",
            "--output", str(iso),
            str(pcb),
        ]
        _run(command)
        item = _view(name, iso, "3D angled")
        if item:
            pcb_3d.append(item)

    return {"schematic": schematic_views, "pcb_2d": pcb_2d, "pcb_3d": pcb_3d}


def _sync_previews(name: str, out_dir: Path) -> None:
    """Copy live exports into previews/ so IDE-opened SVGs match the board."""
    if STATE_BASE != ROOT or not directory_writable(PREVIEW_DIR):
        return
    dest = PREVIEW_DIR / name
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    for src in out_dir.glob("schematic-*.svg"):
        try:
            shutil.copyfile(src, dest / src.name)
        except OSError:
            continue
    primary = dest / f"schematic-{name}.svg"
    if primary.is_file():
        try:
            shutil.copyfile(primary, dest / f"{name}.svg")
        except OSError:
            pass
    for filename in (
        "pcb-front.svg",
        "pcb-back.svg",
        "pcb-copper.svg",
        "floorplan.svg",
        "pcb-3d-top.svg",
        "pcb-3d-bottom.svg",
        "pcb-3d-iso.png",
        "drc.json",
        "erc.json",
    ):
        src = out_dir / filename
        if not src.is_file():
            continue
        try:
            shutil.copyfile(src, dest / filename)
        except OSError:
            continue
    # Prefer SVG in previews/: remove superseded PNG top/bottom renders.
    for stem in ("pcb-3d-top", "pcb-3d-bottom"):
        if (dest / f"{stem}.svg").is_file():
            stale = dest / f"{stem}.png"
            if stale.is_file():
                try:
                    stale.unlink()
                except OSError:
                    pass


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
        if changed and (pcb.is_file() or schematic.is_file()):
            out_dir.mkdir(parents=True, exist_ok=True)
            if pcb.is_file():
                drc = _run_drc(pcb, out_dir / "drc.json")
            else:
                drc = {
                    "ok": False,
                    "violations": None,
                    "unconnected": None,
                    "error": "PCB missing",
                }
            erc = _run_erc(schematic, out_dir / "erc.json") if schematic.is_file() else {
                "errors": None, "warnings": None, "error": "schematic missing",
            }
            views = _export_views(board_dir, out_dir)
            _sync_previews(name, out_dir)
            if _views_empty(views):
                views = saved_views(name)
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
        elif not pcb.is_file() and not schematic.is_file():
            checks = _saved_checks(name)
            views = saved_views(name)
            current.update({
                **checks,
                "views": views,
                "checked_at": _now(),
            })
            if previous != fingerprint:
                if _views_empty(views):
                    _append_event(f"{name}: board files are missing")
                else:
                    _append_event(f"{name}: showing saved board views")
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
    try:
        check_boards(force=True)
    except Exception as exc:
        try:
            _append_event(f"watchdog check failed: {exc}")
        except OSError:
            pass
    while True:
        time.sleep(POLL_SECONDS)
        try:
            check_boards()
        except Exception as exc:  # Keep the GUI alive if one check fails.
            _append_event(f"watchdog check failed: {exc}")


def main() -> None:
    from skidl_pcb.app import serve

    serve()


if __name__ == "__main__":
    main()
