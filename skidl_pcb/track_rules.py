"""Check that copper tracks use 0/45/90° headings.

KiCad DRC already rejects acute joints (inside angle < 90°). This check
catches free-angle stubs that still pass that rule — every segment must sit
on a 45° heading grid.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path


def _heading_deg(start, end) -> float:
    return math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])) % 180


def _off_grid(angle_deg: float, tol_deg: float = 0.5) -> bool:
    return min(min(abs(angle_deg - snap), abs(angle_deg - snap - 180), abs(angle_deg - snap + 180))
               for snap in (0.0, 45.0, 90.0, 135.0)) > tol_deg


def find_off_heading_tracks(board, tol_deg: float = 0.5) -> list[dict]:
    import pcbnew

    findings = []
    for track in board.GetTracks():
        if isinstance(track, pcbnew.PCB_VIA) or not isinstance(track, pcbnew.PCB_TRACK):
            continue
        start = (pcbnew.ToMM(track.GetStart().x), pcbnew.ToMM(track.GetStart().y))
        end = (pcbnew.ToMM(track.GetEnd().x), pcbnew.ToMM(track.GetEnd().y))
        if start == end:
            continue
        angle = _heading_deg(start, end)
        if not _off_grid(angle, tol_deg):
            continue
        findings.append({
            "type": "track_heading",
            "net": track.GetNetname(),
            "layer": board.GetLayerName(track.GetLayer()),
            "start": (round(start[0], 3), round(start[1], 3)),
            "end": (round(end[0], 3), round(end[1], 3)),
            "angle_deg": round(angle, 2),
            "length_mm": round(pcbnew.ToMM(track.GetLength()), 3),
            "description": (
                f"Track [{track.GetNetname()}] on {board.GetLayerName(track.GetLayer())} "
                f"heading {angle:.1f}° (need 0/45/90/135°)"
            ),
        })
    return findings


def check_board(pcb_path: Path, tol_deg: float = 0.5) -> list[dict]:
    import pcbnew

    board = pcbnew.LoadBoard(str(pcb_path))
    return find_off_heading_tracks(board, tol_deg)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Require 0/45/90° track headings")
    parser.add_argument("board", type=Path, help="boards/<name> or a .kicad_pcb path")
    parser.add_argument("--tol", type=float, default=0.5, help="Degrees of allowed snap error")
    args = parser.parse_args(argv)
    board = args.board
    pcb = board if board.suffix == ".kicad_pcb" else board / "kicad" / f"{board.name}.kicad_pcb"
    if not pcb.is_file():
        print(f"Missing PCB: {pcb}", file=sys.stderr)
        return 2
    findings = check_board(pcb, args.tol)
    if not findings:
        print(f"Track headings OK: {pcb}")
        return 0
    print(f"{len(findings)} off-grid track heading(s) in {pcb}:")
    for item in findings:
        print(f"  {item['description']}  {item['start']} -> {item['end']}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
