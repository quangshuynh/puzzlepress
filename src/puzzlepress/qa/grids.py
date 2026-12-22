"""Letter grids and answer marks, recognised by where letters sit on the page.

A letter grid is a lattice: single letters of one size at equal steps across and
down. Nothing about the puzzle is assumed, so a missing row, a shifted letter or a
grid of the wrong size is seen as printed. Only letters make a grid, as page numbers
often stand at equal steps too; a digit among them is seen as printed there.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median

from .reader import Page, Rect, Shape
from .text import SAME_LINE, Cell, strings
from .words import Position

MIN_STEP = 1.2  # Letters of a grid are at least this many type sizes apart.
ON_LATTICE = 0.12  # How far, in steps, a letter may sit from its lattice point.
MIN_LETTERS = 4


@dataclass(frozen=True)
class Mark:
    """An answer outline, from one end cell to the other in position order."""

    start: Position
    end: Position


@dataclass(frozen=True)
class PrintedGrid:
    rows: tuple[str, ...]  # A space where a letter is missing.
    box: Rect  # The cells' own area, without frame or padding.
    pitch: float  # One cell, in points.
    letter_size: float
    missing: tuple[Position, ...]
    strong: frozenset[Position]  # Letters set darker or bolder than the rest.
    marks: tuple[Mark, ...]
    letters: tuple[Cell, ...]

    @property
    def columns(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)


@dataclass(frozen=True)
class PrintedPage:
    """A page as a reader sees it: its strings and letter grids in reading order."""

    page: Page
    cells: tuple[Cell, ...]  # Everything set as text that is not a grid letter.
    grids: tuple[PrintedGrid, ...]
    shapes: tuple[Shape, ...]  # Every shape that is not an answer mark.

    @property
    def number(self) -> int:
        return self.page.number


def read_page(page: Page) -> PrintedPage:
    cells = strings(page.glyphs)
    letters: dict[float, list[Cell]] = {}
    for cell in cells:
        if len(cell.text) == 1 and cell.text.isalpha():
            letters.setdefault(round(cell.size, 1), []).append(cell)
    single = {id(cell) for group in letters.values() for cell in group}
    text = [cell for cell in cells if id(cell) not in single]
    found = [
        lattice.filled(text)
        for group in letters.values()
        for lattice in _lattices(group)
        if not lattice.beside(text)
    ]
    used = {id(cell) for lattice in found for cell in lattice.cells.values()}
    marks: list[int] = []
    grids: list[PrintedGrid] = []
    for lattice in found:
        inside = [
            (index, mark)
            for index, shape in enumerate(page.shapes)
            if (mark := lattice.mark(shape)) is not None
        ]
        marks += [index for index, _ in inside]
        grids.append(lattice.grid(tuple(mark for _, mark in inside)))
    grids.sort(key=lambda g: (-round(g.box.top), g.box.left))
    return PrintedPage(
        page,
        tuple(cell for cell in cells if id(cell) not in used),
        tuple(grids),
        tuple(shape for index, shape in enumerate(page.shapes) if index not in marks),
    )


def _center(cell: Cell) -> tuple[float, float]:
    glyph = cell.glyphs[0]
    return (glyph.cell.left + glyph.cell.right) / 2, glyph.baseline


@dataclass(frozen=True)
class _Lattice:
    cells: dict[Position, Cell]
    left: float  # Centre of the first column.
    baseline: float  # Baseline of the first row.
    pitch: float
    columns: int
    height: int

    @property
    def middle(self) -> float:
        """How far above the baseline the letters' centres sit."""
        return median((c.ink.bottom + c.ink.top) / 2 - c.baseline for c in self.cells.values())

    def beside(self, text: Sequence[Cell]) -> bool:
        """Whether this is one column or row of a list, with other text on its lines."""
        if self.columns > 1 and self.height > 1:
            return False
        return any(
            abs(letter.baseline - cell.baseline) <= SAME_LINE
            for letter in self.cells.values()
            for cell in text
        )

    def filled(self, text: Sequence[Cell]) -> "_Lattice":
        """With each other character that stands where a letter should."""
        cells = dict(self.cells)
        for cell in text:
            if len(cell.text) == 1 and round(cell.size, 1) == round(self.size, 1):
                x, y = _center(cell)
                place = _nearest((x - self.left) / self.pitch, (self.baseline - y) / self.pitch)
                if place and 0 <= place[0] < self.columns and 0 <= place[1] < self.height:
                    cells.setdefault(place, cell)
        return replace(self, cells=cells)

    @property
    def size(self) -> float:
        return next(iter(self.cells.values())).size

    def mark(self, shape: Shape) -> Mark | None:
        """The answer this shape outlines, or None when it is not an answer mark."""
        if shape.stroke is None or shape.fill is not None or shape.breadth >= 0.95 * self.pitch:
            return None
        ends: list[Position] = []
        for x, y in shape.axis:
            column = (x - self.left) / self.pitch
            row = (self.baseline + self.middle - y) / self.pitch
            cell = round(column), round(row)
            if abs(column - cell[0]) > 0.35 or abs(row - cell[1]) > 0.35:
                return None
            if not (0 <= cell[0] < self.columns and 0 <= cell[1] < self.height):
                return None
            ends.append(cell)
        ends.sort()
        return Mark(ends[0], ends[1])

    def grid(self, marks: tuple[Mark, ...]) -> PrintedGrid:
        positions = [(c, r) for r in range(self.height) for c in range(self.columns)]
        text = {p: self.cells[p].text if p in self.cells else " " for p in positions}
        left, middle = self.left - self.pitch / 2, self.baseline + self.middle
        top = middle + self.pitch / 2
        return PrintedGrid(
            tuple("".join(text[(c, r)] for c in range(self.columns)) for r in range(self.height)),
            Rect(left, top - self.height * self.pitch, left + self.columns * self.pitch, top),
            self.pitch,
            self.size,
            tuple(p for p in positions if p not in self.cells),
            self._strong(),
            tuple(sorted(marks, key=lambda m: (m.start, m.end))),
            tuple(self.cells[p] for p in positions if p in self.cells),
        )

    def _strong(self) -> frozenset[Position]:
        styles = {(cell.gray, "Bold" not in cell.font) for cell in self.cells.values()}
        if len(styles) < 2:
            return frozenset()
        darkest = min(styles)
        return frozenset(
            position
            for position, cell in self.cells.items()
            if (cell.gray, "Bold" not in cell.font) == darkest
        )


