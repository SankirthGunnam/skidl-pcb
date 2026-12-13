---
name: pcb-circuit
description: Design or revise the electrical circuit for a SKiDL PCB board. Use when the user describes a board idea, asks for parts or connections, or when a circuit must be made electrically complete before generation or layout.
---

# PCB circuit

Turn the requested function into a circuit that can be generated and laid out in this project.

## Design

1. State the function, supply voltage, connectors, and loads from the user request. If a missing choice would change the circuit, use the smallest complete choice and say what was assumed.
2. Use symbols from `/usr/share/kicad/symbols` and footprints from `/usr/share/kicad/footprints`. Confirm the library, symbol, and footprint exist before writing them into `board.py`.
3. Give every PCB part a real footprint in `Library:Footprint` form. A blank footprint is schematic-only and will be omitted from the PCB.
4. Mark supply nets with `drive = POWER`.
5. Add a `power:PWR_FLAG` on each rail that has no power-output pin. KiCad ERC treats a header or regulator input as undriven without that flag. `PWR_FLAG` has no footprint and is omitted from the PCB.
6. Put the required support parts next to the function they serve:
   - input and output capacitors on a regulator
   - a bypass capacitor at each IC supply pin
   - reset pull-up and reset switch when the MCU needs them
   - a series resistor on each LED
   - a gate or base resistor, and a flyback diode, on a driven relay or inductive load
   - a divider or level shift when a higher-voltage signal enters a lower-voltage input
7. `Device:LED` pin 1 is the cathode and pin 2 is the anode. Connect the anode through the series resistor.
8. Record connector pin order in the circuit and keep that order in the later silkscreen labels.
9. Terminate every unused pin. Prefer the SKiDL no-connect `NC` from builtins. If several unused pins would land on one no-connect net, give each unused pin its own net so DRC does not treat them as connected.
10. Keep a module antenna or other keepout in the placement plan when the footprint requires clear area.

## Write-up

Write the circuit in `boards/<name>/board.py`. Reuse `blocks/common.py` only for a block that already matches the circuit. Then follow `skidl-board`.
