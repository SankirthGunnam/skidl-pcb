# SKiDL PCB project

Describe a board in Python with SKiDL 3.0, then generate a KiCad 9 netlist, schematic, and PCB.

Shared code stays at the project root. Each board keeps its own source and generated files:

```text
skidl_pcb/          shared generator
blocks/             reusable circuit blocks
boards/<name>/
  board.py          circuit for this board
  kicad/            generated netlist, schematic, PCB, logs
```

SKiDL writes connectivity and footprints. A finished board still needs placement, an Edge.Cuts outline, routing, copper pours, and DRC in KiCad. Gerber and drill export come after that.

Cursor follows the project rule in `.cursor/rules/skidl-pcb.mdc` and the skills in `.cursor/skills/`. Those skills cover the circuit, SKiDL generation, PCB layout, and the ERC and DRC checks. Editor Chat tells the Cursor agent to read them before board work.

## Setup

KiCad 9 must be installed. This project uses:

- symbols: `/usr/share/kicad/symbols`
- footprints: `/usr/share/kicad/footprints`
- `pcbnew` from the system `python3`
- `.venv` Python for ERC, the netlist, the schematic, and the FastAPI editor

The live editor is a FastAPI app served by Uvicorn. The viewer is a React app in `frontend/`. `npm run build` writes the page FastAPI serves from `skidl_pcb/web/`. The layout is mobile-first, and the phone screen opens on the board drawing.

Chat uses the local Cursor agent when that program is installed. Otherwise it uses the Cursor Cloud Agents API when `SKIDL_CURSOR_API_KEY` is set. The key stays on the server. Optional `SKIDL_CURSOR_REPO` and `SKIDL_CURSOR_REF` choose the GitHub repository and branch the cloud agent edits. The defaults are `https://github.com/SankirthGunnam/skidl-pcb` and `main`.

```bash
cd /path/to/skidl-pcb
./tools/setup.sh
```

