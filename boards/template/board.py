"""Starting point for a new board.

Copy boards/template to boards/<name>, then add the circuit inside build().
Generated files are written to boards/<name>/kicad/.
Generate with:

    .venv/bin/python -m skidl_pcb.generate boards/<name>
"""

from skidl_pcb.env import configure_kicad

configure_kicad()

from skidl import Net, POWER


def build() -> None:
    """Create the circuit. Power nets are ready; add parts and connections here."""
    vin = Net("VIN")
    gnd = Net("GND")
    vin.drive = POWER
    gnd.drive = POWER

    # Add parts and connections here.
    # Unused pins must be connected to NC.
    _ = (vin, gnd)
