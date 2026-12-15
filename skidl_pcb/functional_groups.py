"""Draw and check the functional regions declared in a board's placement plan."""

import math

import pcbnew


_PREFIX = "skidl:function:"


def _point(xy):
    return pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in xy))


def _polygon(points):
    poly = pcbnew.SHAPE_POLY_SET()
    poly.NewOutline()
    for point in points:
        poly.Append(point)
    return poly


def _encloses(region, shape):
    outside = pcbnew.SHAPE_POLY_SET()
    outside.BooleanSubtract(shape, region)
    return outside.OutlineCount() == 0


def _box(box):
    left, top, right, bottom = box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()
    return _polygon(pcbnew.VECTOR2I(x, y) for x, y in (
        (left, top), (right, top), (right, bottom), (left, bottom),
    ))


def _cell_boundary(grid, cell):
    """A cell is [row, column, row span, column span], counted from 1."""
    if (not grid or not isinstance(cell, (list, tuple)) or len(cell) not in (2, 4)
            or any(type(i) is not int or i < 1 for i in cell)):
        raise ValueError(f"Invalid floorplan grid cell: {cell}")
    row, col = cell[:2]
    rows, cols = cell[2:] or (1, 1)
    gap = grid.get("gutter", 0.6)
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("Invalid floorplan grid gutter")

    def edges(axis, first, span):
        lines = grid[axis]
        if (first - 1 + span >= len(lines) or not all(math.isfinite(x) for x in lines)
                or not all(a < b for a, b in zip(lines, lines[1:]))):
            raise ValueError(f"Invalid {axis} or cell span for {cell}")
        lo, hi = lines[first - 1] + gap / 2, lines[first - 1 + span] - gap / 2
        if lo >= hi:
            raise ValueError(f"Grid gutter consumes cell {cell}")
        return lo, hi

    left, right = edges("columns", col, cols)
    top, bottom = edges("rows", row, rows)
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def cell_address(cell):
    """Readable cell name, such as R2 C1-C3."""
    row, col = cell[:2]
    rows, cols = cell[2:] if len(cell) == 4 else (1, 1)

    def span(prefix, first, count):
        return f"{prefix}{first}" if count == 1 else f"{prefix}{first}-{prefix}{first + count - 1}"

    return f"{span('R', row, rows)} {span('C', col, cols)}"


def _mark_text(board, text, xy, size=1.2):
    item = pcbnew.PCB_TEXT(board)
    item.SetText(text)
    item.SetLayer(pcbnew.Dwgs_User)
    item.SetPosition(_point(xy))
    item.SetTextSize(_point((size, size)))
    item.SetTextThickness(pcbnew.FromMM(0.15))
    item.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
    item.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
    board.Add(item)
    return item


def _mark_line(board, start, end, layer=None):
    line = pcbnew.PCB_SHAPE(board)
    line.SetShape(pcbnew.SHAPE_T_SEGMENT)
    line.SetLayer(pcbnew.Dwgs_User if layer is None else layer)
    line.SetStart(_point(start))
    line.SetEnd(_point(end))
    line.SetWidth(pcbnew.FromMM(0.15))
    board.Add(line)
    return line


def _cell_owners(groups):
    owners = {}
    for name, spec in groups.items():
        cell = spec["cell"]
        row, col = cell[:2]
        row_span, col_span = cell[2:] if len(cell) == 4 else (1, 1)
        for r in range(row, row + row_span):
            for c in range(col, col + col_span):
                owners[r, c] = name
    return owners


def _grid_table_lines(grid, groups):
    """One stroke at each boundary between functions, including the outer table."""
    columns = grid["columns"]
    rows = grid["rows"]
    owners = _cell_owners(groups)
    row_count, col_count = len(rows) - 1, len(columns) - 1
    lines = []

    def emit(needed, point):
        index = 0
        while index < len(needed):
            if not needed[index]:
                index += 1
                continue
            start = index
            index += 1
            while index < len(needed) and needed[index]:
                index += 1
            lines.append((point(start), point(index)))

    for col in range(col_count + 1):
        if col in (0, col_count):
            needed = [True] * row_count
        else:
            needed = [owners.get((row, col)) != owners.get((row, col + 1))
                      for row in range(1, row_count + 1)]
        emit(needed, lambda index, x=columns[col]: (x, rows[index]))
    for row in range(row_count + 1):
        if row in (0, row_count):
            needed = [True] * col_count
        else:
            needed = [owners.get((row, col)) != owners.get((row + 1, col))
                      for col in range(1, col_count + 1)]
        emit(needed, lambda index, y=rows[row]: (columns[index], y))
    return lines


def _title_for(board, name):
    for legend in board.Groups():
        if legend.GetName() == _PREFIX + name:
            for item in legend.GetItems():
                if item.GetClass() == "PCB_TEXT":
                    return item
    return None


