"""Smoke board: 2-pin power header, series resistor, and LED.

This circuit exists to prove ERC, schematic, netlist, and PCB generation.
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER, Part

from blocks.common import led_indicator, power_header_2pin


def build() -> None:
    vin = Net("VIN")
    gnd = Net("GND")
    vin.drive = POWER
    gnd.drive = POWER

    # KiCad ERC treats GND and supply pins as undriven unless a power output
    # is present. These flags have no footprint and are omitted from the PCB.
    vin_flag = Part("power", "PWR_FLAG", tag="vin_flag")
    gnd_flag = Part("power", "PWR_FLAG", tag="gnd_flag")
    vin_flag[1] += vin
    gnd_flag[1] += gnd

    power_header_2pin(vin, gnd, tag="power")
    led_indicator(vin, gnd, resistor_value="330", led_value="LED", tag="status_led")
