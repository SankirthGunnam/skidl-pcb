import copy
import json
import math
import sys

import pytest

from skidl_pcb.size_floorplan import estimate, main


@pytest.fixture
def k(monkeypatch):
    monkeypatch.setattr(sys, "path", [*sys.path, "/usr/lib/python3/dist-packages"])
    import pcbnew

    return pcbnew


def _xy(k, x, y):
    return k.VECTOR2I(k.FromMM(x), k.FromMM(y))


def _court(k, fp, points, layer):
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        edge = k.PCB_SHAPE(fp)
        edge.SetShape(k.SHAPE_T_SEGMENT)
        edge.SetStart(_xy(k, x1, y1))
        edge.SetEnd(_xy(k, x2, y2))
        edge.SetWidth(k.FromMM(0.05))
        edge.SetLayer(layer)
        fp.Add(edge)


def _rect(k, board, ref, width, height):
    fp = k.FOOTPRINT(board)
    fp.SetReference(ref)
    _court(k, fp, [(0, 0), (width, 0), (width, height), (0, height)], k.F_CrtYd)
    board.Add(fp)
    return fp


def _plan(*refs):
    return {"groups": {"MCU": {"members": list(refs)}}, "sizing": {
        "label_height": 0, "group_margin": 0, "routing_gap": 0, "gutter": 0, "edge_margin": 0}}


def test_offset_concave_courtyard_rotates_without_placing(k):
    b = k.BOARD()
    fp = k.FOOTPRINT(b)
    fp.SetReference("U1")
    # One mm wide L, entirely away from the reference origin. A bbox is NOT area.
    _court(k, fp, [(8, 1), (14, 1), (14, 2), (9, 2), (9, 4), (8, 4)], k.F_CrtYd)
    fp.SetPosition(_xy(k, 100, -76))
    fp.SetOrientationDegrees(90)
    b.Add(fp)
    plan = _plan("U1")
    r = estimate(b, plan)["footprints"]["U1"]
    assert (r["occupied_mm2"], r["width_mm"], r["height_mm"]) == (8, 3, 6)
    plan["parts"] = {"U1": {"rotation": 45, "x": 321, "y": -400}}
    rotated = estimate(b, plan)["footprints"]["U1"]
    assert rotated["occupied_mm2"] == pytest.approx(8, abs=1e-5)
    assert rotated["width_mm"] == pytest.approx(7 / math.sqrt(2))
    assert rotated["height_mm"] == pytest.approx(9 / math.sqrt(2))
    assert fp.GetPosition() == _xy(k, 100, -76) and fp.GetOrientationDegrees() == 90


def test_projected_front_and_back_count_overlap_only_once(k):
    b = k.BOARD()
    fp = _rect(k, b, "J1", 5, 2)
    _court(k, fp, [(2, 0), (7, 0), (7, 2), (2, 2)], k.B_CrtYd)
    fp.InvalidateGeometryCaches()
    f = estimate(b, _plan("J1"))["footprints"]["J1"]
    assert f["source"] == "courtyard" and len(f["layers"]) == 2
    assert (f["width_mm"], f["height_mm"], f["occupied_mm2"]) == (7, 2, 14)


def test_missing_courtyard_uses_pads_and_body_not_origin_or_ref(k):
    b = k.BOARD()
    fp = k.FOOTPRINT(b)
    fp.SetReference("D1")
    fp.Reference().SetPosition(_xy(k, -50, 80))
    pad = k.PAD(fp)
    pad.SetShape(k.PAD_SHAPE_RECT)
    pad.SetPosition(_xy(k, 12, 15))
    pad.SetSize(_xy(k, 4, 2))
    fp.Add(pad)
    _court(k, fp, [(13, 14), (17, 14), (17, 16), (13, 16)], k.F_Fab)
    b.Add(fp)
    f = estimate(b, _plan("D1"))["footprints"]["D1"]
    assert f["source"] == "fallback" and "pad/body" in f["note"]
    # Union of actual pad and body bounds plus 0.5 mm each side, including fab stroke.
    assert 8 <= f["width_mm"] < 8.1 and 3 <= f["height_mm"] < 3.1
    assert f["occupied_mm2"] == pytest.approx(f["width_mm"] * f["height_mm"])


