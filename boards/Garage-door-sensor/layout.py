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


def _pads(board, ref: str, number: str):
    footprint = board.FindFootprintByReference(ref)
    found = [pad for pad in footprint.Pads() if pad.GetNumber() == number]
    if not found:
        raise SystemExit(f"Missing {ref} pad {number}")
    return found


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
    cleaned = []
    for point in points:
        if not cleaned or cleaned[-1] != point:
            cleaned.append(point)
    for start, end in zip(cleaned, cleaned[1:]):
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
    import pcbnew

    _poly(board, [start, via_a], net, width_mm)
    _via(board, via_a, net)
    _poly(board, [via_a, *points, via_b], net, width_mm, pcbnew.B_Cu)
    _via(board, via_b, net)
    _poly(board, [via_b, end], net, width_mm)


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


def _gnd_escape(board, pad_xy, via_xy) -> None:
    gnd = _net(board, "GND")
    _poly(board, [pad_xy, via_xy], gnd, 0.3)
    _via(board, via_xy, gnd)


def _route(board) -> None:
    import pcbnew

    p = lambda ref, num: _xy(_pad(board, ref, num))
    vin = _net(board, "VIN")
    gnd = _net(board, "GND")
    v33 = _net(board, "3V3")
    bcu = pcbnew.B_Cu

    for ref in ("SW1", "SW2"):
        for number in ("1", "2"):
            pads = [_xy(pad) for pad in _pads(board, ref, number)]
            _poly(board, pads, _pad(board, ref, number).GetNet(), 0.4)

    # 5 V follows the left edge, then the back layer feeds the relays.
    spine_x = 9.4
    _poly(board, [p("J1", "1"), (spine_x, p("J1", "1")[1])], vin, 0.5)
    _poly(board, [(spine_x, 12.4), (spine_x, 53.0), (p("J2", "1")[0], 53.0)], vin, 0.5)
    _poly(board, [(spine_x, p("C1", "1")[1]), p("C1", "1")], vin, 0.4)
    _poly(board, [(spine_x, p("U1", "3")[1]), p("U1", "3")], vin, 0.45)
    _poly(board, [(spine_x, p("C2", "1")[1]), p("C2", "1")], vin, 0.4)
    _poly(board, [(spine_x, p("R1", "1")[1]), p("R1", "1")], vin, 0.35)
    _poly(board, [p("R1", "2"), (p("R1", "2")[0], 29.4), (p("D1", "2")[0], 29.4), p("D1", "2")], _net(board, "PWR_LED"), 0.25)

    vin_drop = (spine_x, 46.6)
    _via(board, vin_drop, vin)
    _poly(board, [vin_drop, (spine_x, 88.6), (101.6, 88.6), (101.6, 20.4)], vin, 0.5, bcu)
    k1_via = (87.2, 20.4)
    _poly(board, [(101.6, 20.4), k1_via], vin, 0.45, bcu)
    _via(board, k1_via, vin)
    _poly(board, [k1_via, p("K1", "A1")], vin, 0.4)
    k2_via = (87.2, 60.4)
    _poly(board, [(101.6, 60.4), k2_via], vin, 0.45, bcu)
    _via(board, k2_via, vin)
    _poly(board, [k2_via, p("K2", "A1")], vin, 0.4)
    d3_via = (97.15, 45.4)
    _poly(board, [p("D3", "1"), d3_via], vin, 0.35)
    _via(board, d3_via, vin)
    _poly(board, [d3_via, (101.6, 45.4)], vin, 0.35, bcu)
    d4_via = (97.15, 85.2)
    _poly(board, [p("D4", "1"), d4_via], vin, 0.35)
    _via(board, d4_via, vin)
    _poly(board, [d4_via, (101.6, 85.2)], vin, 0.35, bcu)

    # 3.3 V leaves the regulator below the antenna keepout.
    rail_x = 22.6
    _poly(board, [p("U1", "2"), (rail_x, p("U1", "2")[1])], v33, 0.4)
    _poly(board, [(rail_x, 13.0), (rail_x, 28.6)], v33, 0.4)
    _poly(board, [(rail_x, p("C3", "1")[1]), p("C3", "1")], v33, 0.35)
    _poly(board, [(rail_x, p("C4", "1")[1]), p("C4", "1")], v33, 0.35)
    _poly(board, [(rail_x, 28.6), (42.4, 28.6), (42.4, p("U2", "2")[1]), p("U2", "2")], v33, 0.4)
    v33_via = (28.4, 28.6)
    _via(board, v33_via, v33)
    _poly(board, [v33_via, (10.4, 28.6), (10.4, 77.1)], v33, 0.4, bcu)
    j3_via = (10.4, p("J3", "1")[1])
    _via(board, j3_via, v33)
    _poly(board, [j3_via, p("J3", "1")], v33, 0.35)
    j4_via = (10.4, p("J4", "1")[1])
    _via(board, j4_via, v33)
    _poly(board, [j4_via, p("J4", "1")], v33, 0.35)
    _poly(board, [p("J3", "1"), (12.2, 64.6), (p("R4", "1")[0], 64.6), p("R4", "1")], v33, 0.3)
    r2_via = (33.6, p("R2", "1")[1])
    _poly(board, [p("R2", "1"), r2_via], v33, 0.3)
    _via(board, r2_via, v33)
    _poly(board, [r2_via, (33.6, 28.6)], v33, 0.3, bcu)
    r3_via = (57.6, p("R3", "1")[1])
    _poly(board, [p("R3", "1"), r3_via], v33, 0.3)
    _via(board, r3_via, v33)
    _poly(board, [r3_via, (57.6, 49.8), (33.6, 49.8)], v33, 0.3, bcu)
    c5_via = (76.6, p("C5", "1")[1])
    _poly(board, [p("C5", "1"), c5_via], v33, 0.3)
    _via(board, c5_via, v33)
    _poly(board, [c5_via, (76.6, 28.6), (42.4, 28.6)], v33, 0.35, bcu)
    _via(board, (42.4, 28.6), v33)

    en = _net(board, "EN")
    _poly(board, [p("U2", "3"), (40.6, p("U2", "3")[1]), (40.6, 50.4), (p("R2", "2")[0], 50.4), p("R2", "2")], en, 0.25)
    _poly(board, [p("R2", "2"), (p("R2", "2")[0], p("C6", "1")[1]), p("C6", "1")], en, 0.25)
    _poly(board, [p("C6", "1"), (p("C6", "1")[0], 62.4), (p("SW1", "1")[0], 62.4), (p("SW1", "1")[0], p("SW1", "1")[1])], en, 0.25)

    boot = _net(board, "BOOT")
    _poly(board, [p("U2", "25"), (64.4, p("U2", "25")[1]), (64.4, 50.8), (p("R3", "2")[0], 50.8), p("R3", "2")], boot, 0.25)
    _poly(board, [p("R3", "2"), (p("R3", "2")[0], 62.6), (p("SW2", "1")[0], 62.6), (p("SW2", "1")[0], p("SW2", "1")[1])], boot, 0.25)

    # Sensor and UART nets use front stubs, then one back highway each.
    echo = _net(board, "US_ECHO_3V3")
    _poly(board, [p("J2", "3"), (12.2, p("J2", "3")[1]), (12.2, 57.4), (p("R5", "1")[0], 57.4), p("R5", "1")], _net(board, "US_ECHO"), 0.25)
    _poly(board, [p("R5", "2"), p("R6", "1")], echo, 0.25)
    echo_via = (26.4, 57.4)
    _poly(board, [p("R6", "1"), (p("R6", "1")[0], 57.4), echo_via], echo, 0.25)
    _back(
        board, echo_via, echo_via,
        [(26.4, 50.4), (68.4, 50.4), (68.4, p("U2", "28")[1])],
        (66.2, p("U2", "28")[1]), p("U2", "28"), echo,
    )
    trig = _net(board, "US_TRIG")
    trig_via = (26.4, 57.0)
    _poly(board, [p("J2", "2"), (11.0, p("J2", "2")[1]), (11.0, 57.0), trig_via], trig, 0.25)
    _back(
        board, trig_via, trig_via,
        [(26.4, 51.4), (69.8, 51.4), (69.8, p("U2", "27")[1])],
        (66.2, p("U2", "27")[1]), p("U2", "27"), trig,
    )
    ir = _net(board, "IR_OUT")
    ir_via = (26.4, 71.4)
    _poly(board, [p("J3", "2"), (11.0, p("J3", "2")[1]), (11.0, 71.4), (p("R4", "2")[0], 71.4), p("R4", "2")], ir, 0.25)
    _poly(board, [p("R4", "2"), (p("R4", "2")[0], 71.4), ir_via], ir, 0.25)
    _back(
        board, ir_via, ir_via,
        [(26.4, 52.4), (71.2, 52.4), (71.2, p("U2", "26")[1])],
        (66.2, p("U2", "26")[1]), p("U2", "26"), ir,
    )
    tx = _net(board, "UART_TX")
    tx_via = (26.4, p("J4", "2")[1])
    _poly(board, [p("J4", "2"), tx_via], tx, 0.25)
    _back(
        board, tx_via, tx_via,
        [(26.4, 48.4), (65.6, 48.4), (65.6, p("U2", "35")[1])],
        (65.0, p("U2", "35")[1]), p("U2", "35"), tx,
    )
    rx = _net(board, "UART_RX")
    rx_via = (26.4, p("J4", "3")[1])
    _poly(board, [p("J4", "3"), rx_via], rx, 0.25)
    _back(
        board, rx_via, rx_via,
        [(26.4, 49.4), (67.0, 49.4), (67.0, p("U2", "34")[1])],
        (65.0, p("U2", "34")[1]), p("U2", "34"), rx,
    )

    status = _net(board, "STATUS")
    _poly(board, [p("U2", "33"), (73.0, p("U2", "33")[1]), (73.0, 66.2), (p("R7", "1")[0], 66.2), p("R7", "1")], status, 0.25)
    _poly(board, [p("R7", "2"), p("D2", "2")], _net(board, "STAT_LED"), 0.25)

    open_drv = _net(board, "OPEN_DRV")
    _back(
        board, p("U2", "30"), (70.0, p("U2", "30")[1]),
        [(70.0, 53.4), (83.4, 53.4), (83.4, p("R8", "1")[1])],
        (83.4, p("R8", "1")[1]), p("R8", "1"), open_drv,
    )
    _poly(board, [p("R8", "2"), (p("Q1", "1")[0], p("R8", "2")[1]), p("Q1", "1")], _net(board, "N$1"), 0.25)
    coil_open = _net(board, "OPEN_COIL")
    _poly(board, [p("Q1", "3"), (95.6, p("Q1", "3")[1]), (95.6, 39.4), (p("K1", "A2")[0], 39.4), p("K1", "A2")], coil_open, 0.35)
    _poly(board, [p("D3", "2"), (p("D3", "2")[0], 39.4)], coil_open, 0.3)

    close_drv = _net(board, "CLOSE_DRV")
    _back(
        board, p("U2", "31"), (68.6, p("U2", "31")[1]),
        [(68.6, 54.4), (83.4, 54.4), (83.4, 79.2), (p("R9", "1")[0], 79.2)],
        (83.4, 79.2), p("R9", "1"), close_drv,
    )
    _poly(board, [p("R9", "2"), (p("Q2", "1")[0], p("R9", "2")[1]), p("Q2", "1")], _net(board, "N$2"), 0.25)
    coil_close = _net(board, "CLOSE_COIL")
    _poly(board, [p("Q2", "3"), (95.6, p("Q2", "3")[1]), (95.6, 79.4), (p("K2", "A2")[0], 79.4), p("K2", "A2")], coil_close, 0.35)
    _poly(board, [p("D4", "2"), (p("D4", "2")[0], 79.4)], coil_close, 0.3)

    _back(board, p("K1", "11"), (83.2, 30.2), [(83.2, 19.2), (109.2, 19.2), (109.2, 24.2)], (107.4, 24.2), p("J5", "1"), _net(board, "OPEN_A"), 0.4)
    _poly(board, [p("K1", "14"), (109.2, p("K1", "14")[1]), (109.2, p("J5", "2")[1]), p("J5", "2")], _net(board, "OPEN_B"), 0.4)
    _back(board, p("K2", "11"), (83.2, 70.2), [(83.2, 59.2), (109.2, 59.2), (109.2, 64.2)], (107.4, 64.2), p("J6", "1"), _net(board, "CLOSE_A"), 0.4)
    _poly(board, [p("K2", "14"), (109.2, p("K2", "14")[1]), (109.2, p("J6", "2")[1]), p("J6", "2")], _net(board, "CLOSE_B"), 0.4)

    _via(board, (53.3, 35.6), gnd)
    for number in ("4", "5", "6", "7"):
        pad_xy = p("U2", number)
        _gnd_escape(board, pad_xy, (42.8, pad_xy[1]))
    escapes = (
        (p("J1", "2"), (3.4, 18.34)),
        (p("C1", "2"), (11.2, 10.2)),
        (p("C2", "2"), (12.8, 21.05)),
        (p("U1", "1"), (14.45, 12.6)),
        (p("C3", "2"), (25.6, 12.45)),
        (p("C4", "2"), (25.6, 20.45)),
        (p("D1", "1"), (20.06, 25.4)),
        (p("J2", "4"), (10.8, 60.62)),
        (p("R6", "2"), (22.91, 53.4)),
        (p("J3", "3"), (10.8, 72.28)),
        (p("J4", "4"), (10.8, 84.72)),
        (p("C5", "2"), (80.95, 31.2)),
        (p("U2", "1"), (42.8, 28.25)),
        (p("U2", "15"), (48.29, 48.2)),
        (p("U2", "38"), (66.4, 28.25)),
        (p("C6", "2"), (37.15, 60.6)),
        (p("SW1", "2"), (45.6, 63.0)),
        (p("SW2", "2"), (68.2, 63.0)),
        (p("D2", "1"), (58.86, 70.4)),
        (p("Q1", "2"), (91.26, 45.0)),
        (p("Q2", "2"), (91.26, 84.8)),
    )
    for pad_xy, via_xy in escapes:
        _gnd_escape(board, pad_xy, via_xy)


