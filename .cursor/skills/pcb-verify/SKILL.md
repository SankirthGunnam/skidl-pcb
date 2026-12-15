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

Also inspect the exported schematic. The sheet should read left to right, with power above the return, named functional blocks, horizontal references and values, junction dots only on connected wires, and no four-way joins. Each used signal that matters to layout or debug should have a short net name. Unused pins should be visibly unused. The export must include the drawing sheet, and the title block in the lower-right corner must name the circuit. A heading drawn on the sheet does not replace that title block.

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

Generation installs the native KiCad rule `No acute track joints` beside the PCB. DRC checks the inside angle between connected tracks on the same copper layer; below 90° is an error. Both diagonal slopes are legal. The limit allows square T junctions, so also check that ordinary route bends use 45° changes of heading or smooth curves. Also check that every track segment that ends on a pad or via is horizontal or vertical; a diagonal entry into a node is not finished routing.

Also check the outline. Edge.Cuts uses rounded corners, and the board has the mounting holes from `placement.json`. A square outline or a missing mounting hole means the layout is not finished.

Check the front silkscreen, not the copper-only view: every functional cluster is enclosed and has a readable name inside. On a grid plan, neighbouring clusters share one boundary line. Compare the enclosed references with `placement.json` and the circuit. Check that populated parts, mounting hardware, and other silk do not obscure the legend, and that it is present in the front silkscreen Gerber.

The watchdog refreshes its own DRC and views after the PCB changes. Do not restart the editor for a normal layout change.

## Manufacturing

Export Gerbers and drill files only after DRC is clean:

```bash
mkdir -p boards/<name>/kicad/gerbers
kicad-cli pcb export gerbers boards/<name>/kicad/<name>.kicad_pcb --output boards/<name>/kicad/gerbers
kicad-cli pcb export drill boards/<name>/kicad/<name>.kicad_pcb --output boards/<name>/kicad/gerbers
```

In the final summary, name the board and report ERC errors, ERC warnings, DRC violations, and unconnected items.
