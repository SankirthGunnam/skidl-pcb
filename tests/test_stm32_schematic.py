"""Verify the drawing as a KiCad reader sees it, not just SKiDL in memory."""
import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


BOARD = "STM32-dev-baord"
ROOT = Path(__file__).resolve().parents[1]


def test_schematic_only_regeneration(tmp_path):
    board = tmp_path / BOARD
    board.mkdir()
    shutil.copyfile(ROOT / "boards" / BOARD / "board.py", board / "board.py")
    # KiCad 9 only uses the generated project-local sym-lib-table during ERC
    # when the adjacent project exists (as it does on a placed board).
    out = board / "kicad"
    out.mkdir()
    (out / f"{BOARD}.kicad_pro").write_text("{}")
    subprocess.run([sys.executable, "-m", "skidl_pcb.generate", "--electrical-only", str(board)],
                   cwd=ROOT, check=True)
    sch, = out.glob("*.kicad_sch")
    assert not list(out.glob("*.kicad_pcb"))

    def cli(*args):
        subprocess.run(["kicad-cli", "sch", *args, str(sch)], check=True)

    cli("export", "netlist", "--format", "kicadxml", "-o", str(tmp_path / "pins.xml"))
    nets = {n.get("name"): {f"{p.get('ref')}.{p.get('pin')}" for p in n.findall("node")}
            for n in ET.parse(tmp_path / "pins.xml").findall("nets/net")}
    # KiCad-exported map of the previous drawing, including named singleton
    # nets and unnamed wires. Equal pin-group counts alone can miss swaps.
    expected = {
        "VIN": {"C1.1", "J1.1", "U2.3"},
        "3V3": {"C2.1", "C3.1", "J2.1", "J3.1", "R1.1", "U1.4", "U2.2"},
        "GND": {"C1.2", "C2.2", "C3.2", "D1.1", "J1.2", "J2.4", "J3.10", "SW1.2", "U1.5", "U2.1"},
        "Net-(D1-A)": {"D1.2", "R2.2"},
        "Net-(U1-PA5)": {"U1.12", "R2.1"},
        "Net-(U1-NRST)": {"U1.6", "R1.2", "SW1.1"},
        "Net-(J2-Pin_2)": {"U1.18", "J2.2"},
        "Net-(J2-Pin_3)": {"U1.19", "J2.3"},
    }
    for jpin, (net, upin) in enumerate(zip(("PA0", "PA1", "PA2", "PA3", "PA4", "PA6", "PA9", "PA10"),
                                           (7, 8, 9, 10, 11, 13, 16, 17)), 2):
        expected[net] = {f"J3.{jpin}", f"U1.{upin}"}
    for name, pin in (("PB7_PB8", 1), ("PB9_PC14", 2), ("PC15", 3), ("PA7", 14),
                      ("PA8_PB0_PB1_PB2", 15), ("PB3_PB4_PB5_PB6", 20)):
        expected[f"NC_{name}"] = {f"U1.{pin}"}
    assert nets == expected

    cli("export", "svg", "--exclude-drawing-sheet", "-o", str(tmp_path))
    svg, = tmp_path.glob("*.svg")
    texts = {el.text for el in ET.parse(svg).findall(".//{*}text")}
    assert {"POWER", "STM32 MCU", "RESET", "STATUS LED", "SWD DEBUG", "GPIO",
            "J1", "J2", "J3", "SWCLK", "SWDIO", "NRST", "PA5 / LED"} <= texts
    cli("erc", "--severity-all", "--format", "json", "-o", str(tmp_path / "erc.json"))
    report = json.loads((tmp_path / "erc.json").read_text())
    for sheet in report["sheets"]:
        for violation in sheet["violations"]:
            assert (violation["severity"], violation["type"]) == ("warning", "global_label_dangling")
            assert all("NC_" in item["description"] for item in violation["items"])
