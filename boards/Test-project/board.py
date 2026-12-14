"""555 astable blinker test board.

5 V supply on a 2-pin header. The NE555 runs as an astable oscillator
and blinks an onboard LED at about 0.7 Hz.

Assumptions:
- 5 V input, pin 1 VIN, pin 2 GND
- NE555P in DIP-8
- R1 = 10k, R2 = 100k, C_timing = 10 uF
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER, Part

from blocks.common import power_header_2pin

R_0805 = "Resistor_SMD:R_0805_2012Metric"
C_0805 = "Capacitor_SMD:C_0805_2012Metric"
C_1210 = "Capacitor_SMD:C_1210_3225Metric"
LED_0805 = "LED_SMD:LED_0805_2012Metric"
DIP8 = "Package_DIP:DIP-8_W7.62mm"


def build() -> None:
    vin = Net("VIN")
    gnd = Net("GND")
    discharge = Net("DISCH")
    timing = Net("TIMING")
    control = Net("CTRL")
    output = Net("OUT")
    led_anode = Net("LED_A")

    vin.drive = POWER
    gnd.drive = POWER

    # Header and 555 power pins are not power outputs, so ERC needs flags.
    vin_flag = Part("power", "PWR_FLAG", tag="vin_flag")
    gnd_flag = Part("power", "PWR_FLAG", tag="gnd_flag")
    vin_flag[1] += vin
    gnd_flag[1] += gnd

    power_header_2pin(vin, gnd, tag="power")

    timer = Part(
        "Timer",
        "NE555P",
        footprint=DIP8,
        value="NE555P",
        tag="timer",
    )
    timer[1] += gnd
    timer[8] += vin
    timer[4] += vin  # reset held inactive
    timer[2] += timing  # trigger
    timer[6] += timing  # threshold
    timer[7] += discharge
    timer[5] += control
    timer[3] += output

    r_charge = Part("Device", "R", value="10k", footprint=R_0805, tag="r_charge")
    r_timing = Part("Device", "R", value="100k", footprint=R_0805, tag="r_timing")
    r_led = Part("Device", "R", value="330", footprint=R_0805, tag="r_led")

    vin += r_charge[1]
    r_charge[2] += discharge
    discharge += r_timing[1]
    r_timing[2] += timing

    c_timing = Part("Device", "C", value="10uF", footprint=C_1210, tag="c_timing")
    timing += c_timing[1]
    c_timing[2] += gnd

    c_ctrl = Part("Device", "C", value="10nF", footprint=C_0805, tag="c_ctrl")
    control += c_ctrl[1]
    c_ctrl[2] += gnd

    c_bypass = Part("Device", "C", value="100nF", footprint=C_0805, tag="c_bypass")
    vin += c_bypass[1]
    c_bypass[2] += gnd

    c_bulk = Part("Device", "C", value="10uF", footprint=C_1210, tag="c_bulk")
    vin += c_bulk[1]
    c_bulk[2] += gnd

    output += r_led[1]
    r_led[2] += led_anode

    led = Part("Device", "LED", value="LED", footprint=LED_0805, tag="led")
    led_anode += led["A"]
    led["K"] += gnd
