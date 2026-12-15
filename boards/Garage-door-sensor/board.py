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
    "SENSOR_VP",
    "SENSOR_VN",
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
    "IO34",
    "IO35",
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


def _led(anode: Net, cathode: Net, resistor_value: str, led_value: str, tag: str) -> None:
    mid = Net(f"{tag.upper()}_A")
    resistor = _resistor(resistor_value, f"{tag}_r")
    led = Part("Device", "LED", value=led_value, footprint=LED_0805, tag=f"{tag}_led")
    anode += resistor[1]
    resistor[2] += mid
    mid += led["A"]
    led["K"] += cathode


def _header(symbol: str, footprint: str, value: str, tag: str) -> Part:
    return Part("Connector", symbol, footprint=footprint, value=value, tag=tag)


def _relay_driver(gpio: Net, vin: Net, gnd: Net, contact_a: Net, contact_b: Net, tag: str) -> None:
    """Low-side NPN driver and normally-open dry contact."""
    base_net = Net(f"{tag.upper()}_BASE")
    coil_net = Net(f"{tag.upper()}_COIL")
    base = _resistor("1k", f"{tag}_base")
    transistor = Part("Transistor_BJT", "MMBT2222A", footprint=SOT23, tag=f"{tag}_q")
    diode = Part("Diode", "1N4148W", footprint=SOD123, tag=f"{tag}_d")
    relay = Part("Relay", "Relay_SPDT", footprint=RELAY, value="JQC-3FF-5V", tag=f"{tag}_k")

    gpio += base[1]
    base[2] += base_net
    base_net += transistor["B"]
    transistor["E"] += gnd
    transistor["C"] += coil_net
    coil_net += relay["A2"]
    relay["A1"] += vin
    diode["A"] += coil_net
    diode["K"] += vin
    relay["11"] += contact_a
    relay["14"] += contact_b
    # Keep the unused COM pad on its own net so DRC does not join unused pins.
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

    _led(vin, gnd, "1k", "PWR", "pwr")

    mcu = Part("RF_Module", "ESP32-WROOM-32", footprint=ESP32, tag="esp32")
    mcu["VDD"] += v33
    mcu["GND"] += gnd
    mcu["NC"] += NC
    # Give each unused pin its own net so DRC does not treat them as one net.
    for pin_name in UNUSED_ESP32:
        mcu[pin_name] += Net(f"NC_{pin_name.replace('/', '_')}")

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

    _led(status, gnd, "330", "STAT", "status")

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
    """Single A3 reading order. Coordinates are 50 mil grid steps."""
    from skidl_pcb.schematic import field

    field(s.sheet, "paper")[1] = "A3"
    s.title_block("ESP32 garage gate controller")
    s.text("ESP32-WROOM-32  /  Garage gate controller", (12, 12), 2.8, bold=True)
    s.text("5 V input   /   3.3 V logic   /   dry-contact relays", (170, 12), 1.65)

    # Neighbours share an edge so each block boundary is one line.
    # Ports are y-gaps along that shared edge (not wire xy). Blocks talk by
    # net labels here, so leave the full rules unbroken.
    s.panel("POWER", (10, 20, 78, 78))
    s.panel("SENSORS", (10, 78, 78, 148))
    s.panel("UART", (10, 148, 78, 198))
    s.panel("ESP32 MCU", (78, 20, 198, 148))
    s.panel("BOOT / EN", (78, 148, 138, 198))
    s.panel("STATUS LED", (138, 148, 198, 198))
    s.panel("OPEN RELAY", (198, 20, 290, 98))
    s.panel("CLOSE RELAY", (198, 98, 290, 198))

    def stub(pin: str, dx: float = 6, *, left: bool = False) -> None:
        x, y = s.point(pin)
        s.label(pin, (x - dx if left else x + dx, y), left=left)

    # Power enters on the left, regulates to 3.3 V, and lights a 5 V LED.
    # Device R/C pins are vertical; AMS1117 VI is left, VO right, GND below.
    s.place("J1", (16, 40), (12, 36), (12, 45))
    s.place("#FLG1", (28, 34), (26, 30), (28, 30))
    s.place("#FLG2", (28, 58), (26, 54), (28, 54))
    s.place("C1", (34, 47), (38, 46), (38, 48))
    s.place("C2", (34, 55), (38, 54), (38, 56))
    s.place("U1", (48, 40), (48, 32), (48, 34))
    s.place("C3", (64, 47), (68, 46), (68, 48))
    s.place("C4", (64, 55), (68, 54), (68, 56))
    s.place("R1", (34, 28), (30, 24), (30, 26))
    s.place("D1", (48, 28), (52, 24), (52, 26))
    s.wire("J1.1", (28, 40), (34, 40), "U1.3")
    s.wire("#FLG1.1", (28, 40))
    s.wire("C1.1", (34, 40))
    s.wire("C2.1", (34, 40))
    s.wire("U1.2", (64, 40), (72, 40))
    s.wire("C3.1", (64, 40))
    s.wire("C4.1", (64, 40))
    s.tag("U1.2", (72, 40))
    s.label("#FLG1.1", (32, 34))
    s.label("R1.1", (30, 25), left=True)
    s.wire("R1.2", (51, 31), "D1.2")
    s.label("D1.1", (41, 28), left=True)
    s.wire("J1.2", (20, 66), (28, 66), (34, 66), (48, 66), (64, 66), (72, 66))
    s.wire("#FLG2.1", (28, 66))
    s.wire("C1.2", (34, 66))
    s.wire("C2.2", (34, 66))
    s.wire("U1.1", (48, 66))
    s.wire("C3.2", (64, 66))
    s.wire("C4.2", (64, 66))
    s.tag("#FLG2.1", (72, 66))
    s.junction((28, 40), (34, 40), (64, 40), (28, 66), (34, 66), (48, 66), (64, 66))

    # Ultrasonic echo is divided to 3.3 V. IR is pulled high.
    s.place("J2", (18, 100), (14, 94), (14, 106))
    s.place("R5", (40, 105), (44, 104), (44, 106))
    s.place("R6", (40, 117), (44, 116), (44, 118))
    s.place("J3", (18, 132), (14, 127), (14, 136))
    s.place("R4", (40, 129), (44, 128), (44, 130))
    stub("J2.1")
    stub("J2.2")
    s.wire("J2.3", "R5.1")
    s.wire("R5.2", "R6.1")
    stub("R6.1", 8)
    stub("R6.2")
    stub("J2.4")
    stub("J3.1")
    s.wire("J3.2", "R4.2")
    stub("R4.2", 8)
    stub("R4.1", 8)
    stub("J3.3")
    s.junction((40, 102))

    # UART keeps the connector pin order with named stubs.
    s.place("J4", (18, 172), (14, 166), (14, 178))
    for pin in range(1, 5):
        stub(f"J4.{pin}")

    # ESP32 in the centre. Local bypass is drawn on VDD.
    s.place("U2", (138, 84), (148, 42), (148, 44))
    # C5 pin 1 sits on the VDD stub above the module.
    s.place("C5", (110, 59), (114, 58), (114, 60))
    s.text("VDD bypass", (86, 36))
    s.wire("C5.1", "U2.2")
    s.junction(s.point("U2.2"))
    stub("C5.1", 8)
    stub("C5.2")
    stub("U2.1", left=True)
    used = {
        "3": "EN",
        "25": "BOOT",
        "35": "UART_TX",
        "34": "UART_RX",
        "27": "US_TRIG",
        "28": "US_ECHO_3V3",
        "26": "IR_OUT",
        "30": "OPEN_DRV",
        "31": "CLOSE_DRV",
        "33": "STATUS",
    }
    for pin, caption in used.items():
        x, y = s.point(f"U2.{pin}")
        left = x < 138
        stub(f"U2.{pin}", left=left)
        s.text(caption, (x + (-16 if left else 10), y - 0.8), 1.0)
    for pin in (
        "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "16", "17",
        "18", "19", "20", "21", "22", "23", "24", "29", "36", "37",
    ):
        x, _ = s.point(f"U2.{pin}")
        stub(f"U2.{pin}", left=x < 138)
    s.no_connect("U2.32")

    # EN stays high with a pull-up and RC; BOOT has its own pull-up and switch.
    # R/C pins are vertical; SW pins are left/right.
    s.place("R2", (92, 164), (96, 160), (96, 162))
    s.place("C6", (106, 170), (110, 169), (110, 171))
    s.place("SW1", (124, 164), (124, 158), (124, 160))
    s.place("R3", (92, 184), (96, 180), (96, 182))
    s.place("SW2", (124, 184), (124, 178), (124, 180))
    stub("R2.1", 8)
    s.wire("R2.2", "C6.1")
    s.wire("C6.1", (120, 167), "SW1.1")
    stub("R2.2", 8)
    stub("C6.2")
    stub("SW1.2")
    stub("R3.1", 8)
    s.wire("R3.2", (120, 187), "SW2.1")
    stub("R3.2", 8)
    stub("SW2.2")
    s.junction((106, 167))

    # Status LED hangs off IO21. Keep the LED off the resistor pin-2 row so the
    # cathode stub cannot sit on the anode wire.
    s.place("R7", (152, 168), (148, 164), (148, 166))
    s.place("D2", (168, 175), (172, 171), (172, 173))
    stub("R7.1", left=True)
    s.wire("R7.2", (171, 171), "D2.2")
    stub("D2.1", left=True)

    def relay_block(prefix: str, y0: float) -> None:
        """GPIO -> base R -> NPN, coil on VIN with flyback, dry contact out."""
        r_ref, q_ref, d_ref, k_ref, j_ref = (
            f"R{8 if prefix == 'open' else 9}",
            f"Q{1 if prefix == 'open' else 2}",
            f"D{3 if prefix == 'open' else 4}",
            f"K{1 if prefix == 'open' else 2}",
            f"J{5 if prefix == 'open' else 6}",
        )
        s.place(r_ref, (214, y0), (218, y0 - 4), (218, y0 - 2))
        s.place(q_ref, (232, y0), (236, y0 - 4), (236, y0 - 2))
        s.place(d_ref, (232, y0 + 16), (236, y0 + 12), (236, y0 + 14))
        s.place(k_ref, (256, y0 + 8), (256, y0 - 4), (256, y0 - 2))
        s.place(j_ref, (278, y0 + 4), (282, y0), (282, y0 + 8))
        stub(f"{r_ref}.1", 8)
        # R pin2 is below the body; Q base is left of the transistor.
        s.wire(f"{r_ref}.2", (228, y0 + 3), f"{q_ref}.1")
        stub(f"{q_ref}.2")
        qc = s.point(f"{q_ref}.3")
        ka2 = s.point(f"{k_ref}.A2")
        s.wire(f"{q_ref}.3", (qc[0], ka2[1]), ka2)
        da = s.point(f"{d_ref}.2")
        s.wire(f"{d_ref}.2", (qc[0], da[1]), (qc[0], ka2[1]))
        stub(f"{d_ref}.1", left=True)
        stub(f"{k_ref}.A1", left=True)
        # Keep the unused COM stub off the NO-contact row so nets do not short.
        kx12, ky12 = s.point(f"{k_ref}.12")
        s.label(f"{k_ref}.12", (kx12, ky12 - 4), left=True)
        k11 = s.point(f"{k_ref}.11")
        k14 = s.point(f"{k_ref}.14")
        j1 = s.point(f"{j_ref}.1")
        j2 = s.point(f"{j_ref}.2")
        s.wire(f"{k_ref}.11", (j1[0], k11[1]), j1)
        s.wire(f"{k_ref}.14", (j2[0], k14[1]), (j2[0], j2[1]))
        s.junction((qc[0], ka2[1]))

    relay_block("open", 44)
    relay_block("close", 124)
