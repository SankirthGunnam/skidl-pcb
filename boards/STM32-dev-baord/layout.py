"""Finish the STM32 test board: placement, routing, and labels.

Run with system python3 after generating the board:

    python3 boards/STM32-dev-baord/layout.py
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


def _pt(x: float, y: float):
    import pcbnew

    return pcbnew.VECTOR2I(_mm(x), _mm(y))


def _xy(point) -> tuple[float, float]:
    return (_to_mm(point.x), _to_mm(point.y))


def _pad(board, ref: str, number: str):
    footprint = board.FindFootprintByReference(ref)
    if footprint is None:
        raise SystemExit(f"Missing {ref}")
    pad = footprint.FindPadByNumber(number)
    if pad is None:
        raise SystemExit(f"Missing {ref} pad {number}")
    return pad


def _pad_xy(board, ref: str, number: str) -> tuple[float, float]:
    return _xy(_pad(board, ref, number).GetPosition())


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
    track.SetStart(start if not isinstance(start, tuple) else _pt(*start))
    track.SetEnd(end if not isinstance(end, tuple) else _pt(*end))
    track.SetWidth(_mm(width_mm))
    track.SetLayer(pcbnew.F_Cu if layer is None else layer)
    track.SetNet(net)
    board.Add(track)


def _poly(board, points, net, width_mm: float = 0.25, layer=None) -> None:
    for start, end in zip(points, points[1:]):
        _track(board, start, end, net, width_mm, layer)


def _via(board, point, net) -> None:
    import pcbnew

    via = pcbnew.PCB_VIA(board)
    via.SetPosition(point if not isinstance(point, tuple) else _pt(*point))
    via.SetDrill(_mm(0.3))
    via.SetWidth(_mm(0.6))
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(net)
    board.Add(via)


def _clear_copper(board) -> None:
    for track in list(board.GetTracks()):
        board.Delete(track)
    for zone in list(board.Zones()):
        board.Delete(zone)


def _u2_tab(board):
    left = _pad(board, "U2", "2").GetPosition()
    for pad in board.FindFootprintByReference("U2").Pads():
        if pad.GetNumber() == "2" and pad.GetPosition().x > left.x:
            return pad.GetPosition()
    raise SystemExit("Missing U2 tab pad")


def _route(board) -> None:
    import pcbnew

    fcu = pcbnew.F_Cu
    bcu = pcbnew.B_Cu

    vin = _net(board, "VIN")
    v33 = _net(board, "3V3")
    gnd = _net(board, "GND")
    nrst = _net(board, "NRST")
    led = _net(board, "LED")
    led_a = _net(board, "N$1")
    swdio = _net(board, "SWDIO")
    swclk = _net(board, "SWCLK")

    j1_vin = _pad_xy(board, "J1", "1")
    j1_gnd = _pad_xy(board, "J1", "2")
    u2_gnd = _pad_xy(board, "U2", "1")
    u2_vo = _pad_xy(board, "U2", "2")
    u2_tab = _xy(_u2_tab(board))
    u2_vin = _pad_xy(board, "U2", "3")
    c1_vin = _pad_xy(board, "C1", "1")
    c1_gnd = _pad_xy(board, "C1", "2")
    c2_3v3 = _pad_xy(board, "C2", "1")
    c2_gnd = _pad_xy(board, "C2", "2")
    c3_3v3 = _pad_xy(board, "C3", "1")
    c3_gnd = _pad_xy(board, "C3", "2")
    mcu_3v3 = _pad_xy(board, "U1", "4")
    mcu_gnd = _pad_xy(board, "U1", "5")
    mcu_nrst = _pad_xy(board, "U1", "6")
    r1_3v3 = _pad_xy(board, "R1", "1")
    r1_nrst = _pad_xy(board, "R1", "2")
    r2_led = _pad_xy(board, "R2", "1")
    r2_a = _pad_xy(board, "R2", "2")
    d1_gnd = _pad_xy(board, "D1", "1")
    d1_a = _pad_xy(board, "D1", "2")
    j2_3v3 = _pad_xy(board, "J2", "1")
    j2_swdio = _pad_xy(board, "J2", "2")
    j2_swclk = _pad_xy(board, "J2", "3")
    j2_gnd = _pad_xy(board, "J2", "4")
    j3_3v3 = _pad_xy(board, "J3", "1")
    j3_gnd = _pad_xy(board, "J3", "10")

    # 5 V leaves the header on the left of the regulator, then feeds U2 and C1.
    _poly(board, [j1_vin, (6.40, 5.00), (6.40, u2_vin[1]), u2_vin], vin, 0.40, fcu)
    _poly(board, [(6.40, u2_vin[1]), (6.40, 12.80), (9.70, 12.80), (9.70, c1_vin[1]), c1_vin], vin, 0.40, fcu)

    # Ground uses the left edge on the front. Interior ground pads drop to a back spine.
    _poly(board, [j1_gnd, (2.00, j1_gnd[1]), (2.00, 3.10), (u2_gnd[0], 3.10), u2_gnd], gnd, 0.40, fcu)
    _poly(board, [(2.00, j1_gnd[1]), (2.00, c1_gnd[1]), c1_gnd], gnd, 0.40, fcu)
    _via(board, (2.00, c1_gnd[1]), gnd)
    _poly(board, [j2_gnd, (56.60, j2_gnd[1]), (56.60, 41.50), (2.00, 41.50)], gnd, 0.40, fcu)
    _poly(board, [(2.00, 41.50), (j3_gnd[0], 41.50), (j3_gnd[0], 40.40)], gnd, 0.40, fcu)
    _via(board, (j3_gnd[0], 40.40), gnd)
    _poly(board, [(j3_gnd[0], 40.40), j3_gnd], gnd, 0.40, fcu)
    _via(board, (2.00, 41.50), gnd)

    c2_gnd_via = (13.40, c2_gnd[1])
    _poly(board, [c2_gnd, c2_gnd_via], gnd, 0.30, fcu)
    _via(board, c2_gnd_via, gnd)
    _poly(
        board,
        [c2_gnd_via, (2.80, c2_gnd[1]), (2.80, 14.40), (2.00, c1_gnd[1]), (2.80, 41.60), (2.00, 41.50), (50.60, 41.60), (j3_gnd[0], 41.60), (j3_gnd[0], 40.40)],
        gnd,
        0.30,
        bcu,
    )

    c3_gnd_via = (c3_gnd[0], 6.40)
    _poly(board, [c3_gnd, c3_gnd_via], gnd, 0.30, fcu)
    _via(board, c3_gnd_via, gnd)
    _poly(board, [c3_gnd_via, (51.20, 6.40), (51.20, 35.20)], gnd, 0.30, bcu)
    _via(board, (51.20, 35.20), gnd)
    _poly(board, [(51.20, 35.20), (51.20, 41.50)], gnd, 0.30, fcu)

    mcu_gnd_via = (25.40, mcu_gnd[1])
    _poly(board, [mcu_gnd, mcu_gnd_via], gnd, 0.25, fcu)
    _via(board, mcu_gnd_via, gnd)
    _poly(board, [mcu_gnd_via, (25.40, 14.40), (2.80, 14.40)], gnd, 0.30, bcu)

    _poly(board, [(20.45, 29.00), (24.55, 29.00)], gnd, 0.30, fcu)
    sw_gnd_via = (22.50, 30.30)
    _poly(board, [(22.50, 29.00), sw_gnd_via], gnd, 0.30, fcu)
    _via(board, sw_gnd_via, gnd)
    _poly(board, [sw_gnd_via, (17.43, 30.30), (17.43, 35.20)], gnd, 0.30, bcu)
    _via(board, (17.43, 35.20), gnd)
    _poly(board, [(17.43, 35.20), (17.43, 41.50)], gnd, 0.30, fcu)

    d1_gnd_via = (36.90, d1_gnd[1])
    _poly(board, [d1_gnd, d1_gnd_via], gnd, 0.25, fcu)
    _via(board, d1_gnd_via, gnd)
    _poly(board, [d1_gnd_via, (36.90, 14.60), (49.60, 14.60), (49.60, 35.20), (51.20, 35.20)], gnd, 0.30, bcu)


    # Join both regulator output pads below the 5 V pin, then feed the 3.3 V loads.
    _poly(board, [u2_vo, (12.60, u2_vo[1]), (12.60, 12.30), (u2_tab[0], 12.30), u2_tab], v33, 0.40, fcu)
    _poly(board, [u2_tab, (18.80, 8.00), (18.80, c2_3v3[1]), c2_3v3], v33, 0.35, fcu)
    _poly(board, [(18.80, c3_3v3[1]), c3_3v3], v33, 0.30, fcu)
    _poly(board, [mcu_3v3, (26.80, mcu_3v3[1]), (26.80, 5.20), (18.80, 5.20), (18.80, 8.60)], v33, 0.25, fcu)
    _poly(board, [c2_3v3, (16.60, c2_3v3[1]), (16.60, 23.00), r1_3v3], v33, 0.30, fcu)
    _poly(board, [(18.80, 8.00), (18.80, 1.80), (j2_3v3[0], 1.80), j2_3v3], v33, 0.40, fcu)
    _poly(board, [(12.60, 12.30), (12.60, 13.60)], v33, 0.40, fcu)
    _via(board, (12.60, 13.60), v33)
    _poly(board, [(12.60, 13.60), (12.60, 1.40), (56.80, 1.40), (56.80, 36.55), (6.00, 36.55)], v33, 0.40, bcu)
    _via(board, (6.00, 36.55), v33)
    _poly(board, [(6.00, 36.55), j3_3v3], v33, 0.40, fcu)

    # Reset leaves the MCU on the back, then returns to the pull-up and switch.
    nrst_via_mcu = (26.00, mcu_nrst[1])
    nrst_via_r = (r1_nrst[0], 24.80)
    _poly(board, [mcu_nrst, nrst_via_mcu], nrst, 0.25, fcu)
    _via(board, nrst_via_mcu, nrst)
    _poly(board, [nrst_via_mcu, (26.00, 24.80), nrst_via_r], nrst, 0.25, bcu)
    _via(board, nrst_via_r, nrst)
    _poly(board, [nrst_via_r, r1_nrst, (r1_nrst[0], 27.40), (24.55, 27.40)], nrst, 0.25, fcu)
    _poly(board, [(20.45, 27.40), (24.55, 27.40)], nrst, 0.25, fcu)

    # Status LED stays below the SWD rows and left of the LED return.
    led_pad = _pad_xy(board, "U1", "12")
    _poly(board, [led_pad, (36.00, led_pad[1])], led, 0.20, fcu)
    _via(board, (36.00, led_pad[1]), led)
    _poly(board, [(36.00, led_pad[1]), (36.00, r2_led[1])], led, 0.20, bcu)
    _via(board, (36.00, r2_led[1]), led)
    _poly(board, [(36.00, r2_led[1]), r2_led], led, 0.20, fcu)
    _poly(board, [r2_a, (43.20, r2_a[1]), (43.20, d1_a[1]), d1_a], led_a, 0.25, fcu)

    # SWD runs to the right of the GPIO vias and into the header.
    swdio_pad = _pad_xy(board, "U1", "18")
    swclk_pad = _pad_xy(board, "U1", "19")
    _poly(board, [swclk_pad, (50.40, swclk_pad[1]), (50.40, 6.20), (54.40, 6.20), (54.40, j2_swclk[1]), j2_swclk], swclk, 0.25, fcu)
    _poly(board, [swdio_pad, (51.20, swdio_pad[1]), (51.20, j2_swdio[1]), j2_swdio], swdio, 0.25, fcu)

    # Left GPIO pins leave on the back and reach the header from above.
    left_gpio = (
        ("7", "PA0", "2", 25.20, 7.20, 34.00),
        ("8", "PA1", "3", 24.20, 9.60, 34.60),
        ("9", "PA2", "4", 23.20, 12.20, 35.20),
        ("10", "PA3", "5", 22.20, 14.80, 35.80),
    )
    for mcu_pin, net_name, header_pin, via_x, drop_x, channel_y in left_gpio:
        net = _net(board, net_name)
        pad = _pad_xy(board, "U1", mcu_pin)
        header = _pad_xy(board, "J3", header_pin)
        start = (via_x, pad[1])
        header_via = (header[0], channel_y)
        _poly(board, [pad, start], net, 0.20, fcu)
        _via(board, start, net)
        _poly(board, [start, (drop_x, pad[1]), (drop_x, channel_y), header_via], net, 0.25, bcu)
        _via(board, header_via, net)
        _poly(board, [header_via, header], net, 0.25, fcu)

    # Right GPIO pins detour around the LED, then drop on separate back columns.
    pa4 = _net(board, "PA4")
    pa4_pad = _pad_xy(board, "U1", "11")
    pa4_header = _pad_xy(board, "J3", "6")
    _poly(board, [pa4_pad, (34.60, pa4_pad[1]), (34.60, 23.60), (46.40, 23.60)], pa4, 0.20, fcu)
    _via(board, (46.40, 23.60), pa4)
    _poly(board, [(46.40, 23.60), (46.40, 31.00), (pa4_header[0], 31.00)], pa4, 0.25, bcu)
    _via(board, (pa4_header[0], 31.00), pa4)
    _poly(board, [(pa4_header[0], 31.00), pa4_header], pa4, 0.25, fcu)

    pa6 = _net(board, "PA6")
    pa6_pad = _pad_xy(board, "U1", "13")
    pa6_header = _pad_xy(board, "J3", "7")
    _poly(board, [pa6_pad, (36.80, pa6_pad[1]), (36.80, 20.70), (42.40, 20.70)], pa6, 0.20, fcu)
    _via(board, (42.40, 20.70), pa6)
    _poly(board, [(42.40, 20.70), (47.20, 20.70), (47.20, 31.80), (pa6_header[0], 31.80)], pa6, 0.25, bcu)
    _via(board, (pa6_header[0], 31.80), pa6)
    _poly(board, [(pa6_header[0], 31.80), pa6_header], pa6, 0.25, fcu)

    pa9 = _net(board, "PA9")
    pa9_pad = _pad_xy(board, "U1", "16")
    pa9_header = _pad_xy(board, "J3", "8")
    _poly(board, [pa9_pad, (48.00, pa9_pad[1])], pa9, 0.20, fcu)
    _via(board, (48.00, pa9_pad[1]), pa9)
    _poly(board, [(48.00, pa9_pad[1]), (48.00, 32.60), (pa9_header[0], 32.60)], pa9, 0.25, bcu)
    _via(board, (pa9_header[0], 32.60), pa9)
    _poly(board, [(pa9_header[0], 32.60), pa9_header], pa9, 0.25, fcu)

    pa10 = _net(board, "PA10")
    pa10_pad = _pad_xy(board, "U1", "17")
    pa10_header = _pad_xy(board, "J3", "9")
    _poly(board, [pa10_pad, (48.80, pa10_pad[1])], pa10, 0.20, fcu)
    _via(board, (48.80, pa10_pad[1]), pa10)
    _poly(board, [(48.80, pa10_pad[1]), (48.80, 33.40), (pa10_header[0], 33.40)], pa10, 0.25, bcu)
    _via(board, (pa10_header[0], 33.40), pa10)
    _poly(board, [(pa10_header[0], 33.40), pa10_header], pa10, 0.25, fcu)


def _add_labels(board) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            board.Delete(drawing)

    labels = (
        ("5V", 1.6, 2.4),
        ("GND", 1.6, 9.6),
        ("SWD", 49.4, 3.4),
        ("RST", 17.6, 28.2),
        ("LED", 39.5, 24.0),
        ("GPIO", 6.0, 41.4),
        ("STM32", 31.0, 22.8),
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
    import pcbnew

    pcb_path = apply_placement(BOARD_DIR)
    board = pcbnew.LoadBoard(str(pcb_path))
    _clear_copper(board)
    _route(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
