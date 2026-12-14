"""Simple 555 astable timer.

5 V board that blinks an LED from a NE555P in astable mode.

Assumptions:
- Supply is 5 V on a 2-pin header. Pin 1 is VIN, pin 2 is GND.
- The onboard LED is the only load.
- RA is 10k, RB is 100k, and the timing capacitor is 10uF, so the LED
  blinks at about 0.7 Hz.

    .venv/bin/python -m skidl_pcb.generate boards/555-timer
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER, Part

R_0805 = "Resistor_SMD:R_0805_2012Metric"
C_0805 = "Capacitor_SMD:C_0805_2012Metric"
LED_0805 = "LED_SMD:LED_0805_2012Metric"
DIP8 = "Package_DIP:DIP-8_W7.62mm"
HEADER_1X02 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"


def _resistor(value: str, tag: str) -> Part:
    return Part("Device", "R", value=value, footprint=R_0805, tag=tag)


def _capacitor(value: str, tag: str) -> Part:
    return Part("Device", "C", value=value, footprint=C_0805, tag=tag)


def build() -> None:
    """Create the astable 555 blinker."""
    vin = Net("VIN")
    gnd = Net("GND")
    vin.drive = POWER
    gnd.drive = POWER

    # Header power has no power-output pin. These flags satisfy KiCad ERC
    # and have no footprint, so they are omitted from the PCB.
    for net, tag in ((vin, "vin_flag"), (gnd, "gnd_flag")):
        flag = Part("power", "PWR_FLAG", tag=tag)
        flag[1] += net

    power = Part(
        "Connector",
        "Conn_01x02_Pin",
        footprint=HEADER_1X02,
        value="PWR",
        tag="power",
    )
    power[1] += vin
    power[2] += gnd

    timing = Net("TIM")
    discharge = Net("DISCH")
    control = Net("CONT")
    output = Net("OUT")
    led_anode = Net("LED_A")

    timer = Part("Timer", "NE555P", footprint=DIP8, value="NE555P", tag="timer")
    timer[1] += gnd
    timer[2] += timing
    timer[3] += output
    timer[4] += vin
    timer[5] += control
    timer[6] += timing
    timer[7] += discharge
    timer[8] += vin

    bypass = _capacitor("100nF", "vcc_bypass")
    bypass[1] += vin
    bypass[2] += gnd

    control_cap = _capacitor("10nF", "ctrl_cap")
    control_cap[1] += control
    control_cap[2] += gnd

    ra = _resistor("10k", "ra")
    rb = _resistor("100k", "rb")
    ra[1] += vin
    ra[2] += discharge
    rb[1] += discharge
    rb[2] += timing

    timing_cap = _capacitor("10uF", "timing_cap")
    timing_cap[1] += timing
    timing_cap[2] += gnd

    led_resistor = _resistor("330", "led_r")
    led = Part("Device", "LED", value="LED", footprint=LED_0805, tag="led")
    led_resistor[1] += output
    led_resistor[2] += led_anode
    led["A"] += led_anode
    led["K"] += gnd
