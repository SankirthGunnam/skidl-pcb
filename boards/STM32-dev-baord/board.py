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
