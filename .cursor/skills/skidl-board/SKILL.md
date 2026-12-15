---
name: skidl-board
description: Create a SKiDL board project and generate its KiCad schematic, netlist, and PCB. Use when making a new board, editing board.py, or regenerating boards/<name>/kicad.
---

# SKiDL board

Create the project and generate KiCad files. Placement and routing are a later step in `pcb-layout`.

## Project

1. Stay in `/home/sanki/skidl-pcb`.
2. If `boards/<name>/board.py` is missing, copy `boards/template` to `boards/<name>`.
3. `board.py` must call `configure_kicad()` before creating parts, and must define `build()`.
4. Keep generated output in `boards/<name>/kicad/`. Do not put board source in the project root.
5. `boards/<name>/board.py` is the circuit source. Do not treat the generated schematic or PCB as the source of truth.

## Schematic drawing

Draw the schematic so another engineer can follow the circuit without tracing a tangle of wires. ERC checks connectivity. The sheet still has to show intent.

1. Plan the reading order before placing symbols. Use the same functional names as the PCB groups, and leave space between blocks. A regulator stays with its input and output capacitors. A bypass capacitor sits beside the IC pin it serves. A button, LED, or connector stays with its support parts. Give each block a short heading. Neighbouring blocks may share one boundary line.
   - `s.panel(..., left_ports=..., right_ports=...)` takes **gap ranges along that edge** (for a vertical edge, `(y0, y1)` breaks), not wire coordinates. Passing a wire XY as a “port” can wipe most of the shared rule.
   - When blocks talk only by named stubs or labels, omit ports so the full shared edges stay drawn.
   - After generation, open the schematic SVG and confirm every shared panel edge is present (outer frame plus internal POWER/SENSORS/MCU/… separators). Missing vertical rules usually means bad ports.
2. Keep one A4 sheet when the circuit fits and remains readable at a normal zoom. Split by function only when one sheet would force cramped symbols or constant panning. Do not open a separate page for a lone connector.
3. Run signals from left to right. Put inputs and sources on the left, processing in the middle, and loads or outputs on the right. Draw the positive supply above the circuit it feeds, and the return below it. A boost or other exception still reads from input on the left to output on the right.
4. Use the KiCad library symbol for each part, and use that same symbol style for every part of that kind. Keep the symbol in its usual orientation when a flipped symbol would hide the part's function. Resistors, capacitors, and LEDs may rotate when that makes the local path clearer.
5. Place symbols, pins, and wires on the 50 mil grid so a wire meets a pin end. Keep at least one grid of space around symbols, fields, and labels. Align repeated parts and stubs.
6. Draw the local current path with wires: the regulator and its capacitors, the reset pull-up and switch, the LED and its resistor, and the bypass capacitor at the IC. Use a short named stub when the net leaves the block, when the same net fans out to many pins, or when a long wire would cross the sheet. A sheet where nearly every pin ends in a label is a netlist, not a drawing.
7. Name the nets that a reader or the PCB will need: power rails, reset, debug, buses, and connector signals. Keep names short and uppercase. Do not leave a named signal as an automatic `Net-(U1-Pad)` name when the pin has a real function.
8. Put a junction dot where wires connect. A crossing with no dot is not a connection. Cross wires only at right angles. Join four wires as two T junctions, not one four-way dot. Do not draw a hop to show a crossing.
9. Keep reference and value text horizontal and beside the part, clear of wires and pin names. Show the value. Add a short note only for a choice a reviewer would question, such as an LED current, a divider ratio, or a part that differs from the reference design.
10. Show every unused pin as unused. A no-connect mark is the usual drawing. If the circuit gives that pin its own net so the PCB keeps the pads separate, keep that electrical separation and still make the unused pin obvious on the sheet.
11. Fill the title block with the circuit name. Add a revision when the drawing is issued for review. Do not stamp a regeneration date; that is not a design revision.
12. After generation, export the sheet and inspect the whole page and the dense pin rows. Check signal flow, block spacing, junctions, labels, values, and unused pins. Then check ERC and the KiCad pin-to-net map.

For deliberately placed single-sheet designs, define `layout_schematic(s)` beside `build()` in `board.py`. `s.place`, `s.wire`, `s.label` and `s.panel` use 50 mil grid steps; `s.label` takes its net name from the actual pin. `boards/STM32-dev-baord/board.py` is a worked example. SKiDL still supplies the symbols and package assignments, and generation checks the pin groups KiCad actually exports before installing the drawing. Other boards retain the default SKiDL layout.

## Generate

From the project root:

```bash
.venv/bin/python -m skidl_pcb.generate boards/<name>
```

That command runs SKiDL ERC, writes the netlist and schematic with the venv Python, then uses system `python3` to write the PCB. `pcbnew` is not installed in the venv.

For a schematic-only change on a placed board, use `.venv/bin/python -m skidl_pcb.generate --electrical-only boards/<name>` to preserve the PCB. Export the schematic as SVG and inspect the whole sheet and the dense pin rows. For a drawing-only revision also compare KiCad-exported pin-to-net maps before/after, including one-pin nets, and check ERC.

Generation stops when SKiDL ERC reports errors. Fix `board.py` and generate again.

The generator marks a blank footprint as `:` and drops schematic-only parts, including references that start with `#`, before writing the PCB.

## After generation

- Confirm `boards/<name>/kicad/<name>.kicad_sch` and `boards/<name>/kicad/<name>.kicad_pcb` exist.
- Full generation replaces the PCB. Reapply placement and routing after a full regeneration; `--electrical-only` leaves it in place.
- Continue with `pcb-layout`, then `pcb-verify`.
