"""What shows on the rendered page: hidden, cut off or faint text, and lost lines.

A PDF can hold a letter that never prints: painted over, clipped, set in the colour of
its background or placed past the edge of the page. Every letter's own box is compared
with the pixels a press would receive.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image

from .grids import PrintedPage
from .reader import POINTS_PER_INCH, Glyph, Point, Rect, Shape
from .text import Cell

DPI = 144
SCALE = DPI / POINTS_PER_INCH
PAPER = 250  # Anything darker is ink; paper is 255.
# Calibrated on finished interiors: the least a visible letter reached was 0.99 of its
# own tone somewhere in its box, and 0.44 along each of its four edges.
SHOWS = 0.5
REACHES_EDGE = 0.2
EDGE = 3  # Pixels, 1.5 pt: inside this a letter must touch each side of its box.
FAINT = 60  # Of 255 gray levels: less than this from its background is hard to see.
UNSEEN = 5  # Less than this is no difference at all.


@dataclass(frozen=True)
class PageInk:
    bounds: Rect | None  # Everything that prints, in points; None on an empty page.
    hidden: tuple[Cell, ...]
    cut: tuple[Cell, ...]
    faint: tuple[Cell, ...]
    lost: tuple[Shape, ...]


def inspect_ink(page: PrintedPage, image: Image.Image) -> PageInk:
    """Compare what the page holds with `image`, the same page rendered at `DPI`."""
    height = page.page.height
    hidden, cut, faint = [], [], []
    letters = (cell for grid in page.grids for cell in grid.letters)
    for cell in (*page.cells, *letters):
        states = {_state(image, height, glyph) for glyph in cell.glyphs if glyph.char.strip()}
        if "hidden" in states:
            hidden.append(cell)
        elif "cut" in states:
            cut.append(cell)
        elif "faint" in states:
            faint.append(cell)
    lost = tuple(shape for shape in page.page.shapes if not _drawn(image, height, shape))
    return PageInk(_bounds(image, height), tuple(hidden), tuple(cut), tuple(faint), lost)


def _bounds(image: Image.Image, height: float) -> Rect | None:
    box = image.point(lambda tone: 255 if tone < PAPER else 0).getbbox()
    if box is None:
        return None
    left, top, right, bottom = (edge / SCALE for edge in box)
    return Rect(left, height - bottom, right, height - top)


def _state(image: Image.Image, height: float, glyph: Glyph) -> str:
    left, right = math.floor(glyph.ink.left * SCALE), math.ceil(glyph.ink.right * SCALE)
    top = math.floor((height - glyph.ink.top) * SCALE)
    bottom = math.ceil((height - glyph.ink.bottom) * SCALE)
    if left < 0 or top < 0 or right > image.width or bottom > image.height:
        return "cut"  # Past the edge of the page.
    around = _tones(image, (left - 2, top - 2, right + 2, bottom + 2))
    paper = max(around, key=lambda tone: abs(tone - glyph.gray))
    contrast = abs(paper - glyph.gray)
    if contrast < FAINT:
        # Nothing here differs much from the letter's own tone. That is a pale letter on
        # paper, or a dark one under something just as dark.
        return "hidden" if contrast < UNSEEN or glyph.gray < 128 else "faint"

    def share(box: tuple[int, int, int, int]) -> float:
        """How much of its full tone the letter reaches inside a box."""
        darkest, lightest = _tones(image, box)
        nearest = darkest if glyph.gray < paper else lightest
        return abs(paper - nearest) / contrast

    if share((left, top, right, bottom)) < SHOWS:
        return "hidden"
    across, down = min(EDGE, right - left), min(EDGE, bottom - top)
    edges = (
        (left, top, left + across, bottom),
        (right - across, top, right, bottom),
        (left, top, right, top + down),
        (left, bottom - down, right, bottom),
    )
    return "cut" if any(share(edge) < REACHES_EDGE for edge in edges) else "shown"


def _tones(image: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = box
    inside = (max(0, left), max(0, top), min(image.width, right), min(image.height, bottom))
    darkest, lightest = image.crop(inside).getextrema()
    return int(darkest), int(lightest)  # type: ignore[arg-type]


def _drawn(image: Image.Image, height: float, shape: Shape) -> bool:
    """Whether a line shows halfway along both of its long sides."""
    if shape.stroke is None:
        return True
    for x, y in _sides(shape):
        column, row = round(x * SCALE), round((height - y) * SCALE)
        if not (0 <= column <= image.width and 0 <= row <= image.height):
            return False
        reach = max(1, math.ceil(shape.width * SCALE / 2))
        box = (column - reach, row - reach, column + reach + 1, row + reach + 1)
        darkest, lightest = _tones(image, box)
        if min(abs(darkest - shape.stroke), abs(lightest - shape.stroke)) > 128:
            return False
    return True


def _sides(shape: Shape) -> Iterable[Point]:
    (x1, y1), (x2, y2) = shape.axis
    x, y, half = (x1 + x2) / 2, (y1 + y2) / 2, shape.breadth / 2
    length = math.hypot(x2 - x1, y2 - y1)
    across, up = ((y1 - y2) / length, (x2 - x1) / length) if length else (0.0, 1.0)
    return (x + across * half, y + up * half), (x - across * half, y - up * half)
