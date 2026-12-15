"""Drawing primitives for board-specific, single-sheet SKiDL floorplans.

Positions are in 50 mil grid steps, x right / y down. Symbols and pins come
from the generated schematic; their fields, pin numbers and UUIDs are reused.
"""
from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import UUID, uuid5

from simp_sexp import Sexp
from schematizer.engine.sexp_schematic import _write_sexp_schematic
from skidl_pcb.env import KICAD_SYMBOL_DIR


def children(node, key):
    return [v for v in node if isinstance(v, list) and v[0] == key]


def field(node, key):
    return children(node, key)[0]


def mm(point):
    return [round(1.27 * n, 4) for n in point]


def native_symbols(libs):
    """Keep KiCad's actual pin numbers, names and graphic offsets.

    The automatic writer hides *all* pin numbers and positions all pin names
    on the external wire. That loses the header pinout and overprints long
    MCU names. Prefer the installed library; retain the SKiDL definition for
    generated parts or derived symbols that modify pins rather than fields.
    """
    for lib in sorted({s[1].split(":")[0] for s in libs}):
        source = KICAD_SYMBOL_DIR / f"{lib}.kicad_sym"
        if not source.is_file():
            continue
        parts = {s[1]: s for s in children(Sexp(source.read_text()), "symbol")}
        for i, current in enumerate(libs):
            library, name = current[1].split(":", 1)
            if library != lib or name not in parts:
                continue
            native = Sexp(parts[name])
            if parents := children(native, "extends"):
                base = parts[parents[0][1]]
                if children(base, "extends") or any(k[0] not in {"property", "extends"}
                                                     for k in native[2:]):
                    continue
                override = {p[1] for p in children(native, "property")}
                native = Sexp(["symbol", name, *[p for p in base[2:]
                              if p[0] != "property" or p[1] not in override],
                              *children(native, "property")])
                for unit in children(native, "symbol"):
                    # Copy before changing: several variants can share a base.
                    native[native.index(unit)] = Sexp(["symbol", name + unit[1][len(base[1]):], *unit[2:]])
            native[1] = current[1]
            libs[i] = native