def _lattices(cells: Sequence[Cell]) -> list[_Lattice]:
    """Every group of single letters that sits on one square lattice."""
    pitch = _pitch(cells)
    if pitch is None:
        return []
    found: list[_Lattice] = []
    remaining = list(cells)
    while remaining:
        x0, y0 = _center(remaining[0])
        placed: dict[Position, Cell] = {}
        for cell in remaining:
            x, y = _center(cell)
            place = _nearest((x - x0) / pitch, (y0 - y) / pitch)
            if place:
                placed.setdefault(place, cell)
        group = _connected(placed)
        taken = {id(placed[position]) for position in group}
        remaining = [cell for cell in remaining if id(cell) not in taken]
        columns, rows = [p[0] for p in group], [p[1] for p in group]
        width, height = max(columns) - min(columns) + 1, max(rows) - min(rows) + 1
        if len(group) < MIN_LETTERS or 2 * len(group) < width * height:
            continue
        found.append(
            _Lattice(
                {(c - min(columns), r - min(rows)): placed[(c, r)] for c, r in group},
                x0 + min(columns) * pitch,
                y0 - min(rows) * pitch,
                pitch,
                width,
                height,
            )
        )
    return found


def _nearest(column: float, row: float) -> Position | None:
    """The lattice point this close to a place measured in steps, if there is one."""
    nearest = round(column), round(row)
    off = max(abs(column - nearest[0]), abs(row - nearest[1]))
    return nearest if off <= ON_LATTICE else None


def _connected(placed: dict[Position, Cell]) -> set[Position]:
    """The lattice points reached from the first letter in steps of one cell."""
    group, frontier = {(0, 0)}, [(0, 0)]
    while frontier:
        column, row = frontier.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                neighbour = column + dx, row + dy
                if neighbour in placed and neighbour not in group:
                    group.add(neighbour)
                    frontier.append(neighbour)
    return group


def _pitch(cells: Sequence[Cell]) -> float | None:
    """The step most neighbouring letters share, across and down; None without one."""
    centers = [_center(cell) for cell in cells]
    least = MIN_STEP * cells[0].size
    steps = [
        after - before
        for axis, other in ((0, 1), (1, 0))
        for line in _lines(centers, other)
        for before, after in pairwise(sorted(point[axis] for point in line))
        if after - before >= least
    ]
    if not steps:
        return None
    common, _ = Counter(round(step, 1) for step in sorted(steps)).most_common(1)[0]
    near = [step for step in steps if abs(step - common) <= 0.1]
    return sum(near) / len(near)


def _lines(points: Sequence[tuple[float, float]], axis: int) -> list[list[tuple[float, float]]]:
    """Points that share a coordinate on `axis`, within a fraction of a point."""
    lines: list[list[tuple[float, float]]] = []
    for point in sorted(points, key=lambda p: p[axis]):
        if lines and abs(lines[-1][-1][axis] - point[axis]) <= 0.1:
            lines[-1].append(point)
        else:
            lines.append([point])
    return lines