def _chamfer_bends(board) -> None:
    """Chamfer a right-angle bend when the corner is not a branch, via, or pad."""
    import pcbnew

    def point_key(x, y):
        return (round(_to_mm(x), 2), round(_to_mm(y), 2))

    vias = set()
    tracks = []
    for item in board.GetTracks():
        if item.Type() == pcbnew.PCB_VIA_T:
            pos = item.GetPosition()
            vias.add(point_key(pos.x, pos.y))
        elif item.Type() == pcbnew.PCB_TRACE_T:
            tracks.append(item)
    pads = []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            pos = pad.GetPosition()
            pads.append((_to_mm(pos.x), _to_mm(pos.y), max(_to_mm(pad.GetSize().x), _to_mm(pad.GetSize().y)) / 2))

    ends = {}
    for track in tracks:
        for pos in (track.GetStart(), track.GetEnd()):
            ends.setdefault((point_key(pos.x, pos.y), track.GetNetCode(), track.GetLayer()), []).append(track)

    for (corner, net_code, layer), joined in list(ends.items()):
        if len(joined) != 2 or corner in vias:
            continue
        if any((corner[0] - px) ** 2 + (corner[1] - py) ** 2 <= (radius + 0.2) ** 2 for px, py, radius in pads):
            continue
        first, second = joined
        other = []
        for track in (first, second):
            start = point_key(track.GetStart().x, track.GetStart().y)
            end = point_key(track.GetEnd().x, track.GetEnd().y)
            other.append(end if start == corner else start)
        a, b = other
        horizontal_a = abs(a[1] - corner[1]) < 0.02 and abs(a[0] - corner[0]) > 0.4
        vertical_a = abs(a[0] - corner[0]) < 0.02 and abs(a[1] - corner[1]) > 0.4
        horizontal_b = abs(b[1] - corner[1]) < 0.02 and abs(b[0] - corner[0]) > 0.4
        vertical_b = abs(b[0] - corner[0]) < 0.02 and abs(b[1] - corner[1]) > 0.4
        if not ((horizontal_a and vertical_b) or (vertical_a and horizontal_b)):
            continue
        len_a = abs(a[0] - corner[0]) + abs(a[1] - corner[1])
        len_b = abs(b[0] - corner[0]) + abs(b[1] - corner[1])
        step = min(0.6, len_a / 2, len_b / 2)
        if step < 0.35:
            continue
        enter = (
            corner[0] + (step if a[0] > corner[0] else -step if a[0] < corner[0] else 0),
            corner[1] + (step if a[1] > corner[1] else -step if a[1] < corner[1] else 0),
        )
        leave = (
            corner[0] + (step if b[0] > corner[0] else -step if b[0] < corner[0] else 0),
            corner[1] + (step if b[1] > corner[1] else -step if b[1] < corner[1] else 0),
        )
        for track, far, near in ((first, a, enter), (second, b, leave)):
            track.SetStart(pcbnew.VECTOR2I(_mm(far[0]), _mm(far[1])))
            track.SetEnd(pcbnew.VECTOR2I(_mm(near[0]), _mm(near[1])))
        diagonal = pcbnew.PCB_TRACK(board)
        diagonal.SetStart(pcbnew.VECTOR2I(_mm(enter[0]), _mm(enter[1])))
        diagonal.SetEnd(pcbnew.VECTOR2I(_mm(leave[0]), _mm(leave[1])))
        diagonal.SetWidth(first.GetWidth())
        diagonal.SetLayer(layer)
        diagonal.SetNetCode(net_code)
        board.Add(diagonal)