class Schematic:
    def __init__(self, path: Path, circuit):
        self.path = path
        self.sheet = Sexp(path.read_text())
        self.namespace = UUID(field(self.sheet, "uuid")[1])
        self.pins = {}
        self.placed = set()
        self.panels = []
        self.pin_nets = {(p.ref, str(pin.num)): pin.net.name for p in circuit.parts
                         for pin in p.pins if pin.net is not None}
        part_refs = {p.ref for p in circuit.parts}
        self.symbols = {
            field(s, "property")[2]: s for s in children(self.sheet, "symbol")
            if field(s, "property")[2] in part_refs
        }
        used = {field(s, "lib_id")[1] for s in self.symbols.values()}
        library = field(self.sheet, "lib_symbols")
        symbols = [s for s in children(library, "symbol") if s[1] in used]
        native_symbols(symbols)
        library[1:] = sorted(symbols, key=lambda s: s[1])
        self.libs = {s[1]: s for s in symbols}
        # A regeneration date is not a design revision and breaks reproducibility.
        title = field(self.sheet, "title_block")
        title.remove(field(title, "date"))
        if children(self.sheet, "sheet"):
            raise ValueError("A functional floorplan needs a single flat sheet")
        # Replace the automatic drawing, not the library or component data.
        keep = {"version", "generator", "generator_version", "uuid", "paper", "title_block",
                "lib_symbols", "sheet_instances", "embedded_fonts"}
        self.sheet[1:] = [s for s in self.sheet[1:] if s[0] in keep]

    def _add(self, key, *attributes):
        ident = uuid5(self.namespace, repr((key, attributes)))
        self.sheet.append(Sexp([key, *attributes, ["uuid", str(ident)]]))

    def place(self, ref, pos, ref_at, value_at, *, angle=0, mirror_y=False):
        """Absolute field anchors; keep fields horizontal even on rotated parts."""
        if ref in self.placed or angle not in (0, 90, 180, 270):
            raise ValueError(f"Invalid placement for {ref}")
        sym = self.symbols[ref]
        self.placed.add(ref)
        sym[:] = [s for s in sym if not (isinstance(s, list) and
                  s[0] in ("mirror", "fields_autoplaced"))]
        field(sym, "at")[1:] = [*mm(pos), angle]
        if mirror_y:
            sym.insert(3, Sexp(["mirror", "y"]))
        for prop in children(sym, "property"):
            point = {"Reference": ref_at, "Value": value_at}.get(prop[1], pos)
            field(prop, "at")[1:] = [*mm(point), angle % 180]
            effects = field(prop, "effects")
            effects[:] = [e for e in effects if e not in children(effects, "justify")]
            if prop[1] == "Footprint" and ref.startswith("#") and prop[2] == ":":
                prop[2] = ""  # SKiDL netlist sentinel, not a real KiCad footprint.
        self.sheet.append(sym)
        lib = self.libs[field(sym, "lib_id")[1]]
        for pin in lib.search("/symbol/symbol/pin"):
            x, y = field(pin, "at")[1:3]
            dx, dy = x / 1.27, -y / 1.27
            for _ in range(angle // 90):
                dx, dy = dy, -dx
            self.pins[ref, str(field(pin, "number")[1])] = (
                round(pos[0] + (-dx if mirror_y else dx), 5), round(pos[1] + dy, 5))

    def point(self, endpoint):
        if isinstance(endpoint, str):
            return self.pins[tuple(endpoint.split("."))]
        return endpoint

    def wire(self, *points):
        points = list(map(self.point, points))
        for a, b in zip(points, points[1:]):
            if a == b or (a[0] != b[0] and a[1] != b[1]):
                raise ValueError(f"Expected nonzero orthogonal wire: {a} -> {b}")
            self._add("wire", ["pts", ["xy", *mm(a)], ["xy", *mm(b)]],
                      ["stroke", ["width", 0], ["type", "default"]])

    def no_connect(self, pin):
        self._add("no_connect", ["at", *mm(self.point(pin))])

    def junction(self, *points):
        for point in points:
            self._add("junction", ["at", *mm(point)], ["diameter", 0], ["color", 0, 0, 0, 0])

    def label(self, pin, *route, left=False):
        """Attach the SKiDL pin's actual net name, optionally via a wire."""
        if route:
            self.wire(pin, *route)
        self.tag(pin, self.point(route[-1] if route else pin), left=left)

    def tag(self, pin, pos, *, left=False):
        """Mark an existing wire endpoint using this pin's SKiDL net name."""
        name = self.pin_nets[tuple(pin.split("."))]
        self._add("global_label", name, ["shape", "passive"],
                  ["at", *mm(pos), 180 if left else 0],
                  ["effects", ["font", ["size", 0.98, 0.98]],
                   ["justify", "right" if left else "left"]])

    def text(self, value, point, size=1.27, *, bold=False):
        font = ["font", ["size", size, size]]
        if bold:
            font.append(["bold", "yes"])
        self._add("text", value, ["at", *mm(point), 0],
                  ["effects", font, ["justify", "left"]])

    def title_block(self, title, *, revision=""):
        """Name the sheet. Leave the date off; a regeneration is not a revision."""
        block = field(self.sheet, "title_block")
        field(block, "title")[1] = title
        if children(block, "rev"):
            field(block, "rev")[1] = revision
        elif revision:
            block.append(Sexp(["rev", revision]))
        for comment in children(block, "comment"):
            if comment[1] == 1:
                comment[2] = ""

    def panel(self, title, bounds, *, left_ports=(), right_ports=()):
        """Record a named block. Shared edges are drawn once, after every block is known."""
        self.panels.append((bounds, tuple(left_ports), tuple(right_ports)))
        left, top, _right, _bottom = bounds
        self.text(title, (left + 3, top + 3.5), 1.95, bold=True)

    def _draw_panels(self):
        """Quiet blue rules, one line at each block boundary, with a break where a wire passes."""
        vertical = {}
        horizontal = {}

        def cover(store, key, start, end, gaps=()):
            span = store.setdefault(key, {"ranges": [], "gaps": []})
            span["ranges"].append((min(start, end), max(start, end)))
            span["gaps"].extend(gaps)

        for (left, top, right, bottom), left_ports, right_ports in self.panels:
            cover(vertical, left, top, bottom, left_ports)
            cover(vertical, right, top, bottom, right_ports)
            cover(horizontal, top, left, right)
            cover(horizontal, bottom, left, right)

        def strokes(ranges, gaps):
            points = sorted({value for span in ranges for value in span})
            cuts = sorted((min(a, b), max(a, b)) for a, b in gaps)
            drawn = []
            for start, end in zip(points, points[1:]):
                if not any(lo <= start and end <= hi for lo, hi in ranges):
                    continue
                if any(lo < end and start < hi for lo, hi in cuts):
                    continue
                if drawn and drawn[-1][1] == start:
                    drawn[-1] = (drawn[-1][0], end)
                else:
                    drawn.append((start, end))
            return drawn

        def line(a, z):
            self._add("polyline", ["pts", ["xy", *mm(a)], ["xy", *mm(z)]],
                      ["stroke", ["width", 0.22], ["type", "default"],
                       ["color", 108, 132, 150, 1]], ["fill", ["type", "none"]])

        for x, span in vertical.items():
            for start, end in strokes(span["ranges"], span["gaps"]):
                line((x, start), (x, end))
        for y, span in horizontal.items():
            for start, end in strokes(span["ranges"], span["gaps"]):
                line((start, y), (end, y))

    def write_and_check(self):
        title = field(self.sheet, "title_block")
        name = field(title, "title")[1].strip() if children(title, "title") else ""
        if not name:
            raise ValueError("Schematic title block must name the circuit")
        if self.placed != self.symbols.keys():
            raise ValueError(f"Unplaced schematic symbols: {self.symbols.keys() - self.placed}")
        self._draw_panels()
        # The writer quotes electrical names, but expects the instance pin ID
        # to arrive pre-quoted. Parsing the seed drawing removes those quotes.
        self.sheet.add_quotes(lambda s: s[0] == "text" or
                              (s[0] == "pin" and children(s, "uuid")), stop_idx=2)
        _write_sexp_schematic(self.sheet, self.path)
        netlist = self.path.with_suffix(".xml")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", str(netlist), str(self.path)], check=True)
        expected = {}
        for (ref, pin), name in self.pin_nets.items():
            if not ref.startswith("#"):
                expected.setdefault(name, set()).add((ref, pin))
        named = {net.get("name"): frozenset((n.attrib["ref"], n.attrib["pin"])
                                            for n in net.findall("node"))
                 for net in ET.parse(netlist).findall("./nets/net")}
        actual = set(named.values())
        required = {frozenset(group) for group in expected.values()}
        if actual != required:
            raise ValueError(f"Drawn connectivity differs from board.py: "
                             f"missing {required - actual}; unexpected {actual - required}")
        # A no-connect cross can keep the same singleton pin group yet silently
        # rename an explicitly named unused pad. Check semantic names as well.
        for name, pins in expected.items():
            if name.startswith("NC_") and named.get(name) != pins:
                raise ValueError(f"Isolated pad must retain its net name: {name}")
