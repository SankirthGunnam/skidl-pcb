"""Finish the smoke board: placement, routing, ground pour, and labels.

Run with system python3 after generating the board:

    python3 boards/smoke/layout.py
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


def _pad(board, ref: str, number: str):
    footprint = board.FindFootprintByReference(ref)
    if footprint is None:
        raise SystemExit(f"Missing {ref}")
    pad = footprint.FindPadByNumber(number)
    if pad is None:
        raise SystemExit(f"Missing {ref} pad {number}")
    return pad


def _track(board, start, end, net, width_mm: float = 0.4) -> None:
    import pcbnew

    track = pcbnew.PCB_TRACK(board)
    track.SetStart(start)
    track.SetEnd(end)
    track.SetWidth(_mm(width_mm))
    track.SetLayer(pcbnew.F_Cu)
    track.SetNet(net)
    board.Add(track)


def _route(board) -> None:
    import pcbnew

    for track in list(board.GetTracks()):
        board.Delete(track)

    j1_vin = _pad(board, "J1", "1")
    j1_gnd = _pad(board, "J1", "2")
    r1_vin = _pad(board, "R1", "1")
    r1_mid = _pad(board, "R1", "2")
    d1_gnd = _pad(board, "D1", "1")
    d1_mid = _pad(board, "D1", "2")

    vin = j1_vin.GetNet()
    gnd = j1_gnd.GetNet()
    mid = r1_mid.GetNet()

    # VIN runs straight from the header to the resistor.
    _track(board, j1_vin.GetPosition(), r1_vin.GetPosition(), vin)

    # The resistor-to-LED net drops on the right side of both parts.
    right_x = max(r1_mid.GetPosition().x, d1_mid.GetPosition().x) + _mm(1.2)
    _track(board, r1_mid.GetPosition(), pcbnew.VECTOR2I(right_x, r1_mid.GetPosition().y), mid)
    _track(board, pcbnew.VECTOR2I(right_x, r1_mid.GetPosition().y), pcbnew.VECTOR2I(right_x, d1_mid.GetPosition().y), mid)
    _track(board, pcbnew.VECTOR2I(right_x, d1_mid.GetPosition().y), d1_mid.GetPosition(), mid)

    # GND leaves the lower header pin and enters the LED cathode from the left.
    left_x = min(d1_gnd.GetPosition().x, r1_vin.GetPosition().x) - _mm(1.2)
    _track(board, j1_gnd.GetPosition(), pcbnew.VECTOR2I(left_x, j1_gnd.GetPosition().y), gnd)
    _track(board, pcbnew.VECTOR2I(left_x, j1_gnd.GetPosition().y), pcbnew.VECTOR2I(left_x, d1_gnd.GetPosition().y), gnd)
    _track(board, pcbnew.VECTOR2I(left_x, d1_gnd.GetPosition().y), d1_gnd.GetPosition(), gnd)


def _remove_pours(board) -> None:
    """This board is fully routed on F.Cu. A pour only created a starved thermal."""
    for zone in list(board.Zones()):
        board.Delete(zone)


def _add_labels(board) -> None:
    import pcbnew

    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.F_SilkS and drawing.GetClass() == "PCB_TEXT":
            board.Delete(drawing)

    labels = (
        ("VIN", 1.6, 1.3),
        ("GND", 1.6, 10.6),
        ("LED", 14.5, 10.5),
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
    _route(board)
    _remove_pours(board)
    _add_labels(board)
    board.Save(str(pcb_path))
    print(f"Laid out {pcb_path}")


if __name__ == "__main__":
    main()
