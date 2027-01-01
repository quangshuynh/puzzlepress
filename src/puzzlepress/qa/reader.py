"""Read what a PDF actually prints: letters, shapes, pictures, fonts and pixels.

This reader uses PDFium. ReportLab writes PuzzlePress interiors and pypdf inspects
them after a build, so a mistake shared by those two is still seen here. It knows
nothing about puzzles or layouts and reports only what is on the page, in points
from the bottom-left corner of the page.
"""

import ctypes
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, NamedTuple

from PIL import Image

from .. import pdfium

POINTS_PER_INCH = 72
CURVE_PIECES = 8
LARGEST = 14_400.0  # Points: 200 inches, the largest page a PDF may have by its standard.
Point = tuple[float, float]


class UnreadablePdf(Exception):
    """A second reader cannot open the file, or not one of its pages."""


class Rect(NamedTuple):
    left: float
    bottom: float
    right: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom

    @property
    def center(self) -> Point:
        return (self.left + self.right) / 2, (self.bottom + self.top) / 2

    def grown(self, margin: float) -> "Rect":
        return Rect(
            self.left - margin, self.bottom - margin, self.right + margin, self.top + margin
        )

    def overlap(self, other: "Rect") -> "Rect | None":
        """The shared area, or None when the two do not overlap."""
        left, bottom = max(self.left, other.left), max(self.bottom, other.bottom)
        right, top = min(self.right, other.right), min(self.top, other.top)
        return Rect(left, bottom, right, top) if right > left and top > bottom else None

    def holds(self, other: "Rect", tolerance: float = 0.0) -> bool:
        return (
            other.left >= self.left - tolerance
            and other.bottom >= self.bottom - tolerance
            and other.right <= self.right + tolerance
            and other.top <= self.top + tolerance
        )


class Glyph(NamedTuple):
    """One printed character. Spaces are included: they separate words."""

    char: str
    baseline: float
    cell: Rect  # Advance width by font height.
    ink: Rect  # The outline's own box; empty for a space.
    size: float
    font: str
    gray: int  # 0 is black, 255 is white.
    color: bool  # The three channels differ, so it is not a shade of gray.


@dataclass(frozen=True)
class Shape:
    """A drawn path: a rule, frame, banner, tint, motif or answer capsule."""

    points: tuple[Point, ...]
    outline: Rect  # The path itself, without the half stroke outside it.
    axis: tuple[Point, Point]  # Centre line of the shape's own box, inside round ends.
    breadth: float  # The shorter side of that box.
    fill: int | None  # Gray level, or None when not filled.
    stroke: int | None
    width: float  # Stroke width.
    color: bool
    edges: tuple[tuple[Point, Point], ...] = ()  # Its outline in straight pieces.

    @property
    def painted(self) -> Rect:
        return self.outline if self.stroke is None else self.outline.grown(self.width / 2)


@dataclass(frozen=True)
class Picture:
    box: Rect
    pixels: tuple[int, int]
    color: bool

    @property
    def dpi(self) -> float:
        """Source pixels per printed inch on the coarser axis."""
        across = self.pixels[0] * POINTS_PER_INCH / self.box.width if self.box.width else math.inf
        down = self.pixels[1] * POINTS_PER_INCH / self.box.height if self.box.height else math.inf
        return min(across, down)


@dataclass(frozen=True)
class Font:
    name: str
    embedded: bool
    # OS/2 fsType of the embedded program; None when it has none or is not embedded.
    permission: int | None


@dataclass(frozen=True)
class Page:
    number: int  # 1-based physical page.
    width: float
    height: float
    trim: Rect
    rotation: int
    glyphs: tuple[Glyph, ...]
    shapes: tuple[Shape, ...]
    pictures: tuple[Picture, ...]
    fonts: tuple[Font, ...]
    annotations: int
    transparency: bool