That script creates `.venv`, installs `requirements-dev.txt`, installs this package in editable mode, and builds the React viewer when npm is available. The same steps by hand:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install -e .
npm --prefix frontend install
npm --prefix frontend run build
```

Python 3.12 needs venv support. On Debian or Ubuntu that package is `python3-venv`.

## Add a board

Create a project in the editor, or copy the template:

```bash
cp -r boards/template boards/<name>
```

Edit `boards/<name>/board.py`, then generate that board. Do not put board files in the project root.

## Generate a board

```bash
.venv/bin/python -m skidl_pcb.generate boards/smoke
```

That command:

1. Builds the circuit from `boards/<name>/board.py`
2. Runs SKiDL ERC
3. Writes the netlist, schematic, KiCad project, and library tables into `boards/<name>/kicad/`
4. Re-runs system `python3` to write the `.kicad_pcb`, because `pcbnew` is not installed in the venv

A board can define `layout_schematic(drawing)` to place the generated symbols for reading. Draw the sheet for a person: signals left to right, supply above return, named blocks, short net names, and junction dots only where wires connect. `--electrical-only` writes the schematic and netlist and leaves an existing PCB unchanged.

Check the schematic with:

```bash
kicad-cli sch erc --severity-all boards/smoke/kicad/smoke.kicad_sch
```

`boards/smoke` is a pipeline check: a 2-pin header, one 0805 resistor, and one 0805 LED.

## Place a board

Floorplan first: list the functional groups and mechanical constraints before deciding individual footprint coordinates. With the generated (even unplaced) KiCad footprints available, run `python3 -m skidl_pcb.size_floorplan boards/<name>` to estimate group and board dimensions. Reserve room for routing, connector access, assembly, mounting hardware, and readable legends. The packed estimate is a starting point, not proof the board will route. A smaller area also does not necessarily mean a lower price within one fabrication price tier.

Set the chosen outline and zones in `placement.json`. `python3 -m skidl_pcb.place boards/<name> --floorplan` writes `boards/<name>/floorplan.svg` from the plan without changing or requiring a PCB. A grid plan numbers columns `C1`, `C2`, … and rows `R1`, `R2`, … on that preview, draws one line at each row and column boundary on the preview and on the printed silkscreen, and names each group cell, such as `R1 C1-C2`. Use those names when asking to move a block. The numbers stay off the manufactured board. The live editor shows the same drawing as **Floorplan**. Once the zones make sense, fill in `parts` and run placement.

Each board keeps its placement in `boards/<name>/placement.json`: outline, design rules, and the position of every reference. The outline can set `corner_radius` and `mounting_holes`. `python3 -m skidl_pcb.place` draws the rounded Edge.Cuts outline and places those holes.

For table-style layouts, define `grid.columns` and `grid.rows` as divider coordinates in mm, and `grid.gutter` as the clearance from the shared boundary line. Each group uses a `cell`: `[row,column]` or `[row,column,row_span,column_span]` (counting from 1). For example, `"POWER": {"members": ["J1", "U2", "C1", "C2"], "cell": [1,1,1,2], "label_at": [11,16]}` spans two columns. `wrap_title` stacks words in narrow cells. Custom polygon `boundary` groups and older plans without groups remain supported. Use `reference_at` on a part to move its printed designator. **PCB front** and **3D top** show the markings; the copper-only view omits them.

```bash
python3 -m skidl_pcb.place boards/smoke
```

The smoke board places the power header at the left end and puts the resistor and LED parallel to each other on the right. Finish that layout with:

```bash
python3 boards/smoke/layout.py
```

## After generation

Open `boards/<name>/kicad/<name>.kicad_pcb` in KiCad and:

1. Draw the board outline on Edge.Cuts, or apply `placement.json`
2. Place the footprints
3. Route the nets
4. Add copper pours if the board needs them
5. Run DRC and fix violations. Generation writes a `.kicad_dru` next to the PCB; its `No acute track joints` rule flags same-layer track joints with an inside angle below 90°, including foldbacks made entirely of 45° segments. Ordinary left and right 45° bends both pass. Findings appear in the live editor's Problems panel.
6. Export manufacturing files, for example:

```bash
kicad-cli pcb export gerbers boards/smoke/kicad/smoke.kicad_pcb --output boards/smoke/kicad/gerbers
kicad-cli pcb export drill boards/smoke/kicad/smoke.kicad_pcb --output boards/smoke/kicad/gerbers
```

Autorouting is optional and not set up here.

## Live watchdog

A watchdog checks the board files every 2 seconds. When a schematic or PCB changes, it reruns DRC and refreshes the board preview. Cron starts the watchdog again if it stops.

```bash
.venv/bin/python -m skidl_pcb.cli run
```

`skidl-pcb run` starts the FastAPI server if it is not already running and prints `http://127.0.0.1:8765`. Use `--foreground` to keep Uvicorn attached to the terminal. Use `skidl-pcb status` to check it. OpenAPI docs are at `http://127.0.0.1:8765/docs`. The viewer reads live board status from `/api/stream` and falls back to polling if the event stream drops. Cron still calls `tools/ensure_watchdog.sh`, which starts the same server with the project virtualenv when it exists.

API checks:

```bash
.venv/bin/pytest
```

The left activity bar switches Projects, Views, Checks, and Chat. Create a blank project from Projects, or type `/project name` in Chat. Send in Chat shows the message immediately and starts the local Cursor agent for the current project. The Chat panel uses a conversation layout with a project header, rounded message bubbles, and a pill composer with a slash button and a send button. Each Cursor reply is its own chat message. Text that is still arriving stays in that message, and the next reply starts a new one. Each project keeps its own Cursor session, so a later message continues that same session and another project can run at the same time. The sidebar shows the selected section, and the viewer stays on the right. Drag the sidebar edge to change its width, or double-click the edge to restore the default width. Click the active activity icon again to collapse the sidebar. Each project shows DRC and ERC severity in color: green for clean, blue for info, amber for warning, and red for error. Open a project, or use the board menu, to switch boards. The viewer fits the selected drawing. Use Previous and Next, zoom in, zoom out, and Fit. Drag to pan, and use the wheel to zoom. In Views, Overview shows every schematic, board, and 3D view, including the development **Floorplan** when the placement has functional groups. Clicking a card opens that view in the viewer.

The bottom panel stays collapsed until you open it. Problems lists DRC and ERC findings with severity colors. Clicking a finding opens the related schematic sheet or the PCB front view. Output lists the watchdog log. Board notes stay in Chat with the conversation. Type `/` in the chat box to choose a command. `/error`, `/warning`, `/info`, and `/note` set the note severity. Add the note text after the command to save it, or send with the current severity. `/open`, `/done`, and `/all` filter the notes. `/clear` clears the draft, `/help` lists the commands, and `/project name` creates a blank project and opens its chat. Plain text goes to the Cursor agent. Saved notes are written to `feedback/notes.jsonl`, grouped by board, so they can be checked later. Mark a note Done after it has been handled.

