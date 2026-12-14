"""Estimate rectangular functional blocks and board size from actual PCB footprints.

Run with the system Python: ``/usr/bin/python3 -m skidl_pcb.size_floorplan boards/NAME``.
Optional ``placement.json["sizing"]`` keys and their defaults are listed by ``--help``.
All distances are mm. Neither the placement plan nor the PCB is changed.
"""

from __future__ import annotations

import argparse
from bisect import bisect_left, insort
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path


@dataclass(frozen=True)
class Sizing:
    routing_gap: float = 1.0       # clear lane between neighboring part envelopes
    group_margin: float = 1.0      # around each block's contents
    label_height: float = 1.0      # KiCad font size, for both titles and references
    label_gap: float = 0.4         # below each footprint and between title and parts
    gutter: float = 1.2            # between blocks
    edge_margin: float = 1.5       # around the block array
    hardware_clearance: float = 0.5  # outside the screw head/courtyard envelope
    fallback_margin: float = 0.5   # added to each side of a missing courtyard
    board_aspect: float = 1.35     # preferred width / height (soft preference)

    def __post_init__(self):
        for key, value in asdict(self).items():
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"sizing.{key} must be a finite nonnegative number")
        if not self.board_aspect:
            raise ValueError("sizing.board_aspect must be positive")


@dataclass(frozen=True)
class Box:
    name: str
    w: float
    h: float


def _pack(boxes, gap, frame, aspect=1.0):
    """Best-fit decreasing-height shelves; compare bounded trials, never rotate boxes.

    frame(w,h) includes margins, minimum widths and title strips *before* scoring.
    No permutation search: trial widths are bounded independent of component count.
    """
    boxes = sorted(boxes, key=lambda b: (-b.h, -b.w, b.name))
    narrow = max(b.w for b in boxes)
    wide = sum(b.w for b in boxes) + gap * (len(boxes) - 1)
    widths = {narrow, wide}
    # Geometric sampling covers long connectors as well as large populations of passives.
    widths.update(narrow * (wide / narrow) ** (i / 32) for i in range(1, 32))
    prefix = 0.0
    for i, b in enumerate(boxes[:24]):
        prefix += b.w + (gap if i else 0)
        widths.add(prefix)

    best = None
    for limit in sorted(widths):
        rows, used, heights, free = [], [], [], []
        for b in boxes:
            idx = bisect_left(free, (b.w + gap - 1e-9, -1))
            if idx == len(free):
                row = len(rows)
                rows.append([b.name])
                heights.append(b.h)
                used.append(b.w)
            else:
                _, row = free.pop(idx)
                rows[row].append(b.name)
                used[row] += gap + b.w
            insort(free, (limit - used[row], row))
        w, h = frame(max(used), sum(heights) + gap * (len(rows) - 1))
        area = w * h
        # A long thin strip can waste little area but is rarely a useful local block.
        score = area + 0.18 * (w / math.sqrt(aspect) - h * math.sqrt(aspect)) ** 2
        key = (score, area, len(rows), w)
        if best is None or key < best[0]:
            best = key, (w, h, rows)
    return best[1]


