# ESP32 garage gate controller

5 V board with an ESP32-WROOM-32, ultrasonic and IR sensor headers, UART, and
separate open/close dry-contact relays.

The schematic is one A3 sheet with named functional blocks. The [floorplan](floorplan.svg)
shows the grid cells used for placement. Row and column numbers are for review only.

**Status:** regenerated under the current floorplan and schematic rules. The live
editor at http://127.0.0.1:8765/ will refresh views from the watchdog.

- Schematic: A3 sheet with full shared block rules (POWER / SENSORS / UART / MCU / BOOT / STATUS / relays)
- Floorplan: grid groups with single shared silk boundaries, open/close relay divider, rounded outline, M3 holes
- ERC: 0 SKiDL errors; KiCad reports 4 `pin_not_driven` on unused ESP32 ADC inputs and dangling `NC_` warnings
- DRC: 0 violations, 0 unconnected
- Track headings: all segments on 0°/45°/90°/135° (`python3 -m skidl_pcb.track_rules boards/Garage-door-sensor`)

Ready for manufacturing export when you want Gerbers.