class BookReader:
    """An open PDF. Each call holds the PDFium lock, so previews can run in between."""

    def __init__(self, library: Any, document: Any) -> None:
        self._library = library
        self._raw = library.raw
        self._document = document
        self._fonts: dict[int, Font] = {}
        self.page_count: int = len(document)
        self.bookmarks: int = sum(1 for _ in document.get_toc())
        self.encrypted: bool = self._raw.FPDF_GetSecurityHandlerRevision(document) != -1

    def page(self, number: int) -> Page:
        self._require(number)
        with pdfium.LOCK, self._loading(number):
            page = self._document[number - 1]
            try:
                self._check_size(page, number)
                text = page.get_textpage()
                try:
                    return self._read(page, text, number)
                finally:
                    text.close()
            finally:
                page.close()

    def render(self, number: int, dpi: float) -> Image.Image:
        """The page as printed in gray, one pixel per 1/dpi inch."""
        self._require(number)
        with pdfium.LOCK, self._loading(number):
            page = self._document[number - 1]
            try:
                self._check_size(page, number)
                bitmap = page.render(scale=dpi / POINTS_PER_INCH, grayscale=True)
                image: Image.Image = bitmap.to_pil().copy()
                bitmap.close()
            finally:
                page.close()
        return image

    @contextmanager
    def _loading(self, number: int) -> Iterator[None]:
        try:
            yield
        except self._library.PdfiumError as error:
            raise UnreadablePdf(f"page {number}: {error}") from error

    @staticmethod
    def _check_size(page: Any, number: int) -> None:
        width, height = page.get_size()
        if not (0 < width <= LARGEST and 0 < height <= LARGEST):
            inches = f"{width / POINTS_PER_INCH:g} x {height / POINTS_PER_INCH:g} in"
            raise UnreadablePdf(f"page {number} is {inches}, which is no page size.")

    def _require(self, number: int) -> None:
        if not 1 <= number <= self.page_count:
            raise IndexError(f"Page {number} of {self.page_count}")

    def _read(self, page: Any, text: Any, number: int) -> Page:
        raw = self._raw
        shapes: list[Shape] = []
        pictures: list[Picture] = []
        fonts: dict[str, Font] = {}
        for item in page.get_objects():
            if item.type == raw.FPDF_PAGEOBJ_PATH:
                shape = self._shape(item)
                if shape is not None:
                    shapes.append(shape)
            elif item.type == raw.FPDF_PAGEOBJ_IMAGE:
                pictures.append(self._picture(item))
            elif item.type == raw.FPDF_PAGEOBJ_TEXT:
                font = self._font(raw.FPDFTextObj_GetFont(item))
                fonts.setdefault(font.name, font)
        width, height = page.get_size()
        return Page(
            number,
            width,
            height,
            Rect(*page.get_trimbox()),
            page.get_rotation(),
            tuple(self._glyphs(text)),
            tuple(shapes),
            tuple(pictures),
            tuple(fonts[name] for name in sorted(fonts)),
            raw.FPDFPage_GetAnnotCount(page),
            bool(raw.FPDFPage_HasTransparency(page)),
        )

    def _glyphs(self, text: Any) -> Iterator[Glyph]:
        raw = self._raw
        loose = raw.FS_RECTF()
        x, y = ctypes.c_double(), ctypes.c_double()
        channels = [ctypes.c_uint() for _ in range(4)]
        name, flags = ctypes.create_string_buffer(256), ctypes.c_int()
        for index in range(text.count_chars()):
            if raw.FPDFText_IsGenerated(text, index) == 1:
                continue  # A separator PDFium adds between text objects; it is not printed.
            raw.FPDFText_GetLooseCharBox(text, index, loose)
            raw.FPDFText_GetCharOrigin(text, index, x, y)
            raw.FPDFText_GetFillColor(text, index, *channels)
            raw.FPDFText_GetFontInfo(text, index, name, 256, flags)
            red, green, blue = (channel.value for channel in channels[:3])
            yield Glyph(
                chr(raw.FPDFText_GetUnicode(text, index)),
                y.value,
                Rect(loose.left, loose.bottom, loose.right, loose.top),
                Rect(*text.get_charbox(index)),
                raw.FPDFText_GetFontSize(text, index),
                name.value.decode("utf-8", "replace"),
                _gray(red, green, blue),
                not red == green == blue,
            )

    def _font(self, handle: Any) -> Font:
        raw = self._raw
        key = ctypes.cast(handle, ctypes.c_void_p).value or 0
        known = self._fonts.get(key)
        if known is not None:
            return known
        buffer = ctypes.create_string_buffer(256)
        raw.FPDFFont_GetBaseFontName(handle, buffer, 256)
        embedded = raw.FPDFFont_GetIsEmbedded(handle) == 1
        permission = None
        if embedded:
            size = ctypes.c_size_t()
            raw.FPDFFont_GetFontData(handle, None, 0, size)
            data = (ctypes.c_uint8 * size.value)()
            raw.FPDFFont_GetFontData(handle, data, size.value, size)
            permission = _embedding_permission(bytes(data))
        name = buffer.value.decode("utf-8", "replace")
        font = Font(name.split("+", 1)[-1], embedded, permission)
        self._fonts[key] = font
        return font

    def _shape(self, item: Any) -> Shape | None:
        raw = self._raw
        x, y = ctypes.c_float(), ctypes.c_float()
        local: list[Point] = []
        steps: list[tuple[int, Point, bool]] = []
        for index in range(raw.FPDFPath_CountSegments(item)):
            segment = raw.FPDFPath_GetPathSegment(item, index)
            raw.FPDFPathSegment_GetPoint(segment, x, y)
            local.append((x.value, y.value))
            closes = bool(raw.FPDFPathSegment_GetClose(segment))
            steps.append((raw.FPDFPathSegment_GetType(segment), local[-1], closes))
        mode, stroked = ctypes.c_int(), ctypes.c_int()
        raw.FPDFPath_GetDrawMode(item, mode, stroked)
        if not local or (mode.value == 0 and not stroked.value):
            return None  # A clip or an empty path paints nothing.
        matrix = item.get_matrix()

        def placed(point: Point) -> Point:
            px, py = point
            return (
                matrix.a * px + matrix.c * py + matrix.e,
                matrix.b * px + matrix.d * py + matrix.f,
            )

        fill = self._tone(raw.FPDFPageObj_GetFillColor, item) if mode.value else None
        stroke = self._tone(raw.FPDFPageObj_GetStrokeColor, item) if stroked.value else None
        width = ctypes.c_float()
        raw.FPDFPageObj_GetStrokeWidth(item, width)
        scale = math.sqrt(abs(matrix.a * matrix.d - matrix.b * matrix.c))
        points = tuple(placed(point) for point in local)
        box = _bounds(local)
        start, end = _axis(box)
        return Shape(
            points,
            _bounds(points),
            (placed(start), placed(end)),
            min(box.width, box.height) * scale,
            None if fill is None else fill[0],
            None if stroke is None else stroke[0],
            width.value * scale if stroke is not None else 0.0,
            bool((fill and fill[1]) or (stroke and stroke[1])),
            tuple(
                (placed(a), placed(b))
                for a, b in _pieces(
                    steps, raw.FPDF_SEGMENT_MOVETO, raw.FPDF_SEGMENT_BEZIERTO, fill is not None
                )
            ),
        )

    def _tone(self, getter: Any, item: Any) -> tuple[int, bool]:
        red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
        getter(item, red, green, blue, alpha)
        values = red.value, green.value, blue.value
        return _gray(*values), len(set(values)) > 1

    def _picture(self, item: Any) -> Picture:
        raw = self._raw
        details = item.get_metadata()
        neutral = details.colorspace in (
            raw.FPDF_COLORSPACE_DEVICEGRAY,
            raw.FPDF_COLORSPACE_CALGRAY,
        ) or (details.colorspace == raw.FPDF_COLORSPACE_ICCBASED and details.bits_per_pixel <= 8)
        return Picture(Rect(*item.get_bounds()), item.get_px_size(), not neutral)


