# STM32G030 development board

The schematic is one sheet: power enters on the left, the MCU is in the centre, and GPIO, the status LED, and SWD are on the right. Reset sits under the power block and connects to NRST. The [floorplan](floorplan.svg) shows the functional cells and the development row and column numbers. Columns run `C1` to `C5` from the power edge toward SWD, and rows run `R1` to `R3` from the top toward GPIO. Each row and column boundary is one line. Those numbers are for review and are not printed on the board. The [assembled top view](../../previews/STM32-dev-baord/pcb-3d-top.png) shows what the markings identify. Power enters on the left, SWD is on the right, and GPIO is accessible along the bottom. The MCU bypass capacitor sits beside U1, with both supply and return connected on the component side.

The finished outline is **53 × 33.2 mm**, with 2 mm corner radii. Its rectangular ordering area is 1,759.6 mm², down 31.1% from 2,552 mm² (58 × 44 mm). This is an area comparison, not a quoted price.

**Mechanical change:** the four 3.2 mm M3 holes now have a centre spacing of **43.3 × 22.8 mm** instead of 47.6 × 33.6 mm. Use the current drill file for an enclosure or fixture. The board is not finished: DRC still reports routing violations.

The twelve electrical footprints occupy about 329.2 mm² of courtyard area. That sum is not a board-size target: J3 alone needs a 26.49 mm long courtyard, and the design must also accommodate pin access, mounting screws, labels, and routing. The [placement plan](placement.json) is the source for component positions and grid cells.