@pytest.mark.parametrize(("refs", "groups", "error"), [
    (["U1", "U1"], {"A": ["U1"]}, "Duplicate PCB reference: U1"),
    (["U1"], {"A": ["U1", "U1"]}, "Repeated member U1"),
    (["U1"], {"A": ["U1"], "B": ["U1"]}, "Repeated member U1"),
    (["U1"], {"A": ["U1", "U2"]}, "No PCB footprint for: U2"),
    (["U1", "J1"], {"A": ["U1"]}, "Missing functional group for: J1"),
])
def test_group_membership(k, refs, groups, error):
    b = k.BOARD()
    for ref in refs:
        _rect(k, b, ref, 4, 2)
    with pytest.raises(ValueError, match=error):
        estimate(b, {"groups": {name: {"members": members} for name, members in groups.items()}})


def test_packing_cannot_substitute_square_root_of_area(k):
    b = k.BOARD()
    for ref in ["R4", "R2", "R1", "R3"]:
        _rect(k, b, ref, 5, 5)
    _rect(k, b, "J1", 20, 5)
    plan = _plan("R4", "R1", "R2", "R3")
    plan["groups"]["HEADER"] = {"members": ["J1"]}
    plan["sizing"].update(routing_gap=1, group_margin=1, gutter=3)
    report = estimate(b, plan)
    a, j = (report["groups"][n] for n in ("MCU", "HEADER"))
    assert a["occupied_mm2"] == j["occupied_mm2"] == 100
    assert (a["width_mm"], a["height_mm"], a["area_mm2"]) == (13, 13, 169)
    assert (j["width_mm"], j["height_mm"]) == (22, 7)
    assert sorted(map(len, a["member_rows"])) == [2, 2]
    assert (a["x_mm"] + a["width_mm"] + 3 <= j["x_mm"]
            or j["x_mm"] + j["width_mm"] + 3 <= a["x_mm"]
            or a["y_mm"] + a["height_mm"] + 3 <= j["y_mm"]
            or j["y_mm"] + j["height_mm"] + 3 <= a["y_mm"])
    with_titles = copy.deepcopy(plan)
    with_titles["sizing"]["label_height"] = 1.0
    assert estimate(b, with_titles)["groups"]["MCU"]["area_mm2"] > a["area_mm2"]


def test_mechanical_reservations_before_and_after_placement(k):
    b = k.BOARD()
    _rect(k, b, "U1", 3, 2)
    p = _plan("U1")
    p["sizing"].update(edge_margin=1.5, hardware_clearance=1)
    assert estimate(b, p)["board"]["width_mm"] == 6
    p["outline"] = {"x": 10, "y": 20, "width": 100, "height": 80, "corner_radius": 2,
                    "mounting_holes": [{"x": x, "y": y, "drill": 3, "hardware_diameter": 8}
                                       for x in (15, 105) for y in (26, 94)]}
    unplaced = estimate(b, p)
    assert unplaced["mechanical"]["top_band_mm"] == unplaced["mechanical"]["bottom_band_mm"] == 11
    assert (unplaced["board"]["width_mm"], unplaced["board"]["height_mm"]) == (20, 24)
    # The mechanical footprint is measured, not charged to the functional group.
    _rect(k, b, "MH1", 3, 2)
    placed = estimate(b, p)
    assert placed["board"] == unplaced["board"] and placed["groups"] == unplaced["groups"]
    assert "MH1" in placed["footprints"]


def test_no_dependency_on_xy_file_order_or_repeated_execution(k, tmp_path):
    b = k.BOARD()
    fp = _rect(k, b, "R1", 2, 4)
    _rect(k, b, "R2", 5, 1)
    _rect(k, b, "J1", 8, 3)
    p = _plan("R2", "R1")
    p["groups"]["GPIO"] = {"members": ["J1"]}
    before = estimate(b, p)
    fp.SetPosition(_xy(k, -100, 150))
    p["groups"]["MCU"]["members"].reverse()
    p["groups"] = dict(reversed(p["groups"].items()))
    p["parts"] = {"R1": {"x": 300, "y": 90}}
    assert estimate(b, p) == before
    (tmp_path / "kicad").mkdir()
    path = tmp_path / "kicad" / f"{tmp_path.name}.kicad_pcb"
    k.SaveBoard(str(path), b)
    plan = tmp_path / "placement.json"
    plan.write_text(json.dumps(p))
    saved = path.read_bytes(), plan.read_bytes()
    main([str(tmp_path)])
    target = tmp_path / "floorplan-size.json"
    first = target.read_bytes()
    assert json.loads(first)["groups"] == before["groups"]
    main([str(tmp_path)])
    assert first == target.read_bytes() and saved == (path.read_bytes(), plan.read_bytes())
