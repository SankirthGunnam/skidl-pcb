"""Small reusable SKiDL blocks for KiCad 9 boards."""

from skidl import Interface, Net, Part, subcircuit

R_0805 = "Resistor_SMD:R_0805_2012Metric"
LED_0805 = "LED_SMD:LED_0805_2012Metric"
HEADER_1X02 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"


@subcircuit
def power_header_2pin(vin: Net, gnd: Net):
    """2-pin header. Pin 1 is the supply, pin 2 is ground."""
    header = Part(
        "Connector",
        "Conn_01x02_Pin",
        footprint=HEADER_1X02,
        value="PWR",
        tag="pwr_header",
    )
    header[1] += vin
    header[2] += gnd
    return Interface(vin=vin, gnd=gnd)


@subcircuit
def led_indicator(vin: Net, gnd: Net, resistor_value: str = "330", led_value: str = "LED"):
    """LED from the supply to ground through a series resistor.

    Device:LED pin 1 is the cathode and pin 2 is the anode.
    """
    resistor = Part("Device", "R", value=resistor_value, footprint=R_0805, tag="led_resistor")
    led = Part("Device", "LED", value=led_value, footprint=LED_0805, tag="led")
    vin += resistor[1]
    resistor[2] += led["A"]
    led["K"] += gnd
    return Interface(vin=vin, gnd=gnd)
