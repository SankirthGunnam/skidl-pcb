"""Finish the Test-project 555 blinker: placement, routing, and labels.

Run with system python3 after generating the board:

    python3 boards/Test-project/layout.py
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


def _pt(x: float, y: float):
    import pcbnew

    return pcbnew.VECTOR2I(_mm(x), _mm(y))


def _pad(board, ref: str, number: str):
    footprint = board.FindFootprintByReference(ref)
    if footprint is None:
        raise SystemExit(f"Missing {ref}")
    pad = footprint.FindPadByNumber(number)
    if pad is None:
        raise SystemExit(f"Missing {ref} pad {number}")
    return pad


def _xy(pad) -> tuple[float, float]:
    import pcbnew

    pos = pad.GetPosition()
    return pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)


def _track(board, start, end, net, width_mm: float = 0.4, layer=None) -> None:
    import pcbnew

    if start == end:
        return
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(start)
    track.SetEnd(end)
    track.SetWidth(_mm(width_mm))
    track.SetLayer(pcbnew.F_Cu if layer is None else layer)
    track.SetNet(net)
    board.Add(track)


def _via(board, point, net) -> None:
    import pcbnew

    via = pcbnew.PCB_VIA(board)
    via.SetPosition(point)
    via.SetWidth(_mm(0.6))
    via.SetDrill(_mm(0.3))
    via.SetNet(net)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    board.Add(via)


def _poly(board, net, width, layer, points) -> None:
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        _track(board, _pt(x1, y1), _pt(x2, y2), net, width, layer)


def _route(board) -> None:
    import pcbnew

    for track in list(board.GetTracks()):
        board.Delete(track)

    j1_vin = _pad(board, "J1", "1")
    j1_gnd = _pad(board, "J1", "2")
    u1 = {n: _pad(board, "U1", str(n)) for n in range(1, 9)}
    r1 = {n: _pad(board, "R1", str(n)) for n in (1, 2)}
    r2 = {n: _pad(board, "R2", str(n)) for n in (1, 2)}
    r3 = {n: _pad(board, "R3", str(n)) for n in (1, 2)}
    c1 = {n: _pad(board, "C1", str(n)) for n in (1, 2)}
    c2 = {n: _pad(board, "C2", str(n)) for n in (1, 2)}
    c3 = {n: _pad(board, "C3", str(n)) for n in (1, 2)}
    c4 = {n: _pad(board, "C4", str(n)) for n in (1, 2)}
    d1 = {n: _pad(board, "D1", str(n)) for n in (1, 2)}

    vin = j1_vin.GetNet()
    gnd = j1_gnd.GetNet()
    disch = r1[2].GetNet()
    timing = r2[2].GetNet()
    ctrl = c2[1].GetNet()
    out = r3[1].GetNet()
    led_a = r3[2].GetNet()

    j1v = _xy(j1_vin)
    j1g = _xy(j1_gnd)
    c4v, c4g = _xy(c4[1]), _xy(c4[2])
    c3v, c3g = _xy(c3[1]), _xy(c3[2])
    u = {n: _xy(u1[n]) for n in range(1, 9)}
    r1p = {n: _xy(r1[n]) for n in (1, 2)}
    r2p = {n: _xy(r2[n]) for n in (1, 2)}
    r3p = {n: _xy(r3[n]) for n in (1, 2)}
    c1p = {n: _xy(c1[n]) for n in (1, 2)}
    c2p = {n: _xy(c2[n]) for n in (1, 2)}
    d1p = {n: _xy(d1[n]) for n in (1, 2)}

    # VIN leaves each pad away from the other pad of the same part.
    _poly(board, vin, 0.6, pcbnew.F_Cu, [j1v, (j1v[0], 3.4), (c4v[0], 3.4), c4v])
    _poly(board, vin, 0.6, pcbnew.F_Cu, [c4v, (c4v[0], 3.4), (c3v[0], 3.4), c3v])
    _poly(board, vin, 0.6, pcbnew.F_Cu, [c3v, (c3v[0], 3.4), (u[8][0], 3.4), (u[8][0], 9.2), u[8]])
    _poly(board, vin, 0.6, pcbnew.F_Cu, [c3v, (c3v[0], 3.4), (r1p[1][0], 3.4), r1p[1]])
    _poly(
        board,
        vin,
        0.6,
        pcbnew.F_Cu,
        [u[4], (16.6, u[4][1]), (16.6, 24.8), (7.0, 24.8), (7.0, 3.4), (c4v[0], 3.4)],
    )

    # TIMING joins trigger and threshold through the open DIP center.
    _poly(
        board,
        timing,
        0.4,
        pcbnew.F_Cu,
        [u[2], (21.0, u[2][1]), (21.0, u[6][1]), u[6]],
    )
    _poly(
        board,
        timing,
        0.4,
        pcbnew.F_Cu,
        [u[6], (28.4, u[6][1]), (28.4, 16.6), (35.6, 16.6), (35.6, r2p[2][1]), r2p[2]],
    )
    _poly(
        board,
        timing,
        0.4,
        pcbnew.F_Cu,
        [r2p[2], (35.6, r2p[2][1]), (35.6, c1p[1][1]), c1p[1]],
    )

    # DISCH stays on the right of R1 and R2 so it never crosses a TIMING pad.
    _poly(
        board,
        disch,
        0.4,
        pcbnew.F_Cu,
        [u[7], (29.0, u[7][1]), (29.0, 12.2), (34.8, 12.2), (34.8, r1p[2][1]), r1p[2]],
    )
    _poly(
        board,
        disch,
        0.4,
        pcbnew.F_Cu,
        [r2p[1], (29.6, r2p[1][1]), (29.6, 12.2)],
    )

    # CTRL goes from pin 5 down to the control capacitor.
    _poly(board, ctrl, 0.4, pcbnew.F_Cu, [u[5], (u[5][0], c2p[1][1]), c2p[1]])

    # OUT approaches the resistor from the left. LED_A stays on the right side.
    _poly(board, out, 0.4, pcbnew.F_Cu, [u[3], (16.4, u[3][1]), (16.4, 14.2), (r3p[1][0], 14.2), r3p[1]])
    _poly(board, led_a, 0.4, pcbnew.F_Cu, [r3p[2], (14.4, r3p[2][1]), (14.4, d1p[2][1]), d1p[2]])

    # Header and DIP ground pads already reach B.Cu. SMD ground pads get a via.
    gnd_vias = {
        "C4": (13.5, c4g[1]),
        "C3": (30.7, c3g[1]),
        "C1": (40.4, c1p[2][1]),
        "C2": (c2p[2][0], 23.4),
        "D1": (d1p[1][0], 22.2),
    }
    _poly(board, gnd, 0.6, pcbnew.F_Cu, [c4g, gnd_vias["C4"]])
    _poly(board, gnd, 0.6, pcbnew.F_Cu, [c3g, gnd_vias["C3"]])
    _poly(board, gnd, 0.6, pcbnew.F_Cu, [c1p[2], gnd_vias["C1"]])
    _poly(board, gnd, 0.6, pcbnew.F_Cu, [c2p[2], gnd_vias["C2"]])
    _poly(board, gnd, 0.6, pcbnew.F_Cu, [d1p[1], gnd_vias["D1"]])
    for point in gnd_vias.values():
        _via(board, _pt(*point), gnd)

    _poly(board, gnd, 0.6, pcbnew.B_Cu, [j1g, (3.2, j1g[1]), (3.2, 26.4), (42.4, 26.4)])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [u[1], (16.8, u[1][1]), (16.8, 26.4)])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [gnd_vias["C4"], (13.5, 26.4)])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [gnd_vias["C3"], (42.4, c3g[1]), (42.4, 26.4)])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [gnd_vias["C1"], (42.4, c1p[2][1])])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [gnd_vias["C2"], (c2p[2][0], 26.4)])
    _poly(board, gnd, 0.6, pcbnew.B_Cu, [gnd_vias["D1"], (d1p[1][0], 26.4)])


def _remove_pours(board) -> None:
    """Routed ground stays cleaner here than a pour around the DIP pads."""
    for zone in list(board.Zones()):
        board.Delete(zone)


def _add_labels(board) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            board.Delete(drawing)

    labels = (
        ("VIN", 8.4, 10.0),
        ("GND", 8.4, 12.5),
        ("LED", 12.0, 24.0),
        ("5V 555", 28.0, 27.8),
    )
    for text, x, y in labels:
        item = pcbnew.PCB_TEXT(board)
        item.SetText(text)
        item.SetLayer(pcbnew.F_SilkS)
        item.SetPosition(_pt(x, y))
        item.SetTextSize(pcbnew.VECTOR2I(_mm(1.0), _mm(1.0)))
        item.SetTextThickness(_mm(0.15))
        board.Add(item)


def main() -> None:
    pcb_path = apply_placement(BOARD_DIR)
    import pcbnew

    board = pcbnew.LoadBoard(str(pcb_path))
    _route(board)
    _remove_pours(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
