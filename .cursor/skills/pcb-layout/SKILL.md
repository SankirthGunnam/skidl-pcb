---
name: pcb-layout
description: Place and route a generated SKiDL PCB. Use when a board needs an outline, footprint placement, tracks, vias, copper pours, or silkscreen, or when a regenerated PCB must be finished again.
---

# PCB layout

Finish the generated PCB. Use system `python3`. Autorouting is not set up, and Java is not installed.

## Floorplan before placement

Start `placement.json` with functional `groups` and any fixed mechanical constraints, before assigning `parts` coordinates. Size the blocks from the selected KiCad footprint courtyards, allowing for routing, printed designators, labels, connector access and mounting hardware. With the generated PCB present, `python3 -m skidl_pcb.size_floorplan boards/<name>` writes `boards/<name>/floorplan-size.json` from those courtyards. It does not change the placement or the PCB. Treat that estimate as a starting size, then keep room for routing and connector access. Use the resulting rows and columns to choose the outline when no enclosure fixes it. Choose neighboring blocks by the paths between them: e.g. input → protection → regulator → load, or USB jack → ESD protection → interface. Do not divide a return plane along a functional boundary.

Run `python3 -m skidl_pcb.place boards/<name> --floorplan` to review `boards/<name>/floorplan.svg`. It does not need a generated PCB or footprint coordinates and does not change the board. When the plan has a grid, the preview numbers the columns `C1`, `C2`, … across the top and the rows `R1`, `R2`, … down the left, and it prints each group's cell, such as `R2 C1-C3`. Separate rows and columns with one line at each boundary. Those marks are for review only. They are not drawn on the manufactured silkscreen. Revise the zones if they force bad placement or routing. Then assign exact component positions. On a grid plan, the printed silkscreen uses that same table: one line at each row and column boundary, including the outer edge of the table. Do not draw a second frame beside a shared boundary.

## Placement

1. Generate the board before applying exact footprint positions. `boards/<name>/kicad/<name>.kicad_pcb` must exist for that step.
2. Write `boards/<name>/placement.json` with `outline`, `rules`, `parts`, and `groups`.
   - `outline` is a rectangle: `x`, `y`, `width`, `height`, in millimetres.
   - `outline.corner_radius` rounds the four corners. Use 2.0 mm when the board is large enough, and keep the radius below half the shorter side.
   - `outline.mounting_holes` lists each hole as `x`, `y`, and `drill`. Use a 3.2 mm M3 hole when the board has room, or a 2.2 mm M2 hole on a small board.
   - Put at least two mounting holes on the board, and use four corner holes when the outline has room.
   - Keep each hole edge at least 1.0 mm inside the outline, clear of the corner arc, and clear of courtyards and copper by at least the placement clearance.
   - `rules` sets `clearance` and `track_width`.
   - `parts` gives every PCB reference an `x`, `y`, and `rotation`.
   - `groups` maps each printed function name to `members` (references), a `cell`, and `label_at` (text centre `[x,y]` in mm). `grid.columns` and `grid.rows` are increasing divider coordinates in mm; `grid.gutter` is the clearance from a part or title to the shared boundary line. `cell` is `[row,column]` or `[row,column,row_span,column_span]`, starting at 1. Use `wrap_title: true` for narrow columns. A custom polygon `boundary` may replace `cell` for constrained shapes. Put each placed electrical part in exactly one group. An optional `reference_at` in a part moves its reference text without moving its pads.
3. Keep every footprint inside the outline with room for the courtyard, tracks, silkscreen, and mounting holes. Do not overlap courtyards.
4. Place by function:
   - connectors on the board edge, with the pin order from the circuit
   - regulator and its capacitors at the power entry
   - each bypass capacitor beside the supply pin it serves
   - the main IC where its nets can leave without crossing the power entry
   - relays, drivers, and other switching parts away from the MCU when the outline allows it
   - a module antenna keepout left clear of copper and other parts
   - group a USB connector with its protection and interface parts when USB is present; a rail connection alone does not make a local MCU bypass capacitor part of the power-entry group
   - reserve room for each group's boundary and visible title; keep these off pads, bodies, mounting hardware, pin legends, and other groups