def _add_gnd_pour(board) -> None:
    import pcbnew

    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNet(_net(board, "GND"))
    zone.SetLocalClearance(_mm(0.25))
    zone.SetMinThickness(_mm(0.2))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    outline = zone.Outline()
    outline.NewOutline()
    # Keep the module antenna strip free of copper. The pour stays continuous around that notch.
    for x, y in (
        (0.7, 0.7), (113.3, 0.7), (113.3, 95.3), (0.7, 95.3), (0.7, 27.3),
        (29.4, 27.3), (29.4, 5.2), (78.6, 5.2), (78.6, 27.3), (0.7, 27.3),
    ):
        outline.Append(_mm(x), _mm(y))
    board.Add(zone)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def _add_labels(board) -> None:
    import pcbnew

    labels = (
        ("5V", 12.4, 15.8),
        ("GND", 12.6, 18.34),
        ("TRIG", 12.6, 55.54),
        ("ECHO", 12.6, 58.08),
        ("IR", 12.4, 69.74),
        ("TX", 12.2, 79.64),
        ("RX", 12.2, 82.18),
        ("OPEN", 100.8, 21.4),
        ("CLOSE", 100.6, 61.4),
        ("RESET", 45.6, 53.2),
        ("BOOT", 68.2, 53.2),
        ("PWR", 21.0, 25.2),
        ("STAT", 59.8, 66.2),
    )
    wanted = {text for text, _x, _y in labels}
    for drawing in list(board.GetDrawings()):
        if drawing.GetClass() == "PCB_TEXT" and drawing.GetText() in wanted:
            board.Delete(drawing)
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
    _route(board)
    _chamfer_bends(board)
    _add_gnd_pour(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