@contextmanager
def open_book(pdf: bytes) -> Iterator[BookReader]:
    """Open PDF bytes for reading; `UnreadablePdf` when PDFium cannot."""
    with pdfium.LOCK:
        library = pdfium.load()
        try:
            document = library.PdfDocument(pdf)
        except library.PdfiumError as error:
            raise UnreadablePdf(str(error)) from error
        reader = BookReader(library, document)
    try:
        yield reader
    finally:
        with pdfium.LOCK:
            document.close()


def _gray(red: int, green: int, blue: int) -> int:
    """The shade a black-ink press gives a colour: its Rec. 601 luminance."""
    if red == green == blue:
        return red
    return round(0.299 * red + 0.587 * green + 0.114 * blue)


def _bounds(points: "list[Point] | tuple[Point, ...]") -> Rect:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return Rect(min(xs), min(ys), max(xs), max(ys))


def _pieces(
    steps: "list[tuple[int, Point, bool]]", move: int, curve: int, closed: bool
) -> Iterator[tuple[Point, Point]]:
    """A path as straight pieces, each curve cut into `CURVE_PIECES` of them.

    `closed`: every part ends where it began, as a filled area does."""
    start = at = steps[0][1]
    index = 0
    while index < len(steps):
        kind, point, closes = steps[index]
        if kind == move:
            if closed and at != start:
                yield at, start
            start = at = point
        elif kind == curve and index + 2 < len(steps):
            a, b, (_, end, closes) = at, point, steps[index + 2]
            b2 = steps[index + 1][1]
            for piece in range(1, CURVE_PIECES + 1):
                t = piece / CURVE_PIECES
                weights = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3
                corners = (a, b, b2, end)
                following = (
                    sum(w * c[0] for w, c in zip(weights, corners, strict=True)),
                    sum(w * c[1] for w, c in zip(weights, corners, strict=True)),
                )
                yield at, following
                at = following
            index += 2
        else:
            yield at, point
            at = point
        if closes and at != start:
            yield at, start
            at = start
        index += 1
    if closed and at != start:
        yield at, start


def _axis(box: Rect) -> tuple[Point, Point]:
    """The centre line of a box along its longer side, ending where round ends begin."""
    x, y = box.center
    if box.width >= box.height:
        reach = (box.width - box.height) / 2
        return (x - reach, y), (x + reach, y)
    reach = (box.height - box.width) / 2
    return (x, y - reach), (x, y + reach)


def _embedding_permission(program: bytes) -> int | None:
    """fsType from a TrueType program's OS/2 table; None when the table is absent."""
    count = int.from_bytes(program[4:6], "big")
    for index in range(count):
        entry = program[12 + 16 * index : 28 + 16 * index]
        if entry[:4] == b"OS/2":
            offset = int.from_bytes(entry[8:12], "big")
            field = program[offset + 8 : offset + 10]
            return int.from_bytes(field, "big") if len(field) == 2 else None
    return None
