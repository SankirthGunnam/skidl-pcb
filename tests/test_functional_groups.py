import json
import sys
from xml.etree import ElementTree

import pytest


@pytest.fixture
def placement(monkeypatch):
    # KiCad's native bindings are supplied by the system Python, not pip.
    monkeypatch.setattr(sys, "path", [*sys.path, "/usr/lib/python3/dist-packages"])
    import pcbnew as k
    from skidl_pcb.functional_groups import apply_functional_groups
    from skidl_pcb.place import _replace_outline

    board = k.BOARD()
    _replace_outline(board, {"x": 0, "y": 0, "width": 40, "height": 20})
    for ref, x in (("U1", 10), ("J1", 30)):
        fp = k.FOOTPRINT(board)
        fp.SetReference(ref)
        pad = k.PAD(fp)
        pad.SetSize(k.VECTOR2I(2_000_000, 2_000_000))
        fp.Add(pad)
        fp.SetPosition(k.VECTOR2I(k.FromMM(x), k.FromMM(10)))
        board.Add(fp)
    groups = {
        "POWER": {"members": ["U1"], "label_at": [10, 4], "boundary": [[1, 1], [19, 1], [19, 19], [1, 19]]},
        "USB": {"members": ["J1"], "label_at": [30, 4], "boundary": [[21, 1], [39, 1], [39, 19], [21, 19]]},
    }
    return k, board, groups, lambda g: apply_functional_groups(board, g, {"U1", "J1"})


def test_legends_survive_round_trip_and_can_be_replaced(placement, tmp_path):
    k, board, groups, apply = placement
    note = k.PCB_TEXT(board)
    note.SetText("REV A")
    note.SetLayer(k.F_SilkS)
    board.Add(note)
    apply(groups)
    apply(groups)
    path = str(tmp_path / "example.kicad_pcb")
    k.SaveBoard(path, board)
    saved = k.LoadBoard(path)
    assert len(list(saved.Groups())) == 2
    for legend in saved.Groups():
        items = list(legend.GetItems())
        assert len(items) == 2 and all(i.GetLayer() == k.F_SilkS for i in items)
        border = next(i for i in saved.GetDrawings() if i.GetClass() == "PCB_SHAPE"
                      and i.GetParentGroup() == legend)
        assert border.GetShape() == k.SHAPE_T_POLY and not border.IsFilled()
        title = next(i for i in saved.GetDrawings() if i.GetClass() == "PCB_TEXT"
                     and i.GetParentGroup() == legend)
        assert title.GetText() == legend.GetName().split(":")[-1]
    apply(None)
    assert not list(board.Groups())
    assert [i.GetText() for i in board.GetDrawings() if i.GetLayer() == k.F_SilkS] == ["REV A"]


def test_floorplan_before_component_coordinates_or_pcb(placement, tmp_path):
    from skidl_pcb.place import export_floorplan

    _, _, groups, _ = placement
    (tmp_path / "placement.json").write_text(json.dumps({
        "outline": {"x": 0, "y": 0, "width": 40, "height": 20}, "groups": groups,
    }))
    svg = export_floorplan(tmp_path)
    assert ElementTree.parse(svg).getroot().tag.endswith("}svg")
    assert set(p.name for p in tmp_path.iterdir()) == {"placement.json", "floorplan.svg"}


