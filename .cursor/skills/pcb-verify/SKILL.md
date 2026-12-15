---
name: pcb-verify
description: Check a SKiDL board with KiCad ERC and DRC and export manufacturing files only after the board is clean. Use after generation, layout, or when the user asks whether a board is finished.
---

# PCB verify

A board is finished only when the intended connections are present and the release checks pass. These checks apply to every project, not only the board that discovered them.

## One command

```bash
python3 -m skidl_pcb.verify boards/<name>
python3 -m skidl_pcb.verify boards/<name> --export-gerbers
```

That runs, in order:

1. KiCad schematic ERC
2. Schematic panel section lines (`panel_rules` / `panels.json`)
3. KiCad PCB DRC (violations and unconnected)
4. Track headings (`track_rules` — every segment on 0°/45°/90°/135°)
5. Mechanical plan: rounded outline + mounting holes + every part in a functional group
6. Front silk group titles matching `placement.json`

`--export-gerbers` writes Gerbers and drill files only when every check is clean. Do not export manufacturing files by hand while verify fails.

The live watchdog merges heading findings into DRC and panel findings into ERC so the app status matches this gate.

## Schematic

SKiDL ERC errors stop generation. Fix ERC errors in `board.py`, then generate and lay out again.

Also inspect the exported schematic. The sheet should read left to right, with power above the return, named functional blocks, horizontal references and values, junction dots only on connected wires, and no four-way joins. Each used signal that matters to layout or debug should have a short net name. Unused pins should be visibly unused. The title block should name the circuit. Confirm the panel rules are complete: shared edges between functional blocks must be visible; a nearly empty frame with missing vertical separators means `left_ports`/`right_ports` were mis-specified.

These KiCad ERC items do not block `skidl_pcb.verify` when they are the only findings:

- `pin_not_driven` on unused MCU inputs kept on private `NC_*` nets
- dangling / similar labels on those unused-pin nets
- library symbol mismatch on generated symbols
- empty footprint-library link on `PWR_FLAG`

Any other ERC error, or a warning that shows a missing real connection, must be fixed.

## PCB

Generation installs the native KiCad rule `No acute track joints`. DRC checks the inside angle between connected tracks; below 90° is an error. Also require every copper segment to use a 0° / 45° / 90° / 135° heading.

Also check the outline: Edge.Cuts uses rounded corners, and the board has the mounting holes from `placement.json`. Check the front silkscreen: every functional cluster is enclosed and named; neighbouring clusters share one boundary line.

The watchdog refreshes DRC, ERC, and views within a couple of seconds after the schematic or PCB changes. It writes `.watch/<name>/` and mirrors into `previews/<name>/`. Export SVG for every view KiCad can plot as SVG; PNG only when SVG is impossible (raytraced angled 3D). Do not restart the editor for a normal layout change.

## Manufacturing

Use `python3 -m skidl_pcb.verify boards/<name> --export-gerbers` after verify is clean. In the final summary, name the board and report each verify section.
