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
    resistor = _resistor(resistor_value, f"{tag}_r")
    led = Part("Device", "LED", value=led_value, footprint=LED_0805, tag=f"{tag}_led")
    anode += resistor[1]
    resistor[2] += led["A"]
    led["K"] += cathode


def _header(symbol: str, footprint: str, value: str, tag: str) -> Part:
    return Part("Connector", symbol, footprint=footprint, value=value, tag=tag)


def _relay_driver(gpio: Net, vin: Net, gnd: Net, contact_a: Net, contact_b: Net, tag: str) -> None:
    """Low-side NPN driver and normally-open dry contact."""
    base = _resistor("1k", f"{tag}_base")
    transistor = Part("Transistor_BJT", "MMBT2222A", footprint=SOT23, tag=f"{tag}_q")
    diode = Part("Diode", "1N4148W", footprint=SOD123, tag=f"{tag}_d")
    relay = Part("Relay", "Relay_SPDT", footprint=RELAY, value="JQC-3FF-5V", tag=f"{tag}_k")

    gpio += base[1]
    base[2] += transistor["B"]
    transistor["E"] += gnd
    transistor["C"] += relay["A2"]
    relay["A1"] += vin
    diode["A"] += relay["A2"]
    diode["K"] += vin
    relay["11"] += contact_a
    relay["14"] += contact_b
    relay["12"] += NC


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
    for pin_name in UNUSED_ESP32:
        mcu[pin_name] += NC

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
