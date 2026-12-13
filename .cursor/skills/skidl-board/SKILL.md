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

## Generate

From the project root:

```bash
.venv/bin/python -m skidl_pcb.generate boards/<name>
```

That command runs SKiDL ERC, writes the netlist and schematic with the venv Python, then uses system `python3` to write the PCB. `pcbnew` is not installed in the venv.

Generation stops when SKiDL ERC reports errors. Fix `board.py` and generate again.

The generator marks a blank footprint as `:` and drops schematic-only parts, including references that start with `#`, before writing the PCB.

## After generation

- Confirm `boards/<name>/kicad/<name>.kicad_sch` and `boards/<name>/kicad/<name>.kicad_pcb` exist.
- Generation replaces the PCB. Reapply placement and routing after every regeneration.
- Continue with `pcb-layout`, then `pcb-verify`.