def test_floorplan_grid_labels_stay_off_the_board(placement, tmp_path):
    from skidl_pcb.functional_groups import apply_functional_groups, draw_floorplan_grid
    from skidl_pcb.place import export_floorplan

    k, board, groups, _ = placement
    grid = {"columns": [1, 20, 39], "rows": [1, 12, 19], "gutter": 0.6}
    for col, group in enumerate(groups.values(), 1):
        del group["boundary"]
        group["cell"] = [1, col]
    outline = {"x": 0, "y": 0, "width": 40, "height": 20}
    apply_functional_groups(board, groups, {"U1", "J1"}, grid)
    assert not any(item.GetLayer() == k.Dwgs_User for item in board.GetDrawings())
    draw_floorplan_grid(board, outline, grid, groups)
    marks = [item.GetText() for item in board.GetDrawings()
             if item.GetClass() == "PCB_TEXT" and item.GetLayer() == k.Dwgs_User]
    assert {"C1", "C2", "R1", "R1 C1", "R1 C2"} <= set(marks)
    dividers = [item for item in board.GetDrawings()
                if item.GetClass() == "PCB_SHAPE" and item.GetLayer() == k.Dwgs_User]
    assert len(dividers) == len(grid["columns"]) + len(grid["rows"]) - 4
    vertical = sorted({round(k.ToMM(item.GetStart().x), 3) for item in dividers
                       if item.GetStart().x == item.GetEnd().x})
    horizontal = sorted({round(k.ToMM(item.GetStart().y), 3) for item in dividers
                         if item.GetStart().y == item.GetEnd().y})
    assert vertical == grid["columns"][1:-1]
    assert horizontal == grid["rows"][1:-1]
    assert not any(item.GetText() in {"C1", "C2", "R1"} for item in board.GetDrawings()
                   if item.GetClass() == "PCB_TEXT" and item.GetLayer() == k.F_SilkS)

    (tmp_path / "placement.json").write_text(json.dumps({
        "outline": outline, "grid": grid, "groups": groups,
    }))
    svg = export_floorplan(tmp_path)
    assert ElementTree.parse(svg).getroot().tag.endswith("}svg")
    assert svg.stat().st_size > 1000


def test_grid_cells_and_merged_rows(placement):
    from skidl_pcb.functional_groups import _cell_boundary, apply_functional_groups

    k, board, groups, _ = placement
    grid = {"columns": [1, 20, 39], "rows": [1, 12, 19], "gutter": 0.6}
    for col, group in enumerate(groups.values(), 1):
        del group["boundary"]
        group["cell"] = [1, col, 2, 1]
    apply_functional_groups(board, groups, {"U1", "J1"}, grid)
    assert _cell_boundary(grid, [1, 2, 2, 1]) == [(20.3, 1.3), (38.7, 1.3), (38.7, 18.7), (20.3, 18.7)]
    silk = [d for d in board.GetDrawings() if d.GetLayer() == k.F_SilkS]
    borders = [d for d in silk if d.GetClass() == "PCB_SHAPE"]
    assert len([d for d in silk if d.GetClass() == "PCB_TEXT"]) == 2
    assert all(d.GetShape() == k.SHAPE_T_SEGMENT for d in borders)
    vertical = sorted({round(k.ToMM(d.GetStart().x), 3) for d in borders if d.GetStart().x == d.GetEnd().x})
    horizontal = sorted({round(k.ToMM(d.GetStart().y), 3) for d in borders if d.GetStart().y == d.GetEnd().y})
    assert vertical == grid["columns"]
    # Both groups span the two rows, so the shared row line is not a functional boundary.
    assert horizontal == [grid["rows"][0], grid["rows"][-1]]
    assert len(borders) == len(vertical) + len(horizontal)
    with pytest.raises(ValueError, match="span"):
        _cell_boundary(grid, [2, 1, 2, 2])


@pytest.mark.parametrize(("change", "error"), [
    (lambda g: g.pop("USB"), "Missing functional group for J1"),
    (lambda g: g["USB"]["members"].append("U1"), "repeated member U1"),
    (lambda g: g["POWER"].update(members=["J1"]), "does not enclose J1"),
    (lambda g: g["USB"].update(boundary=g["POWER"]["boundary"]), "overlaps"),
    (lambda g: g["USB"].update(label_at=[30, 10]), "title would cover J1"),
    (lambda g: g["USB"].update(label_at=[20, 2]), "title does not fit"),
])
def test_rejects_misleading_group_legends(placement, change, error):
    _, _, groups, apply = placement
    change(groups)
    with pytest.raises(ValueError, match=error):
        apply(groups)
