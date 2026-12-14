"""Finish the 555 timer: placement, routing, and labels.

Run with system python3 after generating the board:

    python3 boards/555-timer/layout.py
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


def _track(board, start, end, net, width_mm: float = 0.3, layer=None) -> None:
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


def _poly(board, points, net, width_mm: float = 0.3, layer=None) -> None:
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


def _apply_rules(board) -> None:
    settings = board.GetDesignSettings()
    settings.m_MinClearance = _mm(0.2)
    settings.m_TrackMinWidth = _mm(0.2)
    settings.m_MinThroughDrill = _mm(0.2)
    settings.m_ViasMinSize = _mm(0.6)
    settings.m_HoleToHoleMin = _mm(0.25)


def _clear_copper(board) -> None:
    for track in list(board.GetTracks()):
        board.Delete(track)
    for zone in list(board.Zones()):
        if not zone.GetIsRuleArea():
            board.Delete(zone)


def _route(board) -> None:
    import pcbnew

    p = lambda ref, num: _xy(_pad(board, ref, num))
    vin = _net(board, "VIN")
    gnd = _net(board, "GND")
    tim = _net(board, "TIM")
    disch = _net(board, "DISCH")
    cont = _net(board, "CONT")
    out = _net(board, "OUT")
    led_a = _net(board, "LED_A")

    # VIN stays on the front and inside the corner holes. Each turn is 45 degrees.
    _poly(
        board,
        [
            p("J1", "1"),
            (6.80, 9.20),
            (7.60, 8.40),
            (7.60, 5.60),
            (9.00, 4.20),
            (25.60, 4.20),
            (26.40, 3.40),
            p("R1", "1"),
        ],
        vin,
        0.45,
    )
    _poly(board, [(21.42, 4.20), (22.62, 5.40), p("U1", "8")], vin, 0.4)
    _poly(board, [(25.25, 4.20), p("C1", "1")], vin, 0.4)
    # Pin 4 drops below the DIP, then rises left of the header return and the corner holes.
    _poly(
        board,
        [
            p("U1", "4"),
            (15.00, 16.20),
            (13.60, 17.60),
            (10.40, 17.60),
            (9.20, 16.40),
            (9.20, 5.60),
            (10.60, 4.20),
        ],
        vin,
        0.45,
    )

    # Ground uses the back layer so the front can keep the timing nets.
    gnd_vias = {
        "u1": (12.70, 6.60),
        "d1": (18.80, 16.40),
        "c1": (31.40, 6.60),
        "c3": (31.40, 12.50),
        "c2": (31.40, 15.50),
    }
    _poly(board, [p("U1", "1"), gnd_vias["u1"]], gnd, 0.4)
    _poly(board, [p("D1", "1"), (19.86, 18.00), (18.80, 16.94), gnd_vias["d1"]], gnd, 0.4)
    _poly(board, [p("C1", "2"), gnd_vias["c1"]], gnd, 0.4)
    _poly(board, [p("C3", "2"), gnd_vias["c3"]], gnd, 0.4)
    _poly(board, [p("C2", "2"), gnd_vias["c2"]], gnd, 0.4)
    for point in gnd_vias.values():
        _via(board, point, gnd)

    _poly(
        board,
        [
            p("J1", "2"),
            (3.20, 12.74),
            (2.10, 13.84),
            (2.10, 21.20),
            (2.90, 22.00),
            (30.40, 22.00),
            (31.40, 21.00),
        ],
        gnd,
        0.45,
        pcbnew.B_Cu,
    )
    _poly(board, [(13.40, 22.00), (13.40, 7.30), (12.70, 6.60), gnd_vias["u1"]], gnd, 0.45, pcbnew.B_Cu)
    _poly(board, [(18.80, 22.00), gnd_vias["d1"]], gnd, 0.45, pcbnew.B_Cu)
    _poly(
        board,
        [(31.40, 21.00), gnd_vias["c2"], gnd_vias["c3"], (31.40, 6.60), gnd_vias["c1"]],
        gnd,
        0.4,
        pcbnew.B_Cu,
    )

    # Trigger and threshold share the timing node with RB and the capacitor.
    _poly(
        board,
        [
            p("U1", "2"),
            (16.40, 9.14),
            (17.60, 10.34),
            (18.80, 10.34),
            (20.14, 11.68),
            p("U1", "6"),
        ],
        tim,
        0.3,
    )
    _poly(board, [p("U1", "6"), (24.20, 11.68), (25.02, 12.50), p("C3", "1")], tim, 0.3)
    _poly(
        board,
        [
            p("R2", "2"),
            (32.20, 9.14),
            (33.40, 7.94),
            (34.80, 7.94),
            (35.40, 8.54),
            (35.40, 15.80),
            (34.20, 17.00),
            (33.40, 17.00),
            (32.80, 17.60),
            (26.20, 17.60),
            (24.40, 15.80),
            (24.40, 12.60),
            (23.48, 11.68),
            p("U1", "6"),
        ],
        tim,
        0.3,
    )

    _poly(board, [p("U1", "7"), p("R2", "1")], disch, 0.3)
    # The timing return occupies the right side, so DISCH crosses on the back.
    disch_vias = {"right": (33.40, 19.80), "left": (33.40, 10.60)}
    _poly(
        board,
        [
            p("R1", "2"),
            (31.20, 3.40),
            (33.40, 5.60),
            (38.20, 5.60),
            (38.80, 6.20),
            (38.80, 16.60),
            (37.60, 17.80),
            (36.20, 17.80),
            (35.00, 19.00),
            (34.20, 19.00),
            (33.40, 19.80),
            disch_vias["right"],
        ],
        disch,
        0.3,
    )
    _via(board, disch_vias["right"], disch)
    _via(board, disch_vias["left"], disch)
    _poly(
        board,
        [disch_vias["right"], (33.40, 19.00), disch_vias["left"]],
        disch,
        0.3,
        pcbnew.B_Cu,
    )
    _poly(
        board,
        [p("R2", "1"), (28.40, 9.85), (29.15, 10.60), disch_vias["left"]],
        disch,
        0.3,
    )

    # CONT crosses the timing return on the back.
    cont_vias = {"ic": (23.60, 16.00), "cap": (26.20, 16.20)}
    _poly(
        board,
        [p("U1", "5"), (22.62, 15.02), (23.60, 16.00), cont_vias["ic"]],
        cont,
        0.3,
    )
    _via(board, cont_vias["ic"], cont)
    _via(board, cont_vias["cap"], cont)
    _poly(
        board,
        [cont_vias["ic"], (24.40, 15.20), (25.20, 15.20), (26.20, 16.20), cont_vias["cap"]],
        cont,
        0.3,
        pcbnew.B_Cu,
    )
    _poly(
        board,
        [cont_vias["cap"], (26.90, 15.50), p("C2", "1")],
        cont,
        0.3,
    )

    # OUT crosses the VIN return on the back.
    out_vias = {"ic": (10.80, 13.48), "led": (12.20, 19.80)}
    _poly(
        board,
        [p("U1", "3"), (12.60, 11.68), out_vias["ic"]],
        out,
        0.3,
    )
    _via(board, out_vias["ic"], out)
    _via(board, out_vias["led"], out)
    _poly(
        board,
        [
            out_vias["ic"],
            (7.20, 13.48),
            (6.40, 14.28),
            (6.40, 19.20),
            (7.00, 19.80),
            out_vias["led"],
        ],
        out,
        0.3,
        pcbnew.B_Cu,
    )
    _poly(board, [out_vias["led"], p("R3", "1")], out, 0.3)
    _poly(
        board,
        [
            p("R3", "2"),
            (16.31, 21.40),
            (17.20, 22.29),
            (22.60, 22.29),
            (23.50, 21.39),
            (23.50, 20.70),
            (22.60, 19.80),
            p("D1", "2"),
        ],
        led_a,
        0.3,
    )


def _place_refs(board) -> None:
    import pcbnew

    positions = {
        "J1": (8.40, 10.50),
        "U1": (21.60, 17.20),
        "R1": (25.20, 3.40),
        "C1": (25.20, 6.60),
        "R2": (25.20, 9.14),
        "C3": (25.20, 12.50),
        "C2": (25.20, 15.50),
        "R3": (15.40, 18.20),
        "D1": (24.40, 18.40),
    }
    for ref, (x, y) in positions.items():
        footprint = board.FindFootprintByReference(ref)
        if footprint is None:
            raise SystemExit(f"Missing {ref}")
        field = footprint.Reference()
        field.SetPosition(pcbnew.VECTOR2I(_mm(x), _mm(y)))
        field.SetVisible(True)


def _add_labels(board) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            board.Delete(drawing)

    labels = (
        ("VIN", 8.60, 8.20),
        ("GND", 8.60, 13.20),
        ("555", 18.80, 3.00),
        ("LED", 25.40, 21.60),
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
    _route(board)
    _place_refs(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
