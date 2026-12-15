"""ESP32 garage gate controller.

5 V board that watches an ultrasonic or infrared sensor and pulses
separate open and close relay contacts.

    .venv/bin/python -m skidl_pcb.generate boards/Garage-door-sensor
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER, Part

import builtins

NC = builtins.NC

R_0805 = "Resistor_SMD:R_0805_2012Metric"
C_0805 = "Capacitor_SMD:C_0805_2012Metric"
LED_0805 = "LED_SMD:LED_0805_2012Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
SOD123 = "Diode_SMD:D_SOD-123"
SW_6MM = "Button_Switch_THT:SW_PUSH_6mm"
RELAY = "Relay_THT:Relay_SPDT_Hongfa_JQC-3FF_0XX-1Z"
ESP32 = "RF_Module:ESP32-WROOM-32"
HEADER_1X02 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"
HEADER_1X03 = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
HEADER_1X04 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"

UNUSED_ESP32 = (
    "IO2",
    "IO5",
    "IO12",
    "IO13",
    "IO14",
    "IO15",
    "IO22",
    "IO23",
    "IO25",
    "IO26",
    "IO27",
    "IO32",
    "IO33",
    "SDO/SD0",
    "SDI/SD1",
    "SHD/SD2",
    "SWP/SD3",
    "SCK/CLK",
    "SCS/CMD",
)


def _resistor(value: str, tag: str) -> Part:
    return Part("Device", "R", value=value, footprint=R_0805, tag=tag)


def _capacitor(value: str, tag: str) -> Part:
    return Part("Device", "C", value=value, footprint=C_0805, tag=tag)


def _led(anode: Net, cathode: Net, resistor_value: str, led_value: str, tag: str, series: str) -> None:
    resistor = _resistor(resistor_value, f"{tag}_r")
    led = Part("Device", "LED", value=led_value, footprint=LED_0805, tag=f"{tag}_led")
    mid = Net(series)
    anode += resistor[1]
    resistor[2] += mid
    mid += led["A"]
    led["K"] += cathode


def _header(symbol: str, footprint: str, value: str, tag: str) -> Part:
    return Part("Connector", symbol, footprint=footprint, value=value, tag=tag)


def _relay_driver(gpio: Net, vin: Net, gnd: Net, contact_a: Net, contact_b: Net, tag: str) -> None:
    """Low-side NPN driver and normally-open dry contact."""
    base = _resistor("1k", f"{tag}_base")
    transistor = Part("Transistor_BJT", "MMBT2222A", footprint=SOT23, tag=f"{tag}_q")
    diode = Part("Diode", "1N4148W", footprint=SOD123, tag=f"{tag}_d")
    relay = Part("Relay", "Relay_SPDT", footprint=RELAY, value="JQC-3FF-5V", tag=f"{tag}_k")

    coil = Net(f"{tag.upper()}_COIL")
    gpio += base[1]
    base[2] += transistor["B"]
    transistor["E"] += gnd
    transistor["C"] += coil
    coil += relay["A2"]
    relay["A1"] += vin
    diode["A"] += coil
    diode["K"] += vin
    relay["11"] += contact_a
    relay["14"] += contact_b
    relay["12"] += Net(f"NC_{tag.upper()}_12")


def build() -> None:
    """Create the garage gate controller circuit."""
    vin = Net("VIN")
    gnd = Net("GND")
    v33 = Net("3V3")
    vin.drive = POWER
    gnd.drive = POWER
    v33.drive = POWER

    for net, tag in ((vin, "vin_flag"), (gnd, "gnd_flag")):
        flag = Part("power", "PWR_FLAG", tag=tag)
        flag[1] += net

    power = _header("Conn_01x02_Pin", HEADER_1X02, "5V", "power")
    power[1] += vin
    power[2] += gnd

    regulator = Part("Regulator_Linear", "AMS1117-3.3", footprint=SOT223, tag="ldo")
    regulator["VI"] += vin
    regulator["GND"] += gnd
    regulator["VO"] += v33

    for value, rail, tag in (
        ("10uF", vin, "vin_bulk"),
        ("100nF", vin, "vin_bypass"),
        ("10uF", v33, "v33_bulk"),
        ("100nF", v33, "v33_bypass"),
        ("100nF", v33, "mcu_bypass"),
    ):
        cap = _capacitor(value, tag)
        cap[1] += rail
        cap[2] += gnd

    _led(vin, gnd, "1k", "PWR", "pwr", "PWR_LED")

    mcu = Part("RF_Module", "ESP32-WROOM-32", footprint=ESP32, tag="esp32")
    mcu["VDD"] += v33
    mcu["GND"] += gnd
    for pin_name in UNUSED_ESP32:
        unused = Net("NC_U2_" + pin_name.replace("/", "_"))
        mcu[pin_name] += unused
    mcu["NC"] += NC
    # Input-only pins have no internal pull resistor, so unused ones stay at ground.
    mcu["SENSOR_VP"] += gnd
    mcu["SENSOR_VN"] += gnd
    mcu["IO34"] += gnd
    mcu["IO35"] += gnd

    enable = Net("EN")
    boot = Net("BOOT")
    uart_tx = Net("UART_TX")
    uart_rx = Net("UART_RX")
    trig = Net("US_TRIG")
    echo = Net("US_ECHO")
    echo_div = Net("US_ECHO_3V3")
    ir_out = Net("IR_OUT")
    open_drive = Net("OPEN_DRV")
    close_drive = Net("CLOSE_DRV")
    status = Net("STATUS")
    gate_open_a = Net("OPEN_A")
    gate_open_b = Net("OPEN_B")
    gate_close_a = Net("CLOSE_A")
    gate_close_b = Net("CLOSE_B")

    mcu["EN"] += enable
    mcu["IO0"] += boot
    mcu["TXD0/IO1"] += uart_tx
    mcu["RXD0/IO3"] += uart_rx
    mcu["IO16"] += trig
    mcu["IO17"] += echo_div
    mcu["IO4"] += ir_out
    mcu["IO18"] += open_drive
    mcu["IO19"] += close_drive
    mcu["IO21"] += status

    en_pull = _resistor("10k", "en_pull")
    boot_pull = _resistor("10k", "boot_pull")
    ir_pull = _resistor("10k", "ir_pull")
    echo_series = _resistor("1k", "echo_series")
    echo_shunt = _resistor("2k", "echo_shunt")
    en_cap = _capacitor("100nF", "en_cap")

    v33 += en_pull[1]
    en_pull[2] += enable
    en_cap[1] += enable
    en_cap[2] += gnd

    v33 += boot_pull[1]
    boot_pull[2] += boot

    v33 += ir_pull[1]
    ir_pull[2] += ir_out

    echo += echo_series[1]
    echo_series[2] += echo_div
    echo_div += echo_shunt[1]
    echo_shunt[2] += gnd

    reset = Part("Switch", "SW_Push", footprint=SW_6MM, value="RESET", tag="reset")
    boot_sw = Part("Switch", "SW_Push", footprint=SW_6MM, value="BOOT", tag="boot")
    reset[1] += enable
    reset[2] += gnd
    boot_sw[1] += boot
    boot_sw[2] += gnd

    _led(status, gnd, "330", "STAT", "status", "STAT_LED")

    ultrasonic = _header("Conn_01x04_Pin", HEADER_1X04, "US", "ultrasonic")
    ultrasonic[1] += vin
    ultrasonic[2] += trig
    ultrasonic[3] += echo
    ultrasonic[4] += gnd

    infrared = _header("Conn_01x03_Pin", HEADER_1X03, "IR", "infrared")
    infrared[1] += v33
    infrared[2] += ir_out
    infrared[3] += gnd

    uart = _header("Conn_01x04_Pin", HEADER_1X04, "UART", "uart")
    uart[1] += v33
    uart[2] += uart_tx
    uart[3] += uart_rx
    uart[4] += gnd

    gate_open = _header("Conn_01x02_Pin", HEADER_1X02, "OPEN", "gate_open")
    gate_open[1] += gate_open_a
    gate_open[2] += gate_open_b
    gate_close = _header("Conn_01x02_Pin", HEADER_1X02, "CLOSE", "gate_close")
    gate_close[1] += gate_close_a
    gate_close[2] += gate_close_b

    _relay_driver(open_drive, vin, gnd, gate_open_a, gate_open_b, "open")
    _relay_driver(close_drive, vin, gnd, gate_close_a, gate_close_b, "close")


def layout_schematic(s) -> None:
    """Single-sheet reading order. Coordinates are 50 mil grid steps.

    Every branch is a wire vertex. A junction in the middle of a segment
    does not join the branch, and KiCad drops the rest of that segment.
    """
    s.title_block("ESP32 garage gate controller")
    s.text("ESP32 garage gate controller", (10, 8), 2.8, bold=True)
    s.text("5 V input   /   3.3 V logic   /   dry relay contacts", (78, 8), 1.65)

    s.panel("POWER", (8, 14, 62, 62))
    s.panel("SENSORS", (8, 62, 62, 118), right_ports=[(78, 102)])
    s.panel("ESP32", (62, 14, 148, 118), left_ports=[(78, 102)], right_ports=[(28, 40), (48, 60), (88, 104)])
    s.panel("CONTROLS", (148, 14, 196, 62), left_ports=[(28, 40)])
    s.panel("OPEN RELAY", (196, 14, 268, 66), left_ports=[(48, 60)])
    s.panel("CLOSE RELAY", (196, 66, 268, 118), left_ports=[(88, 104)])

    # Power enters on the left. The regulator and its capacitors stay together.
    s.place("J1", (14, 28), (10, 24), (10, 34))
    s.place("#FLG1", (22, 24), (20, 20), (22, 20))
    s.place("C1", (26, 36), (30, 34), (30, 37))
    s.place("C2", (32, 36), (36, 34), (36, 37))
    s.place("U1", (44, 28), (44, 22), (44, 24))
    s.place("C3", (54, 36), (58, 34), (58, 37))
    s.place("C4", (54, 46), (58, 44), (58, 47))
    s.place("#FLG2", (22, 54), (20, 56), (22, 56))
    s.place("R1", (26, 48), (26, 44), (26, 52), angle=90)
    s.place("D1", (34, 48), (34, 44), (34, 52), angle=180)

    s.wire("J1.1", (22, 28), (23, 28), (26, 28), (32, 28), "U1.3")
    s.wire("#FLG1.1", (22, 28))
    s.wire("R1.1", (23, 28))
    s.wire("C1.1", (26, 28))
    s.wire("C2.1", (32, 28))
    s.junction((22, 28), (23, 28), (26, 28), (32, 28))
    s.wire((32, 28), (32, 24))
    s.tag("J1.1", (32, 24))
    s.wire("U1.2", (54, 28), "C3.1", "C4.1")
    s.junction((54, 28), (54, 33))
    s.wire((54, 28), (58, 28))
    s.tag("U1.2", (58, 28))

    s.wire("J1.2", (20, 30), (20, 54), "#FLG2.1", (26, 54), (32, 54), (37, 54), (44, 54), (54, 54), (58, 54))
    s.wire("C1.2", (26, 54))
    s.wire("C2.2", (32, 54))
    s.wire("D1.1", (37, 54))
    s.wire("U1.1", (44, 54))
    s.wire("C3.2", "C4.2", (54, 54))
    s.junction((22, 54), (26, 54), (32, 54), (37, 54), (44, 54), (54, 49), (54, 54))
    s.tag("#FLG2.1", (58, 54))

    s.wire("R1.2", "D1.2")

    # Sensors and UART sit under the power entry, with the echo divider beside the header.
    s.place("J2", (14, 76), (10, 70), (10, 84))
    s.place("R5", (28, 74), (28, 70), (28, 78), angle=90)
    s.place("R6", (36, 80), (40, 79), (40, 82))
    s.place("J3", (14, 94), (10, 90), (10, 100))
    s.place("R4", (28, 100), (28, 96), (28, 104), angle=90)
    s.place("J4", (14, 110), (10, 106), (10, 116))

    s.label("J2.1", (22, 74))
    s.label("J2.2", (24, 76))
    s.wire("J2.3", (22, 78), (25, 78), "R5.1")
    s.wire("R5.2", (36, 74), "R6.1")
    s.junction((36, 77))
    s.tag("R5.2", (40, 74))
    s.wire("R5.2", (40, 74))
    s.wire("R6.2", (36, 86), (40, 86))
    s.tag("R6.2", (40, 86))
    s.label("J2.4", (22, 80), left=True)

    s.label("J3.1", (22, 92))
    s.label("R4.1", (22, 100), left=True)
    s.wire("J3.2", (20, 94), (20, 106), (34, 106), (34, 100), "R4.2")
    s.tag("J3.2", (34, 100))
    s.label("J3.3", (22, 96), left=True)

    s.label("J4.1", (22, 108))
    s.label("J4.2", (24, 110))
    s.label("J4.3", (24, 112))
    s.label("J4.4", (22, 114), left=True)

    # ESP32. Used pins leave on named stubs. Unused pins keep their own net names.
    s.place("U2", (104, 66), (96, 34), (108, 34))
    s.place("C5", (78, 28), (72, 26), (72, 30))
    s.label("U2.2", (104, 34))
    s.wire("C5.1", (78, 22), (84, 22))
    s.tag("C5.1", (84, 22))
    s.wire("C5.2", (78, 34), (84, 34))
    s.tag("C5.2", (84, 34))
    s.wire("U2.1", (104, 104))
    s.tag("U2.1", (104, 104))
    s.text("Unused pins keep separate NC nets", (78, 112), 1.15)

    s.label("U2.3", (86, 42), left=True)
    s.label("U2.25", (122, 42))
    s.label("U2.35", (122, 44))
    s.label("U2.34", (122, 48))
    s.label("U2.26", (122, 50))
    s.label("U2.27", (122, 62))
    s.label("U2.28", (122, 64))
    s.label("U2.30", (122, 66))
    s.label("U2.31", (122, 68))
    s.label("U2.33", (122, 70))
    s.label("U2.6", (122, 86))
    s.label("U2.7", (122, 88))
    s.label("U2.4", (86, 46), left=True)
    s.label("U2.5", (86, 48), left=True)

    for pin in ("U2.21", "U2.22", "U2.17", "U2.18", "U2.20", "U2.19"):
        x, y = s.point(pin)
        s.label(pin, (x - 4, y), left=True)
    for pin in (
        "U2.24", "U2.29", "U2.14", "U2.16", "U2.13", "U2.23",
        "U2.36", "U2.37", "U2.10", "U2.11", "U2.12", "U2.8", "U2.9",
    ):
        x, y = s.point(pin)
        s.label(pin, (x + 4, y))

    # Reset and boot are pulled up. Each switch returns its net to ground.
    s.place("R2", (158, 28), (162, 26), (162, 30))
    s.place("C6", (166, 28), (170, 26), (170, 30))
    s.place("SW1", (180, 32), (176, 28), (184, 28))
    s.place("R3", (158, 42), (162, 40), (162, 44))
    s.place("SW2", (180, 44), (176, 40), (184, 40))
    s.place("R7", (158, 50), (162, 48), (162, 52), angle=90)
    s.place("D2", (168, 50), (168, 46), (168, 54), angle=180)

    s.label("R2.1", (158, 22))
    s.wire("R2.2", (158, 36), (170, 36))
    s.wire("C6.1", (170, 25), (170, 36))
    s.wire("SW1.1", (170, 32), (170, 36))
    s.junction((170, 32), (170, 36))
    s.tag("R2.2", (162, 36))
    s.wire("C6.2", (166, 38), (172, 38))
    s.wire("SW1.2", (184, 38), (172, 38))
    s.junction((172, 38))
    s.tag("C6.2", (172, 38))

    s.label("R3.1", (158, 38))
    s.wire("R3.2", (158, 46), (176, 46), "SW2.1")
    s.junction((158, 46))
    s.tag("R3.2", (164, 46))
    s.wire("SW2.2", (184, 48), (188, 48))
    s.tag("SW2.2", (188, 48))

    s.label("R7.1", (152, 50), left=True)
    s.wire("R7.2", "D2.2")
    s.wire("D2.1", (171, 54), (176, 54))
    s.tag("D2.1", (176, 54))

    _relay_sheet(s, "K1", "Q1", "R8", "D3", "J5", 24)
    _relay_sheet(s, "K2", "Q2", "R9", "D4", "J6", 76)


def _relay_sheet(s, relay, transistor, resistor, diode, header, top) -> None:
    s.place(resistor, (206, top + 16), (206, top + 12), (206, top + 20), angle=90)
    s.place(transistor, (218, top + 16), (214, top + 10), (222, top + 10))
    s.place(diode, (232, top + 10), (232, top + 6), (232, top + 14))
    s.place(relay, (244, top + 24), (238, top + 14), (250, top + 14))
    s.place(header, (258, top + 28), (254, top + 22), (262, top + 34))

    s.label(f"{resistor}.1", (200, top + 16), left=True)
    s.wire(f"{resistor}.2", f"{transistor}.1")
    s.wire(f"{transistor}.2", (220, top + 24), (224, top + 24))
    s.tag(f"{transistor}.2", (224, top + 24))
    s.wire(f"{transistor}.3", (220, top + 8), (236, top + 8), (236, top + 10), (236, top + 30), (240, top + 30))
    s.wire(f"{diode}.2", (236, top + 10))
    s.junction((236, top + 10))
    s.wire(f"{diode}.1", (229, top + 4), (236, top + 4), (240, top + 4), (240, top + 18))
    s.junction((236, top + 4), (240, top + 4))
    s.tag(f"{diode}.1", (236, top + 4))
    x, y = s.point(f"{relay}.12")
    s.label(f"{relay}.12", (x + 3, y))
    s.wire(f"{relay}.11", (254, top + 30), (254, top + 28), (262, top + 28))
    s.wire(f"{relay}.14", (256, top + 18), (256, top + 30), (262, top + 30))