def _box_clear_of_holes(box, holes):
    left, top = pcbnew.ToMM(box.GetLeft()), pcbnew.ToMM(box.GetTop())
    right, bottom = pcbnew.ToMM(box.GetRight()), pcbnew.ToMM(box.GetBottom())
    for hole in holes:
        radius = float(hole.get("drill", 3.2)) / 2 + 0.4
        nearest_x = min(max(float(hole["x"]), left), right)
        nearest_y = min(max(float(hole["y"]), top), bottom)
        if (nearest_x - float(hole["x"])) ** 2 + (nearest_y - float(hole["y"])) ** 2 < radius ** 2:
            return False
    return True


def _place_mark(board, texts, region, candidates, holes, avoid=(), size=1.0):
    if isinstance(texts, str):
        texts = (texts,)
    for text in texts:
        for xy in candidates:
            item = _mark_text(board, text, xy, size)
            box = item.GetBoundingBox()
            shape = _box(box)
            blocked = not _encloses(region, shape) or not _box_clear_of_holes(box, holes)
            blocked = blocked or any(shape.Collide(_box(other.GetBoundingBox()), pcbnew.FromMM(0.25)) for other in avoid)
            if not blocked:
                return item
            board.Delete(item)
    return None


def draw_floorplan_grid(board, outline, grid, groups=None):
    """Number rows and columns for development review. Do not call this on the manufactured PCB."""
    if not grid:
        return
    columns = grid.get("columns") or []
    rows = grid.get("rows") or []
    if (len(columns) < 2 or len(rows) < 2
            or not all(math.isfinite(v) for v in (*columns, *rows))
            or not all(a < b for a, b in zip(columns, columns[1:]))
            or not all(a < b for a, b in zip(rows, rows[1:]))):
        raise ValueError("Floorplan grid needs increasing column and row dividers")

    holes = outline.get("mounting_holes") or []
    left, top = float(outline["x"]), float(outline["y"])
    right = left + float(outline["width"])
    bottom = top + float(outline["height"])
    for index, (x0, x1) in enumerate(zip(columns, columns[1:]), start=1):
        _mark_text(board, f"C{index}", ((x0 + x1) / 2, top - 1.8))
    for index, (y0, y1) in enumerate(zip(rows, rows[1:]), start=1):
        _mark_text(board, f"R{index}", (left - 2.0, (y0 + y1) / 2))
    _mark_text(board, "Development grid, not printed", ((left + right) / 2, bottom + 2.0), 1.0)

    # The board outline closes the table. Draw only the internal boundaries,
    # one line each, so a shared edge is not a pair of frames.
    radius = float(outline.get("corner_radius") or 0)

    def inside(value, start, end):
        if radius <= 0:
            return start, end
        if value < start + radius or value > end - radius:
            return start + radius, end - radius
        return start, end

    for x in columns[1:-1]:
        y0, y1 = inside(x, top, bottom)
        _mark_line(board, (x, y0), (x, y1))
    for y in rows[1:-1]:
        x0, x1 = inside(y, left, right)
        _mark_line(board, (x0, y), (x1, y))

    covered = set()
    cell_groups = groups and all("cell" in spec for spec in groups.values())
    if groups:
        for name, spec in groups.items():
            if "cell" not in spec:
                continue
            cell = spec["cell"]
            points = _cell_boundary(grid, cell)
            region = _polygon(_point(xy) for xy in points)
            title = _title_for(board, name)
            avoid = (title,) if title is not None else ()
            x0, y0 = points[0]
            x1, y1 = points[2]
            below = above = None
            if title is not None:
                title_box = title.GetBoundingBox()
                below = (pcbnew.ToMM(title.GetPosition().x), pcbnew.ToMM(title_box.GetBottom()) + 1.1)
                above = (pcbnew.ToMM(title.GetPosition().x), pcbnew.ToMM(title_box.GetTop()) - 1.1)
            candidates = [xy for xy in (below, above, ((x0 + x1) / 2, y1 - 1.6), ((x0 + x1) / 2, y0 + 1.6),
                                         ((x0 + x1) / 2, (y0 + y1) / 2)) if xy]
            address = cell_address(cell)
            wrapped = address.replace(" ", "\n", 1)
            _place_mark(board, (address, wrapped), region, candidates, holes, avoid)
            if cell_groups:
                row, col = cell[:2]
                row_span, col_span = cell[2:] if len(cell) == 4 else (1, 1)
                for r in range(row, row + row_span):
                    for c in range(col, col + col_span):
                        covered.add((r, c))

    if not cell_groups:
        return
    for row in range(1, len(rows)):
        for col in range(1, len(columns)):
            if (row, col) in covered:
                continue
            points = _cell_boundary(grid, [row, col])
            region = _polygon(_point(xy) for xy in points)
            x0, y0 = points[0]
            x1, y1 = points[2]
            candidates = (
                ((x0 + x1) / 2, (y0 + y1) / 2),
                ((x0 + x1) / 2, y0 + 1.6),
                ((x0 + x1) / 2, y1 - 1.6),
                (x0 + 1.6, y0 + 1.8),
                (x1 - 1.6, y0 + 1.8),
                (x0 + 1.6, y1 - 1.8),
                (x1 - 1.6, y1 - 1.8),
                (x0 + 1.5, (y0 + y1) / 2),
                (x1 - 1.5, (y0 + y1) / 2),
            )
            if _place_mark(board, (f"R{row}C{col}", f"R{row}\nC{col}"), region, candidates, holes, size=0.8) is None:
                # A mounting hole can fill the cell. Name it just outside the board instead.
                _mark_text(board, f"R{row}C{col}", ((columns[col - 1] + columns[col]) / 2, bottom + 2.0), 1.0)


