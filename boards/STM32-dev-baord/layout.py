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


def _pad_xys(board, ref: str, number: str) -> list[tuple[float, float]]:
    footprint = board.FindFootprintByReference(ref)
    if footprint is None:
        raise SystemExit(f"Missing {ref}")
    pads = [_xy(pad.GetPosition()) for pad in footprint.Pads() if pad.GetNumber() == number]
    if not pads:
        raise SystemExit(f"Missing {ref} pad {number}")
    return pads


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

    # 5 V leaves the header, feeds the regulator, then the input capacitor.
    # The regulator pad is entered on a 45 degree segment and left on the other axis.
    _poly(
        board,
        [
            j1_vin,
            (6.00, j1_vin[1]),
            (6.80, 11.40),
            (6.80, 10.30),
            (7.60, 9.50),
            (10.05, 9.50),
            u2_vin,
        ],
        vin,
        0.40,
        fcu,
    )
    _poly(
        board,
        [u2_vin, (u2_vin[0], 12.80), (9.90, 13.75), (9.90, 17.20), (8.95, c1_vin[1]), c1_vin],
        vin,
        0.40,
        fcu,
    )

    # Ground uses a left front channel, then a back spine below the GPIO vias.
    gnd_via_left = (1.80, 9.80)
    _poly(
        board,
        [
            u2_gnd,
            (8.20, u2_gnd[1]),
            (7.40, u2_gnd[1] + 0.80),
            (7.40, 8.20),
            (6.60, 9.00),
            (2.60, 9.00),
            gnd_via_left,
        ],
        gnd,
        0.40,
        fcu,
    )
    _poly(
        board,
        [j1_gnd, (3.20, j1_gnd[1]), (2.40, 13.94), (2.40, 10.60), (1.80, 10.00), gnd_via_left],
        gnd,
        0.40,
        fcu,
    )
    c1_gnd_via = (6.20, 21.55)
    _poly(board, [c1_gnd, (6.20, c1_gnd[1]), c1_gnd_via], gnd, 0.30, fcu)
    _via(board, c1_gnd_via, gnd)
    _via(board, gnd_via_left, gnd)

    c2_gnd_via = (12.70, 21.55)
    _poly(board, [c2_gnd, (12.70, c2_gnd[1]), c2_gnd_via], gnd, 0.30, fcu)
    _via(board, c2_gnd_via, gnd)

    mcu_gnd_via = (22.40, 20.35)
    # Close the bypass loop on the component side; no second via or back-layer detour.
    _poly(board, [c3_gnd, (22.40, c3_gnd[1]), mcu_gnd_via], gnd, 0.25, fcu)
    _poly(board, [mcu_gnd, (22.40, mcu_gnd[1]), mcu_gnd_via], gnd, 0.20, fcu)
    _via(board, mcu_gnd_via, gnd)

    sw_gnd = _pad_xys(board, "SW1", "2")
    sw_gnd_top = min(sw_gnd, key=lambda point: point[1])
    sw_gnd_bot = max(sw_gnd, key=lambda point: point[1])
    sw_gnd_via = (43.70, 12.60)
    _poly(board, [sw_gnd_top, (sw_gnd_via[0], sw_gnd_top[1]), sw_gnd_via], gnd, 0.25, fcu)
    _poly(board, [sw_gnd_bot, (sw_gnd_via[0], sw_gnd_bot[1]), sw_gnd_via], gnd, 0.25, fcu)
    _via(board, sw_gnd_via, gnd)

    d1_gnd_via = (37.35, 31.20)
    _poly(board, [d1_gnd, (37.35, d1_gnd[1]), d1_gnd_via], gnd, 0.25, fcu)
    _via(board, d1_gnd_via, gnd)

    j2_gnd_via = (j2_gnd[0] + 2.20, j2_gnd[1])
    _poly(board, [j2_gnd, j2_gnd_via], gnd, 0.40, fcu)
    _via(board, j2_gnd_via, gnd)

    j3_gnd_via = (j3_gnd[0], 27.40)
    _poly(board, [j3_gnd_via, j3_gnd], gnd, 0.40, fcu)
    _via(board, j3_gnd_via, gnd)

    spine_y = 23.20
    _poly(
        board,
        [
            gnd_via_left,
            (1.80, 21.20),
            (3.00, spine_y),
            (47.20, spine_y),
            (48.40, 21.20),
            (j2_gnd_via[0], 21.20),
            j2_gnd_via,
        ],
        gnd,
        0.40,
        bcu,
    )
    _poly(board, [c1_gnd_via, (6.20, spine_y)], gnd, 0.30, bcu)
    _poly(board, [c2_gnd_via, (12.70, spine_y)], gnd, 0.30, bcu)
    _poly(board, [mcu_gnd_via, (22.40, spine_y)], gnd, 0.30, bcu)
    _poly(board, [sw_gnd_via, (43.70, 13.80), (51.70, 13.80), (51.70, spine_y), (47.20, spine_y)], gnd, 0.30, bcu)
    _poly(board, [d1_gnd_via, (37.35, 32.20), (51.70, 32.20), (51.70, spine_y)], gnd, 0.30, bcu)
    _poly(board, [j3_gnd_via, (j3_gnd_via[0], spine_y)], gnd, 0.40, bcu)

    # 3.3 V joins the regulator pads, then feeds the loads on the front and a back bus.
    _poly(
        board,
        [u2_vo, (12.60, u2_vo[1]), (13.40, 7.20), (16.20, 7.20), (17.00, u2_tab[1]), u2_tab],
        v33,
        0.40,
        fcu,
    )
    _poly(
        board,
        [
            u2_tab,
            (17.80, u2_tab[1]),
            (18.60, u2_tab[1]),
            (19.40, 8.80),
            (19.40, 9.20),
            (19.40, 16.20),
            (18.45, c2_3v3[1]),
            (17.20, c2_3v3[1]),
            c2_3v3,
        ],
        v33,
        0.35,
        fcu,
    )
    _poly(
        board,
        [
            (19.40, 9.20),
            (22.50, 9.20),
            (c3_3v3[0], 9.20 + (c3_3v3[0] - 22.50)),
            c3_3v3,
            (c3_3v3[0], 14.80),
            (c3_3v3[0] + mcu_3v3[1] - 14.80, mcu_3v3[1]),
            mcu_3v3,
        ],
        v33,
        0.25,
        fcu,
    )
    r1_3v3_via = (43.55, 7.21)
    _poly(board, [r1_3v3_via, r1_3v3], v33, 0.25, fcu)
    _via(board, r1_3v3_via, v33)
    v33_via_top = (16.35, 2.60)
    _poly(
        board,
        [(17.80, u2_tab[1]), (17.80, 4.05), v33_via_top],
        v33,
        0.40,
        fcu,
    )
    _via(board, v33_via_top, v33)

    j2_3v3_via = (46.20, 12.80)
    j3_3v3_via = (j3_3v3[0], 21.00)
    _poly(
        board,
        [
            v33_via_top,
            (16.35, 4.10),
            (8.60, 4.10),
            (8.60, 21.00),
            j3_3v3_via,
        ],
        v33,
        0.35,
        bcu,
    )
    _poly(
        board,
        [
            (8.60, 21.00),
            (8.60, 20.20),
            (50.85, 20.20),
            (50.85, 8.00),
            (43.55, 8.00),
            r1_3v3_via,
        ],
        v33,
        0.35,
        bcu,
    )
    _poly(board, [(50.85, 12.80), j2_3v3_via], v33, 0.35, bcu)
    _via(board, j2_3v3_via, v33)
    _poly(board, [j2_3v3_via, j2_3v3], v33, 0.40, fcu)
    _via(board, j3_3v3_via, v33)
    _poly(board, [j3_3v3_via, j3_3v3], v33, 0.40, fcu)

    # Reset leaves the MCU upward on the back, crosses above the top holes, and returns beside R1.
    nrst_via_mcu = (25.30, mcu_nrst[1])
    nrst_via_r = (39.15, r1_nrst[1])
    _poly(board, [mcu_nrst, nrst_via_mcu], nrst, 0.20, fcu)
    _via(board, nrst_via_mcu, nrst)
    _poly(
        board,
        [
            nrst_via_mcu,
            (25.30, 2.05),
            (26.10, 1.25),
            (38.35, 1.25),
            (39.15, 2.05),
            nrst_via_r,
        ],
        nrst,
        0.25,
        bcu,
    )
    _via(board, nrst_via_r, nrst)
    _poly(board, [nrst_via_r, r1_nrst], nrst, 0.25, fcu)
    sw_nrst = _pad_xys(board, "SW1", "1")
    sw_nrst_top = min(sw_nrst, key=lambda point: point[1])
    sw_nrst_bot = max(sw_nrst, key=lambda point: point[1])
    _poly(board, [r1_nrst, (38.40, r1_nrst[1]), (38.40, sw_nrst_top[1]), sw_nrst_top], nrst, 0.25, fcu)
    _poly(board, [sw_nrst_top, (38.40, sw_nrst_top[1]), (38.40, sw_nrst_bot[1]), sw_nrst_bot], nrst, 0.25, fcu)

    # Status LED crosses on the back so the front GPIO drops stay clear.
    led_pad = _pad_xy(board, "U1", "12")
    led_via_mcu = (35.20, led_pad[1])
    led_via_r2 = (40.40, 25.40)
    _poly(board, [led_pad, led_via_mcu], led, 0.25, fcu)
    _via(board, led_via_mcu, led)
    _poly(board, [led_via_mcu, (35.20, 21.15), (40.40, 21.15), led_via_r2], led, 0.25, bcu)
    _via(board, led_via_r2, led)
    _poly(board, [led_via_r2, (40.40, 25.95), (39.70, r2_led[1]), r2_led], led, 0.25, fcu)
    _poly(
        board,
        [r2_a, (42.40, r2_a[1]), (43.10, 27.05), (43.10, 28.65), (42.40, d1_a[1]), d1_a],
        led_a,
        0.25,
        fcu,
    )

    # SWDIO crosses on the back. SWCLK stays on its own back channel.
    swdio_pad = _pad_xy(board, "U1", "18")
    swclk_pad = _pad_xy(board, "U1", "19")
    swdio_via_mcu = (35.50, swdio_pad[1])
    swdio_via_j2 = (45.80, j2_swdio[1])
    _poly(board, [swdio_pad, swdio_via_mcu], swdio, 0.25, fcu)
    _via(board, swdio_via_mcu, swdio)
    _poly(
        board,
        [swdio_via_mcu, (35.50, 18.90), (44.40, 18.90), (44.40, 15.34), swdio_via_j2],
        swdio,
        0.25,
        bcu,
    )
    _via(board, swdio_via_j2, swdio)
    _poly(board, [swdio_via_j2, j2_swdio], swdio, 0.25, fcu)
    swclk_via_mcu = (35.40, 13.20)
    swclk_via_j2 = (j2_swclk[0] - 1.40, j2_swclk[1])
    _poly(board, [swclk_pad, (34.80, swclk_pad[1]), (35.40, 13.625), swclk_via_mcu], swclk, 0.20, fcu)
    _via(board, swclk_via_mcu, swclk)
    _poly(
        board,
        [
            swclk_via_mcu,
            (35.40, 9.40),
            (36.20, 8.60),
            (44.20, 8.60),
            (45.00, 9.40),
            (45.00, 17.08),
            swclk_via_j2,
        ],
        swclk,
        0.25,
        bcu,
    )
    _via(board, swclk_via_j2, swclk)
    _poly(board, [swclk_via_j2, j2_swclk], swclk, 0.25, fcu)

    # Left GPIO escapes left of the MCU. Each net keeps its own column and
    # channel, and every bend turns 45 degrees toward the header.
    left_gpio = (
        ("7", "PA0", "2", 23.70, 21.30),
        ("8", "PA1", "3", 24.60, 22.05),
        ("9", "PA2", "4", 25.50, 22.80),
        ("10", "PA3", "5", 26.40, 23.55),
    )
    for mcu_pin, net_name, header_pin, column, channel in left_gpio:
        net = _net(board, net_name)
        pad = _pad_xy(board, "U1", mcu_pin)
        header = _pad_xy(board, "J3", header_pin)
        _poly(
            board,
            [
                pad,
                (column + 0.55, pad[1]),
                (column, pad[1] + 0.55),
                (column, channel - 0.55),
                (column - 0.55, channel),
                (header[0] + 0.55, channel),
                (header[0], channel + 0.55),
                header,
            ],
            net,
            0.25,
            fcu,
        )

    # Right GPIO escapes to the right, drops clear of the MCU, then returns
    # left on separate channels above the header.
    right_gpio = (
        ("11", "PA4", "6", 36.00, 22.30),
        ("13", "PA6", "7", 36.75, 23.05),
        ("16", "PA9", "8", 37.50, 23.80),
        ("17", "PA10", "9", 38.25, 24.55),
    )
    for mcu_pin, net_name, header_pin, column, channel in right_gpio:
        net = _net(board, net_name)
        pad = _pad_xy(board, "U1", mcu_pin)
        header = _pad_xy(board, "J3", header_pin)
        _poly(
            board,
            [
                pad,
                (column - 0.55, pad[1]),
                (column, pad[1] + 0.55),
                (column, channel - 0.55),
                (column - 0.55, channel),
                (header[0] + 0.55, channel),
                (header[0], channel + 0.55),
                header,
            ],
            net,
            0.25,
            fcu,
        )


def _add_labels(board) -> None:
    import pcbnew

    # Keep the functional legends and any independent board annotations.
    old_labels = {"5V", "GND", "SWD", "RST", "LED", "GPIO", "STM32"}
    for drawing in list(board.GetDrawings()):
        if (drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT"
                and not drawing.GetParentGroup() and drawing.GetText() in old_labels):
            board.Delete(drawing)

    labels = (
        ("5V", 8.60, 11.40),
        ("GND", 8.80, 14.60),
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
