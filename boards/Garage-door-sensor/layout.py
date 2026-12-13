"""Finish the garage controller: placement, routing, ground pour, and labels.

Run with system python3 after generating the board:

    python3 boards/Garage-door-sensor/layout.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BOARD_DIR = Path(__file__).resolve().parent
ROOT = BOARD_DIR.parents[1]
sys.path.insert(0, str(ROOT))

from skidl_pcb.place import apply_placement  # noqa: E402


def _mm(value: float) -> int:
    import pcbnew

    return pcbnew.FromMM(value)


def _to_mm(value: int) -> float:
    import pcbnew

    return pcbnew.ToMM(value)


def _pad(board, ref: str, number: str):
    footprint = board.FindFootprintByReference(ref)
    if footprint is None:
        raise SystemExit(f"Missing {ref}")
    pad = footprint.FindPadByNumber(number)
    if pad is None:
        raise SystemExit(f"Missing {ref} pad {number}")
    return pad


def _xy(pad) -> tuple[float, float]:
    pos = pad.GetPosition()
    return _to_mm(pos.x), _to_mm(pos.y)


def _net(board, name: str):
    net = board.FindNet(name)
    if net is None:
        raise SystemExit(f"Missing net {name}")
    return net


def _track(board, start, end, net, width_mm: float = 0.25, layer=None) -> None:
    import pcbnew

    if start == end:
        return
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(pcbnew.VECTOR2I(_mm(start[0]), _mm(start[1])))
    track.SetEnd(pcbnew.VECTOR2I(_mm(end[0]), _mm(end[1])))
    track.SetWidth(_mm(width_mm))
    track.SetLayer(pcbnew.F_Cu if layer is None else layer)
    track.SetNet(net)
    board.Add(track)


def _poly(board, points, net, width_mm: float = 0.25, layer=None) -> None:
    for start, end in zip(points, points[1:]):
        _track(board, start, end, net, width_mm, layer)


def _via(board, point, net, size_mm: float = 0.6, drill_mm: float = 0.3) -> None:
    import pcbnew

    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I(_mm(point[0]), _mm(point[1])))
    via.SetWidth(_mm(size_mm))
    via.SetDrill(_mm(drill_mm))
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(net)
    board.Add(via)


def _back(board, start, via_a, points, via_b, end, net, width_mm: float = 0.25) -> None:
    """Jump a long net to B.Cu so the front layer stays open for local wiring."""
    import pcbnew

    _poly(board, [start, via_a], net, width_mm)
    _via(board, via_a, net)
    _poly(board, [via_a, *points, via_b], net, width_mm, pcbnew.B_Cu)
    _via(board, via_b, net)
    _poly(board, [via_b, end], net, width_mm)


def _prepare_pads(board) -> None:
    """Leave unused pins unconnected and join the duplicate switch pads."""
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            if pad.GetNetname() == "__NOCONNECT":
                pad.SetNetCode(0)

    stitches = (
        ("SW1", "1", (30.0, 74.0), (36.5, 74.0)),
        ("SW1", "2", (30.0, 78.5), (36.5, 78.5)),
        ("SW2", "1", (42.0, 74.0), (48.5, 74.0)),
        ("SW2", "2", (42.0, 78.5), (48.5, 78.5)),
    )
    for ref, number, start, end in stitches:
        _poly(board, [start, end], _pad(board, ref, number).GetNet(), 0.4)


def _clear_copper(board) -> None:
    for track in list(board.GetTracks()):
        board.Delete(track)
    for zone in list(board.Zones()):
        if not zone.GetIsRuleArea():
            board.Delete(zone)


def _apply_rules(board) -> None:
    settings = board.GetDesignSettings()
    settings.m_MinClearance = _mm(0.2)
    settings.m_TrackMinWidth = _mm(0.2)
    settings.m_MinThroughDrill = _mm(0.2)
    settings.m_ViasMinSize = _mm(0.6)
    settings.m_HoleToHoleMin = _mm(0.25)


def _route(board) -> None:
    import pcbnew

    p = lambda ref, num: _xy(_pad(board, ref, num))
    vin = _net(board, "VIN")
    gnd = _net(board, "GND")
    v33 = _net(board, "3V3")

    # Front-layer power stays on the left. VIN then crosses under the ESP32.
    _poly(board, [p("J1", "1"), (9.0, 30.0), (9.0, 28.95), p("C1", "1")], vin, 0.45)
    _poly(board, [(9.0, 30.0), (9.0, 54.0), p("J2", "1")], vin, 0.5)
    _poly(board, [(9.0, 36.3), p("U1", "3")], vin, 0.5)
    _poly(board, [(9.0, 40.95), p("C2", "1")], vin, 0.4)
    _poly(board, [(9.0, 47.0), p("R1", "1")], vin, 0.35)
    _poly(board, [(9.0, 49.2), (90.0, 49.2), (90.0, 28.0), p("K1", "A1")], vin, 0.5)
    _poly(board, [(90.0, 49.2), (90.0, 52.0), p("K2", "A1")], vin, 0.5)
    _poly(board, [p("D3", "1"), (74.85, 46.8), (74.85, 49.2)], vin, 0.35)
    _poly(board, [p("D4", "1"), (74.85, 70.2), (83.6, 70.2), (83.6, 49.2)], vin, 0.35)

    _poly(board, [p("R1", "2"), (11.912, 45.2), (18.438, 45.2), p("D1", "2")], _net(board, "N$1"), 0.25)
    _poly(board, [p("R7", "2"), (68.912, 35.8), (75.438, 35.8), p("D2", "2")], _net(board, "N$2"), 0.25)

    # 3.3 V uses the front layer above the VIN crossing, then the back layer below it.
    _poly(board, [p("U1", "2"), (21.15, 31.5), p("C4", "1")], v33, 0.4)
    _poly(board, [p("U1", "2"), (21.15, 40.95), p("C3", "1")], v33, 0.45)
    _poly(board, [(21.15, 34.0), (21.15, 27.2), (39.05, 27.2), (39.05, 29.0), p("C5", "1")], v33, 0.4)
    _poly(board, [p("C5", "1"), (39.05, 31.6), (42.0, 31.6), (42.0, 29.02), p("U2", "2")], v33, 0.35)
    _poly(board, [p("R2", "1"), (35.6, 33.5), (35.6, 27.2)], v33, 0.3)
    _poly(board, [(21.15, 40.95), (18.0, 40.95), (18.0, 43.8)], v33, 0.4)
    _via(board, (18.0, 43.8), v33)
    _poly(board, [(18.0, 43.8), (16.2, 43.8), (16.2, 46.0), (3.2, 46.0), (3.2, 80.0), p("J4", "1")], v33, 0.4, pcbnew.B_Cu)
    _poly(board, [(3.2, 68.0), p("J3", "1")], v33, 0.4, pcbnew.B_Cu)
    _poly(board, [p("J3", "1"), (12.4, 68.0), (12.4, 69.0), p("R4", "1")], v33, 0.3)
    _back(
        board,
        (67.088, 45.0),
        (61.0, 47.6),
        [(61.0, 44.8), (38.0, 44.8), (38.0, 27.6)],
        (38.0, 27.6),
        (39.05, 27.2),
        v33,
        0.3,
    )
    _poly(board, [p("R3", "1"), (67.088, 45.0)], v33, 0.3)

    en = _net(board, "EN")
    _poly(board, [p("U2", "3"), (43.2, 30.29), (43.2, 32.5), (38.2, 32.5), (38.2, 33.5), p("R2", "2")], en, 0.25)
    _poly(board, [p("R2", "2"), (38.913, 36.8), (37.05, 36.8), p("C6", "1")], en, 0.25)
    _back(
        board,
        p("C6", "1"),
        (35.2, 38.5),
        [(28.0, 38.5), (28.0, 42.8), (1.6, 42.8), (1.6, 91.3), (7.0, 91.3), (7.0, 81.6), (28.4, 81.6)],
        (28.4, 71.6),
        p("SW1", "1"),
        en,
    )

    boot = _net(board, "BOOT")
    _poly(board, [p("U2", "25"), (69.8, 44.26), (69.8, 48.2), (68.912, 48.2), p("R3", "2")], boot, 0.25)
    _back(
        board,
        p("R3", "2"),
        (71.4, 46.5),
        [(71.4, 43.6), (76.0, 43.6), (76.0, 71.4), (48.5, 71.4)],
        (48.5, 72.4),
        p("SW2", "1"),
        boot,
    )

    _back(
        board,
        p("J2", "2"),
        (8.6, 56.54),
        [(8.6, 52.8), (67.6, 52.8), (67.6, 41.72)],
        (67.6, 41.72),
        p("U2", "27"),
        _net(board, "US_TRIG"),
    )
    _poly(board, [p("J2", "3"), (12.2, 59.08), (12.2, 56.0), p("R5", "1")], _net(board, "US_ECHO"), 0.25)
    _poly(board, [p("R5", "2"), p("R6", "1")], _net(board, "US_ECHO_3V3"), 0.25)
    _back(
        board,
        p("R6", "1"),
        (23.2, 54.4),
        [(68.6, 54.4), (68.6, 40.45)],
        (68.6, 40.45),
        p("U2", "28"),
        _net(board, "US_ECHO_3V3"),
    )
    _poly(board, [p("J3", "2"), (13.4, 70.54), (13.4, 70.8), (17.413, 70.8), p("R4", "2")], _net(board, "IR_OUT"), 0.25)
    _back(
        board,
        p("R4", "2"),
        (20.4, 70.8),
        [(20.4, 56.0), (69.6, 56.0), (69.6, 42.99)],
        (69.6, 42.99),
        p("U2", "26"),
        _net(board, "IR_OUT"),
    )
    _back(
        board,
        p("J4", "2"),
        (8.4, 82.54),
        [(8.4, 83.4), (12.0, 83.4), (12.0, 89.0), (78.8, 89.0), (78.8, 30.4)],
        (78.8, 31.56),
        p("U2", "35"),
        _net(board, "UART_TX"),
    )
    _back(
        board,
        p("J4", "3"),
        (9.8, 85.08),
        [(9.8, 90.4), (80.6, 90.4), (80.6, 33.6)],
        (80.6, 32.83),
        p("U2", "34"),
        _net(board, "UART_RX"),
    )
    _poly(board, [p("U2", "33"), p("R7", "1")], _net(board, "STATUS"), 0.25)

    _poly(board, [p("U2", "30"), (66.4, 37.91), (66.4, 39.2), (73.088, 39.2), p("R8", "1")], _net(board, "OPEN_DRV"), 0.25)
    _poly(board, [p("R8", "2"), (76.4, 40.0), (76.4, 39.05), p("Q1", "1")], _net(board, "N$3"), 0.25)
    n4 = _net(board, "N$4")
    _poly(board, [p("Q1", "3"), p("K1", "A2")], n4, 0.35)
    _poly(board, [p("D3", "2"), (81.4, 44.5), (81.4, 40.0), p("Q1", "3")], n4, 0.3)

    _back(
        board,
        p("U2", "31"),
        (63.8, 36.64),
        [(77.6, 36.64), (77.6, 72.8), (70.5, 72.8)],
        (70.5, 72.8),
        (70.5, 64.0),
        _net(board, "CLOSE_DRV"),
    )
    _poly(board, [(70.5, 64.0), p("R9", "1")], _net(board, "CLOSE_DRV"), 0.25)
    _poly(board, [p("R9", "2"), (76.4, 64.0), (76.4, 63.05), p("Q2", "1")], _net(board, "N$5"), 0.25)
    n6 = _net(board, "N$6")
    _poly(board, [p("Q2", "3"), (82.6, 66.4)], n6, 0.3)
    _via(board, (82.6, 66.4), n6)
    _poly(board, [(82.6, 66.4), (88.0, 66.4), p("K2", "A2")], n6, 0.35, pcbnew.B_Cu)
    _poly(board, [p("D4", "2"), (81.4, 68.5), (81.4, 64.0), p("Q2", "3")], n6, 0.3)

    _poly(board, [p("K1", "11"), (86.0, 35.6)], _net(board, "OPEN_A"), 0.35)
    _via(board, (86.0, 35.6), _net(board, "OPEN_A"))
    _poly(board, [(86.0, 35.6), (86.0, 33.2), (110.6, 33.2), p("J5", "1")], _net(board, "OPEN_A"), 0.4, pcbnew.B_Cu)
    _poly(board, [p("K1", "14"), (102.4, 40.0), (102.4, 38.54), p("J5", "2")], _net(board, "OPEN_B"), 0.4)
    _poly(board, [p("K2", "11"), (86.0, 59.6)], _net(board, "CLOSE_A"), 0.35)
    _via(board, (86.0, 59.6), _net(board, "CLOSE_A"))
    _poly(board, [(86.0, 59.6), (86.0, 57.2), (110.6, 57.2), p("J6", "1")], _net(board, "CLOSE_A"), 0.4, pcbnew.B_Cu)
    _poly(board, [p("K2", "14"), (102.4, 64.0), (102.4, 62.54), p("J6", "2")], _net(board, "CLOSE_B"), 0.4)

    gnd_vias = (
        ((13.4, 27.05), p("C1", "2")),
        ((13.4, 39.05), p("C2", "2")),
        ((25.6, 39.05), p("C3", "2")),
        ((27.45, 29.6), p("C4", "2")),
        ((40.95, 27.4), p("C5", "2")),
        ((37.2, 39.8), p("C6", "2")),
        ((14.8, 48.4), p("D1", "1")),
        ((71.2, 34.0), p("D2", "1")),
        ((75.4, 42.4), p("Q1", "2")),
        ((79.8, 66.6), p("Q2", "2")),
        ((26.4, 57.6), p("R6", "2")),
        ((16.5, 31.7), p("U1", "1")),
        ((43.4, 27.75), p("U2", "1")),
        ((48.29, 47.5), p("U2", "15")),
        ((64.6, 27.75), p("U2", "38")),
    )
    for via_xy, pad_xy in gnd_vias:
        _poly(board, [pad_xy, via_xy], gnd, 0.3)
        _via(board, via_xy, gnd)


def _add_gnd_pour(board) -> None:
    import pcbnew

    gnd = _net(board, "GND")
    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNet(gnd)
    zone.SetLocalClearance(_mm(0.25))
    zone.SetMinThickness(_mm(0.2))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in ((0.5, 0.5), (113.5, 0.5), (113.5, 91.5), (0.5, 91.5)):
        outline.Append(_mm(x), _mm(y))
    board.Add(zone)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())


def _add_labels(board) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            board.Delete(drawing)

    labels = (
        ("5V", 2.0, 28.6),
        ("GND", 2.0, 33.2),
        ("US", 2.0, 52.6),
        ("IR", 2.0, 66.6),
        ("UART", 8.8, 78.8),
        ("OPEN", 101.8, 33.2),
        ("CLOSE", 101.4, 57.2),
        ("RESET", 31.6, 70.6),
        ("BOOT", 43.8, 70.6),
        ("PWR", 15.6, 50.2),
        ("STAT", 74.6, 36.4),
        ("ESP32 GATE", 86.0, 10.0),
    )
    for text, x, y in labels:
        item = pcbnew.PCB_TEXT(board)
        item.SetText(text)
        item.SetLayer(pcbnew.F_SilkS)
        item.SetPosition(pcbnew.VECTOR2I(_mm(x), _mm(y)))
        item.SetTextSize(pcbnew.VECTOR2I(_mm(1.0), _mm(1.0)))
        item.SetTextThickness(_mm(0.15))
        board.Add(item)


def main() -> None:
    import pcbnew

    pcb_path = apply_placement(BOARD_DIR)
    board = pcbnew.LoadBoard(str(pcb_path))
    _apply_rules(board)
    _clear_copper(board)
    _prepare_pads(board)
    _route(board)
    _add_gnd_pour(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
