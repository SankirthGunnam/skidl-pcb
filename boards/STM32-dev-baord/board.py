"""STM32G030F6 test board.

Minimum parts for a small development board: 5 V input, 3.3 V regulator,
decoupling, reset, SWD, GPIO header, and a status LED.
Generated files are written to boards/STM32-dev-baord/kicad/.
Generate with:

    .venv/bin/python -m skidl_pcb.generate boards/STM32-dev-baord
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER, Part

from blocks.common import power_header_2pin

R_0805 = "Resistor_SMD:R_0805_2012Metric"
C_0805 = "Capacitor_SMD:C_0805_2012Metric"
LED_0805 = "LED_SMD:LED_0805_2012Metric"
HEADER_1X04 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
HEADER_1X10 = "Connector_PinHeader_2.54mm:PinHeader_1x10_P2.54mm_Vertical"
SW_KMR2 = "Button_Switch_SMD:SW_Push_1P1T_NO_CK_KMR2"
MCU_TSSOP20 = "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm"
LDO_SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"


def build() -> None:
    """Create the circuit. Unused MCU pins are left as no-connects."""
    vin = Net("VIN")
    v33 = Net("3V3")
    gnd = Net("GND")
    nrst = Net("NRST")
    swdio = Net("SWDIO")
    swclk = Net("SWCLK")
    led = Net("LED")
    pa0 = Net("PA0")
    pa1 = Net("PA1")
    pa2 = Net("PA2")
    pa3 = Net("PA3")
    pa4 = Net("PA4")
    pa6 = Net("PA6")
    uart_tx = Net("PA9")
    uart_rx = Net("PA10")

    vin.drive = POWER
    v33.drive = POWER
    gnd.drive = POWER

    # Headers and the regulator input are not power outputs, so ERC needs flags.
    # The 3.3 V rail is driven by the regulator output pin.
    vin_flag = Part("power", "PWR_FLAG", tag="vin_flag")
    gnd_flag = Part("power", "PWR_FLAG", tag="gnd_flag")
    vin_flag[1] += vin
    gnd_flag[1] += gnd

    power_header_2pin(vin, gnd, tag="power")

    regulator = Part(
        "Regulator_Linear",
        "AMS1117-3.3",
        footprint=LDO_SOT223,
        value="AMS1117-3.3",
        ref="U2",
        tag="ldo",
    )
    regulator["VI"] += vin
    regulator["VO"] += v33
    regulator["GND"] += gnd

    c_vin = Part("Device", "C", value="10uF", footprint=C_0805, ref="C1", tag="c_vin")
    c_3v3 = Part("Device", "C", value="10uF", footprint=C_0805, ref="C2", tag="c_3v3")
    c_mcu = Part("Device", "C", value="100nF", footprint=C_0805, ref="C3", tag="c_mcu")
    c_vin[1] += vin
    c_vin[2] += gnd
    c_3v3[1] += v33
    c_3v3[2] += gnd
    c_mcu[1] += v33
    c_mcu[2] += gnd

    mcu = Part(
        "MCU_ST_STM32G0",
        "STM32G030F6Px",
        footprint=MCU_TSSOP20,
        value="STM32G030F6Px",
        ref="U1",
        tag="mcu",
    )
    mcu["VDD"] += v33
    mcu["VSS"] += gnd
    mcu["NRST"] += nrst
    mcu["PA0"] += pa0
    mcu["PA1"] += pa1
    mcu["PA2"] += pa2
    mcu["PA3"] += pa3
    mcu["PA4"] += pa4
    mcu["PA5"] += led
    mcu["PA6"] += pa6
    mcu["PA9/PA11"] += uart_tx
    mcu["PA10/PA12"] += uart_rx
    mcu["PA13"] += swdio
    mcu["PA14/PA15"] += swclk
    # Give each unused pin its own net so DRC does not treat them as one net.
    for pin_name in (
        "PA7",
        "PB7/PB8",
        "PB9/PC14",
        "PC15",
        "PA8/PB0/PB1/PB2",
        "PB3/PB4/PB5/PB6",
    ):
        mcu[pin_name] += Net(f"NC_{pin_name.replace('/', '_')}")

    r_nrst = Part("Device", "R", value="10k", footprint=R_0805, ref="R1", tag="r_nrst")
    r_nrst[1] += v33
    r_nrst[2] += nrst

    reset = Part("Switch", "SW_Push", value="RESET", footprint=SW_KMR2, ref="SW1", tag="reset")
    reset[1] += nrst
    reset[2] += gnd

    r_led = Part("Device", "R", value="330", footprint=R_0805, ref="R2", tag="r_led")
    status = Part("Device", "LED", value="LED", footprint=LED_0805, ref="D1", tag="led")
    led += r_led[1]
    r_led[2] += status["A"]
    status["K"] += gnd

    swd = Part(
        "Connector",
        "Conn_01x04_Pin",
        footprint=HEADER_1X04,
        value="SWD",
        ref="J2",
        tag="swd",
    )
    swd[1] += v33
    swd[2] += swdio
    swd[3] += swclk
    swd[4] += gnd

    gpio = Part(
        "Connector",
        "Conn_01x10_Pin",
        footprint=HEADER_1X10,
        value="GPIO",
        ref="J3",
        tag="gpio",
    )
    gpio[1] += v33
    gpio[2] += pa0
    gpio[3] += pa1
    gpio[4] += pa2
    gpio[5] += pa3
    gpio[6] += pa4
    gpio[7] += pa6
    gpio[8] += uart_tx
    gpio[9] += uart_rx
    gpio[10] += gnd


def layout_schematic(s) -> None:
    """Single A4 reading order. Coordinates are 50 mil grid steps."""
    s.title_block("STM32G030F6 development board")
    s.text("STM32G030F6  /  Development board", (12, 16), 2.8, bold=True)
    s.text("5 V input   /   3.3 V logic", (180, 16), 1.65)

    # Neighbours share an edge so each block boundary is one line.
    s.panel("POWER", (12, 24, 79, 64))
    s.panel("RESET", (12, 64, 79, 121), right_ports=[(71.5, 74.5)])
    s.panel("STM32 MCU", (79, 24, 165, 121),
            left_ports=[(71.5, 74.5)], right_ports=[(81.5, 84.5), (104.5, 109.5)])
    s.panel("GPIO", (165, 24, 221, 64))
    s.panel("STATUS LED", (165, 64, 221, 91), left_ports=[(81.5, 84.5)])
    s.panel("SWD DEBUG", (165, 91, 221, 121), left_ports=[(104.5, 109.5)])

    # J1 feeds U2 left to right. The capacitor returns and regulator ground
    # share one drawn rail; short vertical branches make every junction visible.
    s.place("J1", (16, 44), (17, 40), (17, 49))
    s.place("#FLG1", (25, 40), (23, 36), (25, 36))
    s.place("#FLG2", (25, 53), (23, 50), (25, 49))
    s.place("C1", (33, 50), (37, 49), (37, 51))
    s.place("U2", (46, 44), (46, 36), (46, 38))
    s.place("C2", (58, 50), (62, 49), (62, 51))
    s.wire("J1.1", (25, 44), (33, 44), "U2.3")
    s.wire("#FLG1.1", (25, 44))
    s.wire("C1.1", (33, 44))
    s.wire("U2.2", (58, 44), (66, 44))
    s.wire("C2.1", (58, 44))
    s.tag("U2.2", (66, 44))
    s.label("#FLG1.1", (29, 40))
    s.wire("J1.2", (21, 46), (21, 56), (25, 56), (33, 56),
           (46, 56), (58, 56), (66, 56))
    s.wire("#FLG2.1", (25, 56))
    s.wire("C1.2", (33, 56))
    s.wire("U2.1", (46, 56))
    s.wire("C2.2", (58, 56))
    s.tag("#FLG2.1", (66, 56))
    s.junction((25, 44), (33, 44), (58, 44), (25, 56), (33, 56), (46, 56), (58, 56))

    # Reset is normally pulled high; pushing SW1 takes it to ground.
    s.place("R1", (42, 84), (47, 83), (47, 85))
    s.place("SW1", (42, 104), (49, 103), (49, 105), angle=270)
    s.label("R1.1", (42, 77))
    s.wire("R1.2", (42, 93), "SW1.1")
    s.label("SW1.2", (42, 113))
    s.junction((42, 93))

    # U1's bypass is drawn directly on VDD. Named stubs match J3 pin order.
    s.place("U1", (122, 85), (132, 65), (132, 67))
    s.place("C3", (105, 54), (111, 53), (111, 55))
    s.text("VDD bypass", (87, 42))
    s.label("U1.4", (122, 47), (126, 47))
    s.wire("C3.1", (105, 47), (122, 47))
    s.junction((122, 47))
    s.label("C3.2", (105, 60), left=True)
    s.label("U1.5", (122, 110))
    s.wire((42, 93), (67, 93), (67, 73), "U1.6")
    s.text("NRST", (70, 71.9), 1.05)
    # The circuit deliberately names each isolated pad. A no-connect cross
    # here would silently rename these six nets in the KiCad netlist.
    for pin in (3, 20, 1, 2):
        x, y = s.point(f"U1.{pin}")
        s.label(f"U1.{pin}", (x - 3, y), left=True)
    for pin in (7, 8, 9, 10, 11, 13, 14, 15, 16, 17):
        x, y = s.point(f"U1.{pin}")
        s.label(f"U1.{pin}", (x + 3, y))

    s.place("J3", (184, 44), (177, 42), (177, 45))
    for pin in range(1, 11):
        _, y = s.point(f"J3.{pin}")
        s.label(f"J3.{pin}", (194, y))

    s.place("R2", (183, 83), (183, 76), (183, 78), angle=90)
    s.place("D1", (201, 83), (201, 76), (201, 78), angle=180)
    s.wire("U1.12", "R2.1")
    s.text("PA5 / LED", (169, 81.8), 1.05)
    s.wire("R2.2", "D1.2")
    s.label("D1.1", (210, 83))

    # Use real wires and plain captions for the three blocks tied to U1:
    # this preserves even KiCad's automatically assigned net names.
    s.place("J2", (202, 106), (209, 106), (209, 108.5), mirror_y=True)
    s.label("J2.1", (194, 104), left=True)
    s.wire("U1.18", (151, 95), (151, 106), "J2.2")
    s.wire("U1.19", (148, 97), (148, 108), "J2.3")
    s.text("SWDIO", (174, 105), 1.05)
    s.text("SWCLK", (174, 107), 1.05)
    s.label("J2.4", (194, 110), left=True)
