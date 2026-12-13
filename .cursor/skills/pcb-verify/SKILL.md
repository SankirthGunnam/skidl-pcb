---
name: pcb-verify
description: Check a SKiDL board with KiCad ERC and DRC and export manufacturing files only after the board is clean. Use after generation, layout, or when the user asks whether a board is finished.
---

# PCB verify

A board is finished only when the intended connections are present and the checks below pass.

## Schematic

SKiDL ERC errors stop generation. After the schematic exists, run:

```bash
kicad-cli sch erc --severity-all --format json --output /tmp/<name>-erc.json boards/<name>/kicad/<name>.kicad_sch
```

Fix ERC errors in `board.py`, then generate and lay out the board again.

These generated warnings can remain when they are the only schematic warnings:

- library symbol mismatch on generated symbols
- empty footprint-library link on `PWR_FLAG`
- dangling label on a pin that was given its own unused-pin net

Any other ERC error, or a warning that shows a missing connection, must be fixed.

## PCB

```bash
kicad-cli pcb drc --severity-all --format json --output /tmp/<name>-drc.json boards/<name>/kicad/<name>.kicad_pcb
```

Read `violations` and `unconnected_items`. The board is clean only when both lists are empty. Fix clearance, overlap, outline, and unrouted pads in the layout, then run DRC again.

The watchdog refreshes its own DRC and views after the PCB changes. Do not restart the editor for a normal layout change.

## Manufacturing

Export Gerbers and drill files only after DRC is clean:

```bash
mkdir -p boards/<name>/kicad/gerbers
kicad-cli pcb export gerbers boards/<name>/kicad/<name>.kicad_pcb --output boards/<name>/kicad/gerbers
kicad-cli pcb export drill boards/<name>/kicad/<name>.kicad_pcb --output boards/<name>/kicad/gerbers
```

In the final summary, name the board and report ERC errors, ERC warnings, DRC violations, and unconnected items.