def _measure(original, rotation, fallback_margin):
    import pcbnew as k

    # A private copy avoids editing the real board or incorporating absolute positions.
    fp = k.FOOTPRINT(original)
    fp.SetPosition(k.VECTOR2I(0, 0))
    if not math.isfinite(rotation):
        raise ValueError(f"{fp.GetReference()}: nonfinite rotation")
    fp.SetOrientationDegrees(rotation)
    union = k.SHAPE_POLY_SET()
    layers = []
    for layer in (k.F_CrtYd, k.B_CrtYd):
        poly = fp.GetCourtyard(layer)
        if poly.OutlineCount() and poly.Area() > 0:
            union.BooleanAdd(poly)
            layers.append(k.LayerName(layer))
    data = {"footprint": fp.GetFPIDAsString(), "rotation_deg": fp.GetOrientationDegrees()}
    if layers:
        # KiCad's courtyard polygon sits 0.005 mm inside the drawn outline, and its
        # BBox adds a further arc guard. Restore the drawn outline, then measure
        # vertices. Both sides are projected onto one plane; overlapping
        # front/back courtyards are counted only once.
        union.Inflate(k.FromMM(0.005), k.CORNER_STRATEGY_ALLOW_ACUTE_CORNERS, k.FromMM(0.001))
        points = []
        for i in range(union.OutlineCount()):
            chain = union.COutline(i)
            points.extend((p.x, p.y) for p in (chain.CPoint(j) for j in range(chain.PointCount())))
        xs, ys = zip(*points)
        left, top, right, bottom = map(k.ToMM, (min(xs), min(ys), max(xs), max(ys)))
        data.update(source="courtyard", layers=layers, occupied_mm2=union.Area() / 1e12)
    else:
        # FOOTPRINT.GetBoundingBox(False,False) may include its reference origin.
        # Merge pads and physical graphics directly, omitting all text/fields.
        body_layers = {k.F_Fab, k.B_Fab, k.F_SilkS, k.B_SilkS, k.F_CrtYd, k.B_CrtYd,
                       k.F_Cu, k.B_Cu, k.Edge_Cuts}
        items = [*fp.Pads(), *(i for i in fp.GraphicalItems()
                               if i.GetClass() == "PCB_SHAPE" and i.GetLayer() in body_layers)]
        if not items:
            raise ValueError(f"{fp.GetReference()}: no measurable courtyard, pads or body graphics")
        bounds = [i.GetBoundingBox() for i in items]
        left = k.ToMM(min(b.GetLeft() for b in bounds)) - fallback_margin
        right = k.ToMM(max(b.GetRight() for b in bounds)) + fallback_margin
        top = k.ToMM(min(b.GetTop() for b in bounds)) - fallback_margin
        bottom = k.ToMM(max(b.GetBottom() for b in bounds)) + fallback_margin
        data.update(source="fallback", occupied_mm2=(right - left) * (bottom - top),
                    note=f"No usable courtyard; pad/body bounding rectangle + {fallback_margin:g} mm per side.")
    if not (right > left and bottom > top):
        raise ValueError(f"{fp.GetReference()}: degenerate physical envelope")
    data.update(width_mm=right - left, height_mm=bottom - top)
    return data, (left, top, right, bottom)


def _mechanical(outline, measured, opt):
    """Keep hole-center offsets to the nearest x/y edges; reserve full horizontal bands."""
    radius = float(outline.get("corner_radius", 0))
    if not math.isfinite(radius) or radius < 0:
        raise ValueError("Invalid outline.corner_radius")
    edge = max(opt.edge_margin, radius * (1 - 2**-0.5))
    bands = dict(top=edge, bottom=edge)
    spans = {s: dict(left=edge, right=edge) for s in bands}
    holes = []
    for i, hole in enumerate(outline.get("mounting_holes", ()), 1):
        ref = f"MH{i}"
        w, h = outline["width"], outline["height"]
        x, y = hole["x"] - outline.get("x", 0), hole["y"] - outline.get("y", 0)
        if not (0 <= x <= w and 0 <= y <= h):
            raise ValueError(f"{ref}: center outside declared outline")
        drill = hole.get("drill", 3.2)
        if not math.isfinite(drill) or drill <= 0:
            raise ValueError(f"{ref}: invalid hole drill")
        # A conservative screw-head diameter of 2*drill + 1 mm even on unplaced boards.
        head = hole.get("hardware_diameter", 2 * drill + 1.0)
        if not math.isfinite(head) or head < drill:
            raise ValueError(f"{ref}: hardware_diameter must cover drill")
        envelope = max(head / 2, *(abs(v) for v in measured.get(ref, (0,))))
        keepout = envelope + opt.hardware_clearance
        dx, dy = min(x, w - x), min(y, h - y)
        horizontal, vertical = ("left" if x <= w / 2 else "right"), ("top" if y <= h / 2 else "bottom")
        spans[vertical][horizontal] = max(spans[vertical][horizontal], dx + keepout)
        bands[vertical] = max(bands[vertical], dy + keepout)
        holes.append(dict(ref=ref, x_anchor=horizontal, y_anchor=vertical, x_offset_mm=dx,
                          y_offset_mm=dy, keepout_half_width_mm=keepout))
    return dict(edge_margin_mm=edge, top_band_mm=bands["top"], bottom_band_mm=bands["bottom"],
                min_width_mm=max(2 * radius, *(sum(s.values()) for s in spans.values())),
                min_height_mm=2 * radius, holes=holes)


