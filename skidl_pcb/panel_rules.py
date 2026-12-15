"""Check that schematic functional panels have visible shared boundary lines.

Boards that use layout_schematic() write boards/<name>/panels.json with the
expected edges. Other boards are skipped unless the sheet already has panel
titles and coloured rules (then a lighter heuristic applies).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _board_paths(board: Path) -> tuple[Path, Path, Path]:
    if board.suffix == ".kicad_sch":
        sch = board
        board_dir = board.parent.parent if board.parent.name == "kicad" else board.parent
    else:
        board_dir = board
        sch = board_dir / "kicad" / f"{board_dir.name}.kicad_sch"
    return board_dir, sch, board_dir / "panels.json"


def _parse_coloured_polylines(sch_text: str) -> list[tuple[float, float, float, float]]:
    """Return top-level coloured panel polylines as (x1,y1,x2,y2) in mm."""
    lines = []
    # Top-level polylines are indented with two spaces.
    pattern = re.compile(
        r"^  \(polyline\n"
        r"    \(pts\n"
        r"      \(xy ([0-9.]+) ([0-9.]+)\)\n"
        r"      \(xy ([0-9.]+) ([0-9.]+)\)\)\n"
        r"    \(stroke\n"
        r"      \(width [0-9.]+\)\n"
        r"      \(type default\)\n"
        r"      \(color [0-9 ]+\)\)",
        re.MULTILINE,
    )
    for match in pattern.finditer(sch_text):
        x1, y1, x2, y2 = map(float, match.groups())
        lines.append((x1, y1, x2, y2))
    return lines


def _parse_bold_titles(sch_text: str) -> list[str]:
    titles = []
    pattern = re.compile(
        r'^  \(text "([^"]+)"\n'
        r"    \(at [0-9. -]+\)\n"
        r"    \(effects\n"
        r"      \(font\n"
        r"        \(size [0-9.]+ [0-9.]+\)\n"
        r"        \(bold yes\)\)",
        re.MULTILINE,
    )
    for match in pattern.finditer(sch_text):
        text = match.group(1).strip()
        # Panel headings are short; skip the long sheet banner.
        if 1 <= len(text) <= 24 and "\n" not in text:
            titles.append(text)
    return titles


def _unique_axes(segments: list[tuple[float, float, float, float]], *, vertical: bool, min_len: float = 8.0):
    values = []
    for x1, y1, x2, y2 in segments:
        if vertical:
            if abs(x1 - x2) > 0.05:
                continue
            if abs(y2 - y1) < min_len:
                continue
            values.append(round(x1, 2))
        else:
            if abs(y1 - y2) > 0.05:
                continue
            if abs(x2 - x1) < min_len:
                continue
            values.append(round(y1, 2))
    return sorted(set(values))


def _coverage_findings(expected: dict, drawn: list[tuple[float, float, float, float]]) -> list[dict]:
    findings = []
    tol = 0.6  # mm — KiCad grid conversion can nudge slightly

    def has_vertical(x, y0, y1):
        lo, hi = min(y0, y1), max(y0, y1)
        for x1, y_a, x2, y_b in drawn:
            if abs(x1 - x2) > 0.05:
                continue
            if abs(x1 - x) > tol:
                continue
            seg_lo, seg_hi = min(y_a, y_b), max(y_a, y_b)
            if seg_lo <= lo + tol and seg_hi >= hi - tol:
                return True
            # Allow a broken edge if the union of segments covers most of the span.
        covered = 0.0
        for x1, y_a, x2, y_b in drawn:
            if abs(x1 - x2) > 0.05 or abs(x1 - x) > tol:
                continue
            seg_lo, seg_hi = min(y_a, y_b), max(y_a, y_b)
            overlap = max(0.0, min(hi, seg_hi) - max(lo, seg_lo))
            covered += overlap
        return covered >= (hi - lo) * 0.7

    def has_horizontal(y, x0, x1):
        lo, hi = min(x0, x1), max(x0, x1)
        covered = 0.0
        for x_a, y1, x_b, y2 in drawn:
            if abs(y1 - y2) > 0.05 or abs(y1 - y) > tol:
                continue
            seg_lo, seg_hi = min(x_a, x_b), max(x_a, x_b)
            covered += max(0.0, min(hi, seg_hi) - max(lo, seg_lo))
        return covered >= (hi - lo) * 0.7

    for edge in expected.get("vertical") or []:
        x, y0, y1 = edge["x"], edge["y0"], edge["y1"]
        if not has_vertical(x, y0, y1):
            findings.append({
                "type": "panel_edge",
                "description": (
                    f"Missing schematic panel vertical at x={x:.2f} mm "
                    f"(y {y0:.2f}–{y1:.2f}); check s.panel left_ports/right_ports"
                ),
            })
    for edge in expected.get("horizontal") or []:
        y, x0, x1 = edge["y"], edge["x0"], edge["x1"]
        if not has_horizontal(y, x0, x1):
            findings.append({
                "type": "panel_edge",
                "description": (
                    f"Missing schematic panel horizontal at y={y:.2f} mm "
                    f"(x {x0:.2f}–{x1:.2f})"
                ),
            })
    return findings


def _heuristic_findings(titles: list[str], drawn: list[tuple[float, float, float, float]]) -> list[dict]:
    findings = []
    if len(titles) < 2 and not drawn:
        return findings
    if len(titles) >= 2 and not drawn:
        findings.append({
            "type": "panel_edge",
            "description": (
                f"Schematic has {len(titles)} panel titles ({', '.join(titles[:6])}"
                f"{'…' if len(titles) > 6 else ''}) but no coloured panel rules"
            ),
        })
        return findings
    verticals = _unique_axes(drawn, vertical=True)
    horizontals = _unique_axes(drawn, vertical=False)
    if len(verticals) < 2:
        findings.append({
            "type": "panel_edge",
            "description": "Schematic panel rules need at least left and right vertical edges",
        })
    if len(horizontals) < 2:
        findings.append({
            "type": "panel_edge",
            "description": "Schematic panel rules need at least top and bottom horizontal edges",
        })
    if len(titles) >= 4 and len(verticals) < 3:
        findings.append({
            "type": "panel_edge",
            "description": (
                f"{len(titles)} panel titles but only {len(verticals)} vertical rule column(s); "
                "internal separators are probably missing (bad panel ports)"
            ),
        })
    return findings


def check_schematic(sch_path: Path, panels_json: Path | None = None) -> list[dict]:
    if not sch_path.is_file():
        return [{"type": "panel_edge", "description": f"Missing schematic: {sch_path}"}]
    text = sch_path.read_text(encoding="utf-8")
    drawn = _parse_coloured_polylines(text)
    titles = _parse_bold_titles(text)
    meta_path = panels_json
    if meta_path is None:
        board_dir = sch_path.parent.parent if sch_path.parent.name == "kicad" else sch_path.parent
        meta_path = board_dir / "panels.json"
    if meta_path.is_file():
        try:
            expected = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return [{"type": "panel_edge", "description": f"Unreadable panels.json: {exc}"}]
        if expected.get("panels"):
            return _coverage_findings(expected, drawn)
    return _heuristic_findings(titles, drawn)


def check_board(board: Path) -> list[dict]:
    _board_dir, sch, panels = _board_paths(board)
    if not sch.is_file():
        return []
    return check_schematic(sch, panels)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Require visible schematic panel section lines")
    parser.add_argument("board", type=Path, help="boards/<name> or a .kicad_sch path")
    args = parser.parse_args(argv)
    findings = check_board(args.board)
    if not findings:
        print(f"Schematic panels OK: {args.board}")
        return 0
    print(f"{len(findings)} schematic panel finding(s):")
    for item in findings:
        print(f"  {item['description']}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