def apply_functional_groups(board, groups, parts, grid=None, frames=True):
    """Draw the planned regions. With parts=None, no placed footprints are needed.

    frames=False keeps the titles for a development floorplan and leaves the
    row and column dividers to draw_floorplan_grid, one line at each boundary.
    """
    for group in list(board.Groups()):
        if group.GetName().startswith(_PREFIX):
            items = list(group.GetItems())
            group.RemoveAll()
            for item in items:
                if item.GetLayer() == pcbnew.F_SilkS and item.GetClass() in {"PCB_TEXT", "PCB_SHAPE"}:
                    board.Delete(item)
            board.Delete(group)
    if groups is None:
        return

    board_area = pcbnew.SHAPE_POLY_SET()
    if not board.GetBoardPolygonOutlines(board_area):
        raise ValueError("Functional groups need a closed board outline")
    assigned = set()
    regions = {}
    for name, spec in groups.items():
        if not name.strip() or not spec["members"]:
            raise ValueError("Each functional group needs a printed name and member references")
        if ("cell" in spec) == ("boundary" in spec):
            raise ValueError(f"{name}: specify either a grid cell or a polygon boundary")
        points = _cell_boundary(grid, spec["cell"]) if "cell" in spec else spec["boundary"]
        region = _polygon(_point(xy) for xy in points)
        if region.VertexCount() < 3 or region.IsSelfIntersecting() or not region.Area():
            raise ValueError(f"{name}: invalid functional boundary")
        if not _encloses(board_area, region):
            raise ValueError(f"{name}: boundary crosses the board outline or a hole")
        for other, previous in regions.items():
            if region.Collide(previous, pcbnew.FromMM(0.3)):
                raise ValueError(f"{name}: boundary overlaps or is too close to {other}")
        regions[name] = region
        occupied = []
        for ref in spec["members"]:
            if ref in assigned or (parts is not None and ref not in parts):
                raise ValueError(f"{name}: unknown or repeated member {ref}")
            assigned.add(ref)
            if parts is None:
                continue
            fp = board.FindFootprintByReference(ref)
            shapes = [fp.GetBoundingBox(False, False)]
            reference = fp.Reference()
            if reference.IsVisible() and reference.GetLayer() == pcbnew.F_SilkS:
                shapes.append(reference.GetBoundingBox())
            boxes = [_box(shape) for shape in shapes]
            if not all(_encloses(region, box) for box in boxes):
                raise ValueError(f"{name}: boundary does not enclose {ref}")
            occupied.extend((ref, box) for box in boxes)

        title = pcbnew.PCB_TEXT(board)
        title.SetText(name.replace(" ", "\n") if spec.get("wrap_title") else name)
        title.SetLayer(pcbnew.F_SilkS)
        title.SetPosition(_point(spec["label_at"]))
        title.SetTextSize(_point((1.0, 1.0)))
        title.SetTextThickness(pcbnew.FromMM(0.15))
        title_box = _box(title.GetBoundingBox())
        if not _encloses(region, title_box):
            raise ValueError(f"{name}: title does not fit inside boundary")
        for ref, box in occupied:
            if title_box.Collide(box, pcbnew.FromMM(0.15)):
                raise ValueError(f"{name}: title would cover {ref} or its reference")

        legend = pcbnew.PCB_GROUP(board)
        legend.SetName(_PREFIX + name)
        board.Add(legend)
        board.Add(title)
        legend.AddItem(title)
        if not frames or (grid and all("cell" in item for item in groups.values())):
            continue
        border = pcbnew.PCB_SHAPE(board)
        border.SetShape(pcbnew.SHAPE_T_POLY)
        border.SetPolyShape(region)
        border.SetFilled(False)
        border.SetLayer(pcbnew.F_SilkS)
        border.SetWidth(pcbnew.FromMM(0.15))
        board.Add(border)
        legend.AddItem(border)

    if frames and grid and all("cell" in spec for spec in groups.values()):
        borders = pcbnew.PCB_GROUP(board)
        borders.SetName(_PREFIX + "boundaries")
        board.Add(borders)
        for start, end in _grid_table_lines(grid, groups):
            line = _mark_line(board, start, end, pcbnew.F_SilkS)
            # Slightly heavier than the 0.15 mm floor so section rules read clearly.
            line.SetWidth(pcbnew.FromMM(0.2))
            borders.AddItem(line)

    missing = set(parts or ()) - assigned
    if missing:
        raise ValueError(f"Missing functional group for {', '.join(sorted(missing))}")
