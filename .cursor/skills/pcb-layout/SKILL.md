---
name: pcb-layout
description: Place and route a generated SKiDL PCB. Use when a board needs an outline, footprint placement, tracks, vias, copper pours, or silkscreen, or when a regenerated PCB must be finished again.
---

# PCB layout

Finish the generated PCB. Use system `python3`. Autorouting is not set up, and Java is not installed.

## Placement

1. Generate the board first. `boards/<name>/kicad/<name>.kicad_pcb` must exist.
2. Write `boards/<name>/placement.json` with `outline`, `rules`, and `parts`.
   - `outline` is a rectangle: `x`, `y`, `width`, `height`, in millimetres.
   - `rules` sets `clearance` and `track_width`.
   - `parts` gives every PCB reference an `x`, `y`, and `rotation`.
3. Keep every footprint inside the outline with room for the courtyard, tracks, and silkscreen. Do not overlap courtyards.
4. Place by function:
   - connectors on the board edge, with the pin order from the circuit
   - regulator and its capacitors at the power entry
   - each bypass capacitor beside the supply pin it serves
   - the main IC where its nets can leave without crossing the power entry
   - relays, drivers, and other switching parts away from the MCU when the outline allows it
   - a module antenna keepout left clear of copper and other parts
5. On a small LED board, put the power header at one end and the resistor and LED parallel to each other. Use that arrangement only as the placement pattern. Leave `boards/smoke` unchanged unless the user asks to edit it.
6. Apply the placement:

```bash
python3 -m skidl_pcb.place boards/<name>
```

That command moves the footprints and redraws Edge.Cuts. It does not route.

## Routing

Write `boards/<name>/layout.py` and run it with system `python3`. Follow the finished boards in this repository:

1. Call `apply_placement`.
2. Delete existing tracks. Delete copper zones before drawing them again. Keep rule areas.
3. Route from actual pad positions. Look up each footprint and pad by reference and pad number.
4. Connect every pad that is not an intentional no-connect.
5. Route short local nets on `F.Cu`. Use `B.Cu` and through vias when a net must cross another net. The finished boards use 0.6 mm vias with a 0.3 mm drill.
6. Use the placement track width for signals. Use a wider track for supply and ground.
7. Keep at least the placement clearance between different nets.
8. Add a ground pour only when DRC stays clean. A pour that leaves a starved thermal is worse than routed ground.
9. Fill zones after the pour is drawn.
10. Replace front silkscreen text with short labels for connectors and functions. Keep that text off pads and off the outline.
11. Save the same `.kicad_pcb`.

If the circuit is regenerated, run `layout.py` again. Placement and routing are not kept by generation.

## Done

Run `pcb-verify` before calling the layout finished.