5. On a small LED board, put the power header at one end and the resistor and LED parallel to each other. Use that arrangement only as the placement pattern. Leave `boards/smoke` unchanged unless the user asks to edit it.
6. Apply the placement:

```bash
python3 -m skidl_pcb.place boards/<name>
```

That command moves the footprints, redraws Edge.Cuts with the rounded corners, and places the mounting holes. It hides the mounting-hole reference text. It does not route.

## Routing

Write `boards/<name>/layout.py` and run it with system `python3`. Follow the finished boards in this repository:

1. Call `apply_placement`.
2. Delete existing tracks. Delete copper zones before drawing them again. Keep rule areas.
3. Route from actual pad positions. Look up each footprint and pad by reference and pad number.
4. Connect every pad that is not an intentional no-connect.
5. Route short local nets on `F.Cu`. Use `B.Cu` and through vias when a net must cross another net. Use 0.6 mm vias with a 0.3 mm drill unless the pad is too small for that via. Keep the via diameter at least 0.15 mm larger than the drill.
6. Use the placement track width for signals. Use a wider track for supply and ground. Keep clearance and track width at or above 0.15 mm.
7. Keep at least the placement clearance between different nets. Where the outline allows it, keep long parallel signal tracks about 2 to 3 track widths apart.
8. Every track segment must sit on a 0°, 45°, 90°, or 135° heading. Use 45° changes of heading or a smooth curve. Do not leave free-angle stubs from a pad to a via. Build elbows from **actual pad coordinates** (same X or Y as the pad) so corners are true 90°/45°, not 89.98° float errors that fail the acute-joint rule. A 45° left or right turn leaves a 135° inside angle; a diagonal that doubles back and leaves a 45° inside angle is a foldback — including a long run that overshoots a via then comes back along the same line. Shorten or move the adjoining segments to remove it. Chamfer a right-angle bend, using a diagonal at least twice the track width when there is room. At a branch, join the trunk without an acute wedge. After routing, run `python3 -m skidl_pcb.track_rules boards/<name>` and clear every off-grid heading before calling the layout done.
9. Keep each route short and direct. Put a bypass capacitor's supply and ground connections on short tracks beside the pin it serves.
10. Use as few vias as the route needs. Place each via on the same row or column as the pad it serves. Never put a via on a through-hole pad (switch stitches, connector pins). After placing vias, check they do not sit on another net's B.Cu run. When a signal changes layer beside a ground pour, place a ground via near that signal via so the return path stays short.
11. Keep copper at least the placement clearance inside the outline, and at least 0.2 mm from a routed board edge. Keep copper clear of mounting holes by at least hole radius + half track width + hole clearance; move long back-side horizontals inland rather than grazing a hole row.
12. Add a ground pour only when DRC stays clean. Keep the pour continuous, and do not route a signal across a gap in the ground copper. A pour that leaves a starved thermal is worse than routed ground.
13. Fill zones after the pour is drawn.
14. Preserve the generated functional legends on `F.Silkscreen`. Add short pin or polarity labels where useful; do not delete all front drawings or text when refreshing them. Keep silk at least 0.15 mm from pads and off the outline. Use text at least 1.0 mm high and strokes at least 0.15 mm wide. When one grid cell merges two schematic blocks (for example OPEN and CLOSE relays), draw one extra silk divider and keep both titles/captions readable.
15. Save the same `.kicad_pcb`. Full generation rewrites the PCB; run `layout.py` again after every full regenerate. Use `--electrical-only` when only the schematic drawing changed.

If the circuit is regenerated, run `layout.py` again. Placement and routing are not kept by generation.

## Done

Run `pcb-verify` before calling the layout finished.
