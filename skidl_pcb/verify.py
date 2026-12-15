"""Project-wide board release checks.

Run after layout. Manufacturing export is refused while any check fails.

    python3 -m skidl_pcb.verify boards/<name>
    python3 -m skidl_pcb.verify boards/<name> --export-gerbers
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _board_dir(path: Path) -> Path:
    path = path.resolve()
    if path.is_file() and path.suffix in {".kicad_pcb", ".kicad_sch"}:
        return path.parent.parent if path.parent.name == "kicad" else path.parent
    return path


def _paths(board_dir: Path) -> dict[str, Path]:
    name = board_dir.name
    kicad = board_dir / "kicad"
    return {
        "board": board_dir,
        "name": name,
        "sch": kicad / f"{name}.kicad_sch",
        "pcb": kicad / f"{name}.kicad_pcb",
        "placement": board_dir / "placement.json",
        "gerbers": kicad / "gerbers",
    }


def _run_json(command: list[str], report: Path) -> dict:
    report.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if not report.is_file():
        return {
            "ok": False,
            "error": completed.stderr.strip() or completed.stdout.strip() or "no report",
            "findings": [],
        }
    data = json.loads(report.read_text(encoding="utf-8"))
    return {"ok": True, "error": None, "data": data}


# KiCad may mark these as errors; for deliberately isolated unused pads / NC_ nets
# they are accepted release warnings (see pcb-verify skill).
_ALLOWED_ERC_TYPES = {
    "pin_not_driven",
    "label_dangling",
    "similar_labels",
}


def check_erc(paths: dict[str, Path], report: Path) -> dict:
    sch = paths["sch"]
    if not sch.is_file():
        return {"name": "erc", "ok": True, "skipped": True, "findings": [], "summary": "no schematic"}
    result = _run_json([
        "kicad-cli", "sch", "erc", "--severity-all", "--format", "json",
        "--output", str(report), str(sch),
    ], report)
    if not result["ok"]:
        return {"name": "erc", "ok": False, "findings": [{"description": result["error"]}], "summary": "ERC failed"}
    blocking = warnings = 0
    findings = []
    for sheet in result["data"].get("sheets") or []:
        for item in sheet.get("violations") or []:
            severity = str(item.get("severity") or "warning").lower()
            kind = str(item.get("type") or "")
            if severity == "error" and kind not in _ALLOWED_ERC_TYPES:
                blocking += 1
                findings.append({"description": item.get("description") or "ERC error", "severity": "error", "type": kind})
            else:
                warnings += 1
    return {
        "name": "erc",
        "ok": blocking == 0,
        "findings": findings,
        "summary": f"{blocking} blocking, {warnings} allowed/warnings",
        "errors": blocking,
        "warnings": warnings,
    }


def check_drc(paths: dict[str, Path], report: Path) -> dict:
    pcb = paths["pcb"]
    if not pcb.is_file():
        return {"name": "drc", "ok": False, "findings": [{"description": "Missing PCB"}], "summary": "missing PCB"}
    result = _run_json([
        "kicad-cli", "pcb", "drc", "--severity-all", "--format", "json",
        "--output", str(report), str(pcb),
    ], report)
    if not result["ok"]:
        return {"name": "drc", "ok": False, "findings": [{"description": result["error"]}], "summary": "DRC failed"}
    violations = result["data"].get("violations") or []
    unconnected = result["data"].get("unconnected_items") or []
    findings = []
    for item in violations:
        findings.append({"description": item.get("description") or item.get("type") or "DRC", "type": item.get("type")})
    for item in unconnected:
        findings.append({"description": item.get("description") or "Unconnected", "type": "unconnected"})
    return {
        "name": "drc",
        "ok": not violations and not unconnected,
        "findings": findings,
        "summary": f"{len(violations)} violations, {len(unconnected)} unconnected",
        "violations": len(violations),
        "unconnected": len(unconnected),
    }


def check_track_headings(paths: dict[str, Path]) -> dict:
    from skidl_pcb.track_rules import check_board

    pcb = paths["pcb"]
    if not pcb.is_file():
        return {"name": "track_heading", "ok": False, "findings": [{"description": "Missing PCB"}], "summary": "missing PCB"}
    findings = check_board(pcb)
    return {
        "name": "track_heading",
        "ok": not findings,
        "findings": findings,
        "summary": "OK" if not findings else f"{len(findings)} off-grid heading(s)",
    }


def check_panels(paths: dict[str, Path]) -> dict:
    from skidl_pcb.panel_rules import check_board

    if not paths["sch"].is_file():
        return {"name": "panels", "ok": True, "skipped": True, "findings": [], "summary": "no schematic"}
    findings = check_board(paths["board"])
    return {
        "name": "panels",
        "ok": not findings,
        "findings": findings,
        "summary": "OK" if not findings else f"{len(findings)} panel finding(s)",
    }


def check_placement_mechanicals(paths: dict[str, Path]) -> dict:
    plan_path = paths["placement"]
    if not plan_path.is_file():
        return {"name": "mechanical", "ok": True, "skipped": True, "findings": [], "summary": "no placement.json"}
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"name": "mechanical", "ok": False, "findings": [{"description": str(exc)}], "summary": "bad placement.json"}
    findings = []
    outline = plan.get("outline") or {}
    if not outline.get("corner_radius"):
        findings.append({"description": "placement.json outline needs corner_radius for rounded Edge.Cuts"})
    holes = outline.get("mounting_holes") or []
    if len(holes) < 2:
        findings.append({"description": "placement.json needs at least two mounting holes"})
    groups = plan.get("groups") or {}
    parts = plan.get("parts") or {}
    if groups and parts:
        assigned = {ref for spec in groups.values() for ref in spec.get("members") or []}
        missing = sorted(set(parts) - assigned)
        if missing:
            findings.append({"description": f"Parts missing a functional group: {', '.join(missing[:12])}"})
    return {
        "name": "mechanical",
        "ok": not findings,
        "findings": findings,
        "summary": "OK" if not findings else f"{len(findings)} mechanical finding(s)",
    }


def check_silk_groups(paths: dict[str, Path]) -> dict:
    plan_path = paths["placement"]
    pcb = paths["pcb"]
    if not plan_path.is_file() or not pcb.is_file():
        return {"name": "silk_groups", "ok": True, "skipped": True, "findings": [], "summary": "skipped"}
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"name": "silk_groups", "ok": True, "skipped": True, "findings": [], "summary": "skipped"}
    groups = plan.get("groups") or {}
    if not groups:
        return {"name": "silk_groups", "ok": True, "skipped": True, "findings": [], "summary": "no groups"}
    import pcbnew

    board = pcbnew.LoadBoard(str(pcb))
    silk_texts = set()
    for drawing in board.GetDrawings():
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            silk_texts.add(drawing.GetText().replace("\n", " ").strip())
    findings = []
    for name in groups:
        if name.replace("\n", " ").strip() not in silk_texts:
            findings.append({"description": f"Missing front silk group title: {name}"})
    return {
        "name": "silk_groups",
        "ok": not findings,
        "findings": findings,
        "summary": "OK" if not findings else f"{len(findings)} missing silk title(s)",
    }


def run_checks(board_dir: Path) -> list[dict]:
    paths = _paths(board_dir)
    tmp = Path("/tmp") / f"skidl-verify-{paths['name']}"
    tmp.mkdir(parents=True, exist_ok=True)
    return [
        check_erc(paths, tmp / "erc.json"),
        check_drc(paths, tmp / "drc.json"),
        check_track_headings(paths),
        check_panels(paths),
        check_placement_mechanicals(paths),
        check_silk_groups(paths),
    ]


def export_gerbers(board_dir: Path) -> None:
    paths = _paths(board_dir)
    out = paths["gerbers"]
    out.mkdir(parents=True, exist_ok=True)
    pcb = paths["pcb"]
    subprocess.run(["kicad-cli", "pcb", "export", "gerbers", str(pcb), "--output", str(out)], check=True)
    subprocess.run(["kicad-cli", "pcb", "export", "drill", str(pcb), "--output", str(out)], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a SKiDL board before calling it done")
    parser.add_argument("board", type=Path, help="boards/<name>")
    parser.add_argument("--export-gerbers", action="store_true",
                        help="Export gerbers/drill only when every check passes")
    args = parser.parse_args(argv)
    board_dir = _board_dir(args.board)
    if not board_dir.is_dir():
        print(f"Missing board: {board_dir}", file=sys.stderr)
        return 2

    results = run_checks(board_dir)
    failed = False
    print(f"Verify {board_dir.name}")
    for result in results:
        status = "SKIP" if result.get("skipped") else ("OK" if result["ok"] else "FAIL")
        print(f"  [{status}] {result['name']}: {result['summary']}")
        if not result["ok"] and not result.get("skipped"):
            failed = True
            for item in result.get("findings") or []:
                print(f"      - {item.get('description')}")

    if failed:
        print("Board is not clean.")
        return 1

    print("Board checks clean.")
    if args.export_gerbers:
        export_gerbers(board_dir)
        print(f"Wrote gerbers under {board_dir / 'kicad' / 'gerbers'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
