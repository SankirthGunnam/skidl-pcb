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
    """Drop to the pour with an orthogonal stub into the pad and into the via."""
    gnd = _net(board, "GND")
    if abs(pad_xy[0] - via_xy[0]) < 0.05 or abs(pad_xy[1] - via_xy[1]) < 0.05:
        points = [pad_xy, via_xy]
    else:
        # Prefer leaving the pad along its nearer axis, then turn to the via.
        if abs(pad_xy[0] - via_xy[0]) <= abs(pad_xy[1] - via_xy[1]):
            corner = (via_xy[0], pad_xy[1])
        else:
            corner = (pad_xy[0], via_xy[1])
        points = [pad_xy, corner, via_xy]
    _poly(board, points, gnd, 0.3)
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

    # 5 V follows a left spine. Every branch is a track vertex.
    spine_x = 9.2
    taps = (
        p("C1", "1")[1],
        p("J1", "1")[1],
        p("U1", "3")[1],
        p("C2", "1")[1],
        p("R1", "1")[1],
        46.4,
        p("J2", "1")[1],
    )
    _poly(board, [(spine_x, y) for y in taps], vin, 0.5)
    _poly(board, [p("J1", "1"), (spine_x, p("J1", "1")[1])], vin, 0.5)
    _poly(board, [(spine_x, p("J2", "1")[1]), p("J2", "1")], vin, 0.5)
    _poly(board, [(spine_x, p("C1", "1")[1]), p("C1", "1")], vin, 0.4)
    _poly(board, [(spine_x, p("U1", "3")[1]), p("U1", "3")], vin, 0.45)
    _poly(board, [(spine_x, p("C2", "1")[1]), p("C2", "1")], vin, 0.4)
    _poly(board, [(spine_x, p("R1", "1")[1]), p("R1", "1")], vin, 0.35)
    _poly(board, [p("R1", "2"), (p("R1", "2")[0], 29.4), (p("D1", "2")[0], 29.4), p("D1", "2")], _net(board, "PWR_LED"), 0.25)

    vin_drop = (spine_x, 46.4)
    _via(board, vin_drop, vin)
    _poly(board, [vin_drop, (spine_x, 88.4), (111.2, 88.4), (111.2, 18.6)], vin, 0.45, bcu)
    for via_xy, pad in (((90.4, 18.6), p("K1", "A1")), ((90.4, 58.6), p("K2", "A1"))):
        _poly(board, [(111.2, via_xy[1]), via_xy], vin, 0.4, bcu)
        _via(board, via_xy, vin)
        _poly(board, [via_xy, (via_xy[0], pad[1]), pad], vin, 0.4)
    for diode, via_y in (("D3", 45.4), ("D4", 85.6)):
        via_xy = (96.2, via_y)
        _poly(board, [p(diode, "1"), (96.2, p(diode, "1")[1]), via_xy], vin, 0.3)
        _via(board, via_xy, vin)
        _poly(board, [via_xy, (111.2, via_y)], vin, 0.3, bcu)

    # 3.3 V stays below the antenna keepout and clear of the capacitor ground pads.
    rail_x = 22.6
    rail_y = 28.6
    _poly(board, [
        p("U1", "2"), (rail_x, p("U1", "2")[1]), (rail_x, p("C3", "1")[1]),
        (rail_x, p("C4", "1")[1]), (rail_x, 24.4), (27.6, 24.4), (27.6, rail_y),
    ], v33, 0.35)
    _poly(board, [(rail_x, p("C3", "1")[1]), p("C3", "1")], v33, 0.3)
    _poly(board, [(rail_x, p("C4", "1")[1]), p("C4", "1")], v33, 0.3)
    _poly(board, [(27.6, rail_y), (43.4, rail_y), (43.4, p("U2", "2")[1]), p("U2", "2")], v33, 0.35)
    left_via = (27.6, rail_y)
    _via(board, left_via, v33)
    _poly(board, [left_via, (2.8, rail_y), (2.8, p("J3", "1")[1]), (2.8, p("J4", "1")[1])], v33, 0.4, bcu)
    for ref in ("J3", "J4"):
        via_xy = (2.8, p(ref, "1")[1])
        _via(board, via_xy, v33)
        _poly(board, [via_xy, p(ref, "1")], v33, 0.35)
    _poly(board, [p("J3", "1"), (p("R4", "1")[0], p("J3", "1")[1]), p("R4", "1")], v33, 0.3)
    cross_top = (36.2, 43.6)
    pull_via = (36.2, 47.0)
    _via(board, cross_top, v33)
    _poly(board, [left_via, (36.2, rail_y), cross_top], v33, 0.3, bcu)
    _poly(board, [cross_top, pull_via], v33, 0.3)
    _poly(board, [pull_via, (p("R2", "1")[0], 47.0), (p("R2", "1")[0], 48.6), p("R2", "1")], v33, 0.3)
    r2_hop = (p("R2", "1")[0], 56.4)
    r2_land = (40.4, 58.4)
    _poly(board, [p("R2", "1"), r2_hop], v33, 0.3)
    _via(board, r2_hop, v33)
    _poly(board, [r2_hop, (40.4, 56.4), r2_land], v33, 0.3, bcu)
    _via(board, r2_land, v33)
    _poly(board, [r2_land, (40.4, 58.6), (p("R3", "1")[0], 58.6), p("R3", "1")], v33, 0.3)
    c5_via = (76.8, p("C5", "1")[1])
    _poly(board, [p("C5", "1"), c5_via], v33, 0.3)
    _via(board, c5_via, v33)
    _via(board, (40.2, rail_y), v33)
    _poly(board, [c5_via, (76.8, rail_y), (40.2, rail_y)], v33, 0.35, bcu)

    en = _net(board, "EN")
    _poly(board, [
        p("U2", "3"), (40.4, p("U2", "3")[1]), (40.4, 50.2), (p("R2", "2")[0], 50.2), p("R2", "2"),
    ], en, 0.25)
    _poly(board, [p("R2", "2"), (p("R2", "2")[0], 57.4), (32.0, 57.4), (32.0, p("C6", "1")[1]), p("C6", "1")], en, 0.25)
    _poly(board, [p("R2", "2"), (39.4, p("R2", "2")[1]), (39.4, 56.2), p("SW1", "1")], en, 0.25)

    boot = _net(board, "BOOT")
    _poly(board, [
        p("U2", "25"), (64.0, p("U2", "25")[1]), (64.0, 49.0), (p("R3", "2")[0], 49.0), p("R3", "2"),
    ], boot, 0.25)
    _poly(board, [p("R3", "2"), (p("R3", "2")[0], 56.2), p("SW2", "1")], boot, 0.25)

    def channel(net, start, left_via, highway_y, right_x, end, left_points=()):
        right_via = (right_x, end[1])
        _poly(board, [start, *left_points, left_via], net, 0.25)
        _via(board, left_via, net)
        _poly(board, [left_via, (left_via[0], highway_y), (right_x, highway_y), right_via], net, 0.25, bcu)
        _via(board, right_via, net)
        _poly(board, [right_via, end], net, 0.25)

    echo = _net(board, "US_ECHO_3V3")
    _poly(board, [p("J2", "3"), (12.6, p("J2", "3")[1]), (12.6, 52.4), (p("R5", "1")[0], 52.4), p("R5", "1")], _net(board, "US_ECHO"), 0.25)
    _poly(board, [p("R5", "2"), (18.8, p("R5", "2")[1]), (18.8, 52.6), (p("R6", "1")[0], 52.6), p("R6", "1")], echo, 0.25)
    channel(echo, p("R6", "1"), (27.4, 52.6), 51.4, 67.8, p("U2", "28"), [(p("R6", "1")[0], 52.6)])
    trig = _net(board, "US_TRIG")
    trig_in = (11.4, p("J2", "2")[1])
    trig_right = (64.2, p("U2", "27")[1])
    _poly(board, [p("J2", "2"), trig_in], trig, 0.25)
    _via(board, trig_in, trig)
    _poly(board, [trig_in, (11.4, 45.2), (64.2, 45.2), trig_right], trig, 0.25, bcu)
    _via(board, trig_right, trig)
    _poly(board, [trig_right, p("U2", "27")], trig, 0.25)
    ir = _net(board, "IR_OUT")
    _poly(board, [p("J3", "2"), (10.4, p("J3", "2")[1]), (10.4, 71.8), (p("R4", "2")[0], 71.8), p("R4", "2")], ir, 0.25)
    channel(ir, p("R4", "2"), (29.8, 71.8), 53.4, 70.2, p("U2", "26"), [(p("R4", "2")[0], 71.8)])
    channel(_net(board, "UART_TX"), p("J4", "2"), (25.0, p("J4", "2")[1]), 49.4, 65.4, p("U2", "35"), [(10.2, p("J4", "2")[1])])
    channel(_net(board, "UART_RX"), p("J4", "3"), (26.2, p("J4", "3")[1]), 50.4, 66.6, p("U2", "34"), [(10.2, p("J4", "3")[1])])

    status = _net(board, "STATUS")
    status_via = (72.0, p("U2", "33")[1])
    status_end = (50.4, 72.6)
    _poly(board, [p("U2", "33"), status_via], status, 0.25)
    _via(board, status_via, status)
    _poly(board, [status_via, (76.4, status_via[1]), (76.4, 72.6), status_end], status, 0.25, bcu)
    _via(board, status_end, status)
    _poly(board, [status_end, (p("R7", "1")[0], 72.6), p("R7", "1")], status, 0.25)
    _poly(board, [p("R7", "2"), (p("R7", "2")[0], 66.4), (p("D2", "2")[0], 66.4), p("D2", "2")], _net(board, "STAT_LED"), 0.25)

    open_drv = _net(board, "OPEN_DRV")
    open_via = (77.6, p("U2", "30")[1])
    _poly(board, [p("U2", "30"), open_via], open_drv, 0.25)
    _via(board, open_via, open_drv)
    _poly(board, [open_via, (78.8, open_via[1]), (78.8, 40.6), (83.6, 40.6)], open_drv, 0.25, bcu)
    _via(board, (83.6, 40.6), open_drv)
    _poly(board, [(83.6, 40.6), (83.6, p("R8", "1")[1]), p("R8", "1")], open_drv, 0.25)
    _poly(board, [p("R8", "2"), (p("R8", "2")[0], p("Q1", "1")[1]), p("Q1", "1")], _net(board, "N$1"), 0.25)
    coil_open = _net(board, "OPEN_COIL")
    _poly(board, [p("Q1", "3"), (95.2, p("Q1", "3")[1]), (95.2, 39.4), (p("K1", "A2")[0], 39.4), p("K1", "A2")], coil_open, 0.35)
    _poly(board, [p("D3", "2"), (p("D3", "2")[0], 39.4), (95.2, 39.4)], coil_open, 0.3)

    close_drv = _net(board, "CLOSE_DRV")
    close_via = (85.4, p("U2", "31")[1])
    _poly(board, [p("U2", "31"), close_via], close_drv, 0.25)
    _via(board, close_via, close_drv)
    _poly(board, [close_via, (85.4, 42.8), (88.6, 42.8), (88.6, 61.4), (102.8, 61.4), (102.8, 80.6), (p("R9", "1")[0], 80.6)], close_drv, 0.25, bcu)
    _via(board, (p("R9", "1")[0], 80.6), close_drv)
    _poly(board, [(p("R9", "1")[0], 80.6), p("R9", "1")], close_drv, 0.25)
    _poly(board, [p("R9", "2"), (p("R9", "2")[0], p("Q2", "1")[1]), p("Q2", "1")], _net(board, "N$2"), 0.25)
    coil_close = _net(board, "CLOSE_COIL")
    _poly(board, [p("Q2", "3"), (95.2, p("Q2", "3")[1]), (95.2, 79.4), (p("K2", "A2")[0], 79.4), p("K2", "A2")], coil_close, 0.35)
    _poly(board, [p("D4", "2"), (p("D4", "2")[0], 79.4), (95.2, 79.4)], coil_close, 0.3)

    _back(board, p("K1", "11"), (82.4, 30.2), [(82.4, 20.8), (107.4, 20.8), (107.4, 24.2)], (107.4, 24.2), p("J5", "1"), _net(board, "OPEN_A"), 0.4)
    _poly(board, [p("K1", "14"), (103.2, p("K1", "14")[1]), (103.2, 29.8), (109.4, 29.8), (109.4, p("J5", "2")[1]), p("J5", "2")], _net(board, "OPEN_B"), 0.4)
    _poly(board, [p("K2", "11"), (83.2, p("K2", "11")[1]), (83.2, 68.6), (103.8, 68.6), (103.8, p("J6", "1")[1]), p("J6", "1")], _net(board, "CLOSE_A"), 0.4)
    _poly(board, [p("K2", "14"), (103.2, p("K2", "14")[1]), (103.2, 70.0), (109.4, 70.0), (109.4, p("J6", "2")[1]), p("J6", "2")], _net(board, "CLOSE_B"), 0.4)

    _via(board, (53.3, 35.6), gnd)
    for number in ("4", "5", "6", "7"):
        pad_xy = p("U2", number)
        _gnd_escape(board, pad_xy, (42.4, pad_xy[1]))
    escapes = (
        (p("J1", "2"), (3.6, 18.34)),
        (p("C1", "2"), (11.2, 9.8)),
        (p("C2", "2"), (13.6, 21.05)),
        (p("U1", "1"), (14.45, 12.2)),
        (p("C3", "2"), (26.4, 12.45)),
        (p("C4", "2"), (26.0, 20.45)),
        (p("D1", "1"), (20.06, 25.0)),
        (p("J2", "4"), (10.8, 62.0)),
        (p("R6", "2"), (23.6, 57.8)),
        (p("J3", "3"), (10.8, 73.6)),
        (p("J4", "4"), (10.8, 86.0)),
        (p("C5", "2"), (80.95, 31.6)),
        (p("U2", "1"), (42.4, 27.6)),
        (p("U2", "15"), (43.8, 48.4)),
        (p("U2", "38"), (65.4, 27.6)),
        (p("C6", "2"), (39.0, 61.6)),
        (p("SW1", "2"), (43.2, 64.6)),
        (p("SW2", "2"), (65.8, 64.6)),
        (p("D2", "1"), (58.86, 74.4)),
        (p("Q1", "2"), (87.0, 46.4)),
        (p("Q2", "2"), (89.0, 84.8)),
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
        crowded = False
        for other in tracks:
            if other.GetNetCode() == net_code or other.GetLayer() != layer:
                continue
            ax, ay = _to_mm(other.GetStart().x), _to_mm(other.GetStart().y)
            bx, by = _to_mm(other.GetEnd().x), _to_mm(other.GetEnd().y)
            dx, dy = bx - ax, by - ay
            length = dx * dx + dy * dy
            if length == 0:
                nearest = (ax, ay)
            else:
                t = max(0.0, min(1.0, ((corner[0] - ax) * dx + (corner[1] - ay) * dy) / length))
                nearest = (ax + t * dx, ay + t * dy)
            if (corner[0] - nearest[0]) ** 2 + (corner[1] - nearest[1]) ** 2 <= 1.1 ** 2:
                crowded = True
        if crowded:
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
        if step < 0.45 or len_a < 1.4 or len_b < 1.4:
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
        ("GND", 4.0, 21.2),
        ("TRIG", 10.4, 54.2),
        ("ECHO", 10.4, 59.6),
        ("IR", 10.4, 68.4),
        ("TX", 10.2, 78.2),
        ("RX", 10.2, 83.6),
        ("OPEN", 100.8, 21.0),
        ("CLOSE", 100.6, 61.0),
        ("RESET", 45.6, 52.4),
        ("BOOT", 68.2, 52.4),
        ("PWR", 18.4, 25.0),
        ("STAT", 62.6, 66.2),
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
