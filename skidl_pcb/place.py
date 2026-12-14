"""Apply a board's placement.json and draw its outline."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path


def _mm(value: float) -> int:
    import pcbnew

    return pcbnew.FromMM(value)


def apply_placement(board_dir: Path) -> Path:
    import pcbnew
    from skidl_pcb.functional_groups import apply_functional_groups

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
        if "reference_at" in spec:
            fp.Reference().SetPosition(pcbnew.VECTOR2I(*map(_mm, spec["reference_at"])))

    outline = plan["outline"]
    _replace_outline(board, outline)
    _replace_mounting_holes(board, outline)
    apply_functional_groups(board, plan.get("groups"), plan["parts"], plan.get("grid"))
    board.Save(str(pcb_path))
    return pcb_path


def _replace_outline(board, outline: dict) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.Edge_Cuts:
            board.Delete(drawing)

    x = float(outline["x"])
    y = float(outline["y"])
    w = float(outline["width"])
    h = float(outline["height"])
    radius = float(outline.get("corner_radius", 0) or 0)
    if radius < 0:
        raise SystemExit("outline.corner_radius cannot be negative")
    if radius and radius * 2 >= min(w, h):
        raise SystemExit("outline.corner_radius must be less than half the shorter side")

    if radius == 0:
        corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        for start, end in zip(corners, corners[1:]):
            _add_segment(board, start, end)
        return

    inset = radius * (1 - 2**-0.5)
    arcs = (
        ((x, y + radius), (x + inset, y + inset), (x + radius, y)),
        ((x + w - radius, y), (x + w - inset, y + inset), (x + w, y + radius)),
        ((x + w, y + h - radius), (x + w - inset, y + h - inset), (x + w - radius, y + h)),
        ((x + radius, y + h), (x + inset, y + h - inset), (x, y + h - radius)),
    )
    straights = (
        ((x + radius, y), (x + w - radius, y)),
        ((x + w, y + radius), (x + w, y + h - radius)),
        ((x + w - radius, y + h), (x + radius, y + h)),
        ((x, y + h - radius), (x, y + radius)),
    )
    for start, end in straights:
        _add_segment(board, start, end)
    for start, mid, end in arcs:
        _add_arc(board, start, mid, end)


def _add_segment(board, start, end) -> None:
    import pcbnew

    segment = pcbnew.PCB_SHAPE(board)
    segment.SetShape(pcbnew.SHAPE_T_SEGMENT)
    segment.SetLayer(pcbnew.Edge_Cuts)
    segment.SetStart(pcbnew.VECTOR2I(_mm(start[0]), _mm(start[1])))
    segment.SetEnd(pcbnew.VECTOR2I(_mm(end[0]), _mm(end[1])))
    segment.SetWidth(_mm(0.1))
    board.Add(segment)


def _add_arc(board, start, mid, end) -> None:
    import pcbnew

    arc = pcbnew.PCB_SHAPE(board)
    arc.SetShape(pcbnew.SHAPE_T_ARC)
    arc.SetLayer(pcbnew.Edge_Cuts)
    arc.SetArcGeometry(
        pcbnew.VECTOR2I(_mm(start[0]), _mm(start[1])),
        pcbnew.VECTOR2I(_mm(mid[0]), _mm(mid[1])),
        pcbnew.VECTOR2I(_mm(end[0]), _mm(end[1])),
    )
    arc.SetWidth(_mm(0.1))
    board.Add(arc)


def _replace_mounting_holes(board, outline: dict) -> None:
    import pcbnew

    for footprint in list(board.GetFootprints()):
        if footprint.GetReference().startswith("MH"):
            board.Delete(footprint)

    holes = outline.get("mounting_holes") or []
    library = "/usr/share/kicad/footprints/MountingHole.pretty"
    names = {2.2: "MountingHole_2.2mm_M2", 3.2: "MountingHole_3.2mm_M3"}
    for index, hole in enumerate(holes, start=1):
        drill = float(hole.get("drill", 3.2))
        name = names.get(drill)
        if name is None:
            raise SystemExit(f"Unsupported mounting-hole drill {drill}")
        footprint = pcbnew.FootprintLoad(library, name)
        if footprint is None:
            raise SystemExit(f"Missing mounting-hole footprint {name}")
        footprint.SetReference(f"MH{index}")
        footprint.Reference().SetVisible(False)
        footprint.Value().SetVisible(False)
        footprint.SetPosition(pcbnew.VECTOR2I(_mm(hole["x"]), _mm(hole["y"])))
        board.Add(footprint)


def export_floorplan(board_dir: Path) -> Path:
    """Plot only mechanical features and functional regions; never load the real PCB."""
    import pcbnew
    from skidl_pcb.functional_groups import apply_functional_groups, draw_floorplan_grid

    plan = json.loads((board_dir / "placement.json").read_text())
    if not plan.get("groups"):
        raise ValueError("Floorplanning needs named groups in placement.json")
    sketch = pcbnew.BOARD()
    _replace_outline(sketch, plan["outline"])
    _replace_mounting_holes(sketch, plan["outline"])
    # One divider per row and column. The printed table uses the same single lines.
    apply_functional_groups(sketch, plan["groups"], parts=None, grid=plan.get("grid"), frames=False)
    draw_floorplan_grid(sketch, plan["outline"], plan.get("grid"), plan["groups"])
    target = board_dir / "floorplan.svg"
    with tempfile.TemporaryDirectory(dir=board_dir) as work:
        pcb = Path(work) / "floorplan.kicad_pcb"
        svg = pcb.with_suffix(".svg")
        pcbnew.SaveBoard(str(pcb), sketch)
        subprocess.run(["kicad-cli", "pcb", "export", "svg", "--mode-single", "--fit-page-to-board",
                        "--exclude-drawing-sheet", "--black-and-white",
                        "--layers", "F.SilkS,F.Mask,Edge.Cuts,Dwgs.User",
                        "-o", str(svg), str(pcb)], check=True)
        svg.replace(target)
    return target


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Place a generated board from placement.json.")
    parser.add_argument("board", help="Board directory, for example boards/smoke")
    parser.add_argument("--floorplan", action="store_true", help="Preview the functional zones without placing parts")
    args = parser.parse_args(argv)
    board_dir = Path(args.board).resolve()
    if args.floorplan:
        print(f"Floorplan: {export_floorplan(board_dir)}")
        return
    pcb_path = apply_placement(board_dir)
    print(f"Placed {board_dir.name}: {pcb_path}")


if __name__ == "__main__":
    main()