def estimate(board, plan):
    """Compute a JSON-compatible sizing report. Does not mutate board or plan."""
    import pcbnew as k

    opt = Sizing(**plan.get("sizing", {}))
    groups, parts, outline = plan["groups"], plan.get("parts", {}), plan.get("outline", {})
    if not groups:
        raise ValueError("At least one named functional group is required")
    members = {}
    for name, spec in groups.items():
        if not name.strip() or not isinstance(spec["members"], list) or not spec["members"]:
            raise ValueError("Each group needs a name and a nonempty members list")
        for ref in spec["members"]:
            if ref in members:
                raise ValueError(f"Repeated member {ref} in {members[ref]} and {name}")
            members[ref] = name
    mechanical = {f"MH{i+1}" for i in range(len(outline.get("mounting_holes", ())))}
    if mechanical & members.keys():
        raise ValueError(f"Mounting holes also assigned to groups: {sorted(mechanical & members.keys())}")
    fps = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref in fps:
            raise ValueError(f"Duplicate PCB reference: {ref}")
        fps[ref] = fp
    if missing := members.keys() - fps.keys():
        raise ValueError(f"No PCB footprint for: {', '.join(sorted(missing))}")
    if extra := fps.keys() - members.keys() - mechanical:
        raise ValueError(f"Missing functional group for: {', '.join(sorted(extra))}")
    footprints, hardware = {}, {}
    for ref, fp in sorted(fps.items()):
        angle = parts[ref].get("rotation", 0) if ref in parts else fp.GetOrientationDegrees()
        footprints[ref], bounds = _measure(fp, float(angle), opt.fallback_margin)
        if ref in mechanical:
            hardware[ref] = bounds
    mechanics = _mechanical(outline, hardware, opt)

    text = k.PCB_TEXT(board)
    text.SetTextSize(k.VECTOR2I(*(k.FromMM(opt.label_height),) * 2))
    text.SetTextThickness(k.FromMM(opt.label_height * 0.15))

    def label_size(string):
        if not opt.label_height:
            return 0.0, 0.0
        text.SetText(string)
        bounds = text.GetBoundingBox()
        return k.ToMM(bounds.GetWidth()), k.ToMM(bounds.GetHeight()) + opt.label_gap

    blocks, block_info = [], {}
    for name, spec in sorted(groups.items()):
        refs = sorted(spec["members"])
        boxes = []
        for ref in refs:
            fp = footprints[ref]
            rw, rh = label_size(ref)
            boxes.append(Box(ref, max(fp["width_mm"], rw), fp["height_mm"] + rh))
        tw, th = label_size(name.replace(" ", "\n") if spec.get("wrap_title") else name)
        w, h, rows = _pack(boxes, opt.routing_gap, lambda w, h: (
            2 * opt.group_margin + max(tw, w), 2 * opt.group_margin + th + h))
        blocks.append(Box(name, w, h))
        block_info[name] = dict(members=refs, occupied_mm2=sum(footprints[r]["occupied_mm2"] for r in refs),
                                width_mm=w, height_mm=h, area_mm2=w * h, member_rows=rows)

    def board_frame(w, h):
        return (max(mechanics["min_width_mm"], w + 2 * mechanics["edge_margin_mm"]),
                max(mechanics["min_height_mm"], h + mechanics["top_band_mm"] + mechanics["bottom_band_mm"]))

    w, h, rows = _pack(blocks, opt.gutter, board_frame, opt.board_aspect)
    y = mechanics["top_band_mm"]
    for row in rows:
        x = mechanics["edge_margin_mm"]
        for name in row:
            block_info[name].update(x_mm=x, y_mm=y)
            x += block_info[name]["width_mm"] + opt.gutter
        y += max(block_info[name]["height_mm"] for name in row) + opt.gutter
    return _rounded(dict(
        note="Sizing estimate only, not a placement or routability guarantee. "
             "Blocks use oriented bounding rectangles, reference and title strips, and routing lanes. "
             "Check connector access, mounting pattern, clearances and routing before fixing the outline.",
        sizing=asdict(opt), footprints=footprints, groups=block_info, mechanical=mechanics,
        board=dict(width_mm=w, height_mm=h, area_mm2=w * h, group_rows=rows,
                   occupied_mm2=sum(g["occupied_mm2"] for g in block_info.values())),
    ))


def _rounded(value):
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    return round(value, 6) if isinstance(value, float) else value


def main(argv=None):
    import pcbnew as k

    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog=f"Optional sizing settings: {json.dumps(asdict(Sizing()))}")
    parser.add_argument("board", type=Path, help="board directory with placement.json and kicad/")
    args = parser.parse_args(argv)
    directory = args.board.resolve()
    pcb = directory / "kicad" / f"{directory.name}.kicad_pcb"
    try:
        if not pcb.is_file():
            raise ValueError(f"No generated PCB at {pcb}")
        plan = json.loads((directory / "placement.json").read_text())
        report = estimate(k.LoadBoard(str(pcb)), plan)
        report["project"] = directory.name
        target = directory / "floorplan-size.json"
        target.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, KeyError, TypeError, ValueError) as err:
        parser.exit(1, f"Floorplan sizing failed: {err}\n")
    size = report["board"]
    print(f"{directory.name}: estimated {size['width_mm']:.2f} × {size['height_mm']:.2f} mm")
    print("Candidate rows: " + " / ".join(" + ".join(row) for row in size["group_rows"]))
    print(f"Report: {target} (not a routability guarantee)")


if __name__ == "__main__":
    main()
