"""Apply a board's placement.json and draw its outline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _mm(value: float) -> int:
    import pcbnew

    return pcbnew.FromMM(value)


def apply_placement(board_dir: Path) -> Path:
    import pcbnew

    placement_path = board_dir / "placement.json"
    pcb_path = board_dir / "kicad" / f"{board_dir.name}.kicad_pcb"
    if not placement_path.is_file():
        raise SystemExit(f"No placement.json in {board_dir}")
    if not pcb_path.is_file():
        raise SystemExit(f"No PCB at {pcb_path}. Generate the board first.")

    plan = json.loads(placement_path.read_text())
    board = pcbnew.LoadBoard(str(pcb_path))

    rules = plan.get("rules", {})
    settings = board.GetDesignSettings()
    if "clearance" in rules and hasattr(settings, "m_MinClearance"):
        settings.m_MinClearance = _mm(rules["clearance"])
    if "track_width" in rules and hasattr(settings, "m_TrackMinWidth"):
        settings.m_TrackMinWidth = _mm(min(rules["track_width"], rules.get("clearance", rules["track_width"])))

    footprints = {fp.GetReference(): fp for fp in board.GetFootprints()}
    for ref, spec in plan["parts"].items():
        fp = footprints.get(ref)
        if fp is None:
            raise SystemExit(f"Placement refers to missing footprint {ref}")
        fp.SetPosition(pcbnew.VECTOR2I(_mm(spec["x"]), _mm(spec["y"])))
        fp.SetOrientationDegrees(float(spec.get("rotation", 0)))

    outline = plan["outline"]
    _replace_outline(board, outline)
    board.Save(str(pcb_path))
    return pcb_path


def _replace_outline(board, outline: dict) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.Edge_Cuts:
            board.Delete(drawing)

    x = outline["x"]
    y = outline["y"]
    w = outline["width"]
    h = outline["height"]
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    for (x1, y1), (x2, y2) in zip(corners, corners[1:]):
        segment = pcbnew.PCB_SHAPE(board)
        segment.SetShape(pcbnew.SHAPE_T_SEGMENT)
        segment.SetLayer(pcbnew.Edge_Cuts)
        segment.SetStart(pcbnew.VECTOR2I(_mm(x1), _mm(y1)))
        segment.SetEnd(pcbnew.VECTOR2I(_mm(x2), _mm(y2)))
        segment.SetWidth(_mm(0.1))
        board.Add(segment)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Place a generated board from placement.json.")
    parser.add_argument("board", help="Board directory, for example boards/smoke")
    args = parser.parse_args(argv)
    board_dir = Path(args.board).resolve()
    pcb_path = apply_placement(board_dir)
    print(f"Placed {board_dir.name}: {pcb_path}")


if __name__ == "__main__":
    main()
