"""Checks of how the pages print: margins, overlaps, sizes, lines, shading and pictures."""

from collections.abc import Iterator, Sequence

from ..interior.spec import KDP, to_inches
from .evidence import Evidence
from .file_checks import REBUILD, inches
from .grids import PrintedPage
from .model import Finding, Problem, Severity, counted
from .page_checks import quoted
from .puzzle_checks import joined
from .reader import Rect, Shape

ONE_PIXEL = 1.0  # Points: what the 144 DPI render can shift an edge by, twice over.
OVERHANG = 3.0  # Points: how far a large letter may lean out of its line, as the foot of a J does.
TOUCH = 0.5  # Points of shared ink, both ways, before two things count as overlapping.
THIN = 1.5  # Points: a filled area this thin reads as a line.
LIGHTEST = 0.10  # The share of black KDP suggests as a minimum for gray areas.
READABLE = 12.0  # Points. Clear-print guidance (RNIB) sets 12 pt as its minimum.
LAYOUT = "Choose another interior layout or theme on the Interior page, then build again."


# ---------------------------------------------------------------- margins


def margins(e: Evidence) -> Finding:
    count = len(e.pages)
    # Without the right size nobody knows the edges; `page_size` reports those pages.
    unknown = [n for n in range(1, count + 1) if not e.has_right_size(n)]
    if count and len(unknown) == count:
        return Finding.not_evaluated(
            "Every page has another size than this book, so nobody can say where it will be cut."
        )
    gutter = KDP.required_gutter(count)
    least = KDP.min_outside_margin_with_bleed if e.spec.bleed else KDP.min_outside_margin
    own = e.spec.margins
    limits = {
        "binding": (gutter or 0.0, own.inside),
        "outside": (least, own.outside),
        "top": (least, own.top),
        "bottom": (least, own.bottom),
    }
    problems: list[Problem] = []
    closest = {side: float("inf") for side in limits}
    for reading, ink in zip(e.pages, e.ink, strict=True):
        number = reading.printed.number
        if number in unknown:
            continue
        *_, area = e.page_area(number)
        # Artwork may run past the trim of a full-bleed page; its text may not.
        content = _text_box(reading.printed) if e.spec.bleed else ink.bounds
        if content is None:
            continue
        left, right = content.left - area.left, area.right - content.right
        binding, outside = (left, right) if e.is_right_hand(number) else (right, left)
        distances = {
            "binding": binding,
            "outside": outside,
            "top": area.top - content.top,
            "bottom": content.bottom - area.bottom,
        }
        for side, distance in distances.items():
            required, chosen = limits[side]
            closest[side] = min(closest[side], distance)
            at = f"Something prints {inches(max(0.0, distance))} in from the {side} edge"
            if distance < required - ONE_PIXEL:
                book = f" in a book of {count} pages" if side == "binding" else ""
                message = f"{at}. KDP asks for at least {to_inches(required):g} in{book}."
                problems.append(Problem(message, REBUILD, page=number))
            elif distance < chosen - OVERHANG:
                message = f"{at}, inside this book's margin of {to_inches(chosen):g} in."
                problems.append(Problem(message, REBUILD, Severity.WARNING, page=number))
    measured = ", ".join(
        f"{inches(distance)} in {side}"
        for side, distance in closest.items()
        if distance < float("inf")
    )
    found = f"Everything prints inside the margins. Closest: {measured}."
    if unknown:
        pages, have = ("page", "has") if len(unknown) == 1 else ("pages", "have")
        listed = joined([str(n) for n in unknown])
        found += f" Not measured: PDF {pages} {listed}, which {have} another size."
    return Finding(found, problems)


def _text_box(page: PrintedPage) -> Rect | None:
    boxes = [cell.ink for cell in page.cells] + [grid.box for grid in page.grids]
    if not boxes:
        return None
    return Rect(
        min(b.left for b in boxes),
        min(b.bottom for b in boxes),
        max(b.right for b in boxes),
        max(b.top for b in boxes),
    )


# ---------------------------------------------------------------- what shows


def everything_shows(e: Evidence) -> Finding:
    problems: list[Problem] = []
    for reading, ink in zip(e.pages, e.ink, strict=True):
        number = reading.printed.number
        letters = {id(cell) for grid in reading.printed.grids for cell in grid.letters}
        for cells, one, many, severity in (
            (
                ink.hidden,
                "is on this page but does not show",
                "are on this page but do not show",
                Severity.ERROR,
            ),
            (ink.cut, "is cut off", "are cut off", Severity.ERROR),
            (
                ink.faint,
                "prints so pale that it is hard to read",
                "print so pale that they are hard to read",
                Severity.WARNING,
            ),
        ):
            words = [cell for cell in cells if id(cell) not in letters]
            for cell in words:
                message = f"{quoted(cell.text)} {one}."
                problems.append(Problem(message, LAYOUT, severity, page=number))
            of_grid = len(cells) - len(words)
            if of_grid:
                verb = one if of_grid == 1 else many
                message = f"{counted(of_grid, 'letter')} of the grid {verb}."
                problems.append(Problem(message, LAYOUT, severity, page=number))
        if ink.lost:
            lines = "A line" if len(ink.lost) == 1 else f"{len(ink.lost)} lines"
            verb = "does" if len(ink.lost) == 1 else "do"
            message = f"{lines} drawn on this page {verb} not show."
            problems.append(Problem(message, LAYOUT, Severity.WARNING, page=number))
    return Finding("Every letter and line shows in full on the rendered pages.", problems)


# ---------------------------------------------------------------- overlaps


def overlaps(e: Evidence) -> Finding:
    problems = [
        Problem(message, LAYOUT, page=reading.printed.number)
        for reading in e.pages
        for message in dict.fromkeys(_overlaps(reading.printed))
    ]
    return Finding("Nothing prints over anything else.", problems)


def _overlaps(page: PrintedPage) -> Iterator[str]:
    cells = page.cells
    for first, second in _meeting([cell.ink for cell in cells]):
        a, b = cells[first], cells[second]
        if any(_meet(x.ink, y.ink) for x in a.glyphs for y in b.glyphs):
            yield f"{quoted(a.text)} and {quoted(b.text)} print over each other."
    for grid in page.grids:
        for cell in cells:
            if _meet(cell.ink, grid.box):
                yield f"{quoted(cell.text)} prints over the letter grid."
    for _ in _meeting([grid.box for grid in page.grids]):
        yield "Two letter grids print over each other."
    for shape in filter(_is_box, page.shapes):
        for cell in cells:
            if _touches(shape, cell.ink) and any(_touches(shape, g.ink) for g in cell.glyphs):
                yield _collision(shape, quoted(cell.text))
        for grid in page.grids:
            if _touches(shape, grid.box) and any(_touches(shape, c.ink) for c in grid.letters):
                yield _collision(shape, "the letter grid")
    for picture in page.page.pictures:
        for cell in cells:
            if _meet(picture.box, cell.ink):
                yield f"A picture prints over {quoted(cell.text)}."
        if any(_meet(picture.box, grid.box) for grid in page.grids):
            yield "A picture prints over the letter grid."


def _collision(shape: Shape, what: str) -> str:
    if shape.fill is None or min(shape.outline.width, shape.outline.height) <= THIN:
        return f"A line runs through {what}."
    return f"{what[0].upper()}{what[1:]} runs over the edge of a shaded area."


def _meet(first: Rect, second: Rect) -> bool:
    shared = first.overlap(second)
    return shared is not None and min(shared.width, shared.height) > TOUCH


def _meeting(boxes: Sequence[Rect]) -> Iterator[tuple[int, int]]:
    """Every pair of boxes that overlap, found by sweeping across the page."""
    order = sorted(range(len(boxes)), key=lambda i: boxes[i].left)
    for place, first in enumerate(order):
        for second in order[place + 1 :]:
            if boxes[second].left >= boxes[first].right:
                break
            if _meet(boxes[first], boxes[second]):
                yield min(first, second), max(first, second)


def _is_box(shape: Shape) -> bool:
    """Whether the path is a line or an upright rectangle, sharp or rounded.

    Slanted shapes fill only part of the box around them, so that box says nothing about
    what they touch.
    """
    box = shape.outline
    near = 0.35 * min(box.width, box.height) + 0.1
    corners = [(x, y) for x in (box.left, box.right) for y in (box.bottom, box.top)]
    return all(
        any(abs(x - px) <= near and abs(y - py) <= near for px, py in shape.points)
        for x, y in corners
    )


def _touches(shape: Shape, ink: Rect) -> bool:
    """Whether a box or line crosses ink instead of framing it or lying behind it."""
    shared = shape.painted.overlap(ink)
    if shared is None or shape.outline.holds(ink, TOUCH):
        return False
    if min(shape.painted.width, shape.painted.height) <= THIN:
        # A line is thinner than the usual allowance, so only its length has to reach in.
        return max(shared.width, shared.height) > TOUCH
    return min(shared.width, shared.height) > TOUCH


# ---------------------------------------------------------------- sizes and tones


def text_size(e: Evidence) -> Finding:
    problems: list[Problem] = []
    smallest = float("inf")
    for reading in e.pages:
        page = reading.printed
        small: dict[float, str] = {}
        for cell in page.cells:
            smallest = min(smallest, cell.size)
            if cell.size < KDP.min_font_size - 0.05:
                small.setdefault(round(cell.size, 1), quoted(cell.text))
        for grid in page.grids:
            smallest = min(smallest, grid.letter_size)
            if grid.letter_size < KDP.min_font_size - 0.05:
                small.setdefault(round(grid.letter_size, 1), "The letter grid")
        problems += [
            Problem(
                f"{what} is {size:g} pt. KDP asks for at least {KDP.min_font_size:g} pt.",
                LAYOUT,
                page=page.number,
            )
            for size, what in small.items()
        ]
    small_grids = [
        (item, item.grid)
        for item in e.puzzles
        if item.grid is not None and item.grid.letter_size < READABLE - 0.05
    ]
    if small_grids:
        first, _ = small_grids[0]
        sizes = sorted({round(grid.letter_size, 1) for _, grid in small_grids})
        span = f"{sizes[0]:g}" if len(sizes) == 1 else f"{sizes[0]:g} to {sizes[-1]:g}"
        numbers = joined(item.puzzle.ordinal for item, _ in small_grids)
        noun = "puzzle" if len(small_grids) == 1 else "puzzles"
        problems.append(
            Problem(
                f"Grid letters are only {span} pt in {noun} {numbers}.",
                f"Many readers need {READABLE:g} pt or more. Use a smaller grid for this level, "
                "a larger page, or the large-readability layout.",
                Severity.WARNING,
                page=first.page.printed.number if first.page else None,
            )
        )
    if smallest == float("inf"):
        return Finding.not_applicable("The book prints no text.")
    return Finding(f"The smallest type is {smallest:.1f} pt.", problems)


def line_weight(e: Evidence) -> Finding:
    problems: list[Problem] = []
    thinnest = float("inf")
    for reading in e.pages:
        page = reading.printed.page
        weights = [shape.width for shape in page.shapes if shape.stroke is not None]
        weights += [
            shape.breadth
            for shape in page.shapes
            if shape.fill is not None and shape.stroke is None and shape.breadth <= THIN
        ]
        if not weights:
            continue
        thinnest = min(thinnest, *weights)
        if min(weights) < KDP.min_line_weight - 0.005:
            message = (
                f"A line is {min(weights):.2g} pt thick. KDP asks for at least "
                f"{KDP.min_line_weight:g} pt."
            )
            problems.append(Problem(message, LAYOUT, page=page.number))
    if thinnest == float("inf"):
        return Finding.not_applicable("The book draws no lines.")
    return Finding(f"The thinnest line is {thinnest:.2f} pt.", problems)


def shading(e: Evidence) -> Finding:
    problems: list[Problem] = []
    shades: list[float] = []
    for reading in e.pages:
        page = reading.printed.page
        inks = [
            1 - shape.fill / 255
            for shape in page.shapes
            if shape.fill is not None and 0 < shape.fill < 255
        ]
        shades += inks
        if inks and min(inks) < LIGHTEST - 0.005:
            message = (
                f"A shaded area prints with {round(100 * min(inks))}% ink. KDP suggests at "
                f"least {round(100 * LIGHTEST)}%, or it may not show."
            )
            problems.append(Problem(message, LAYOUT, Severity.WARNING, page=page.number))
    if not shades:
        return Finding.not_applicable("The book prints no gray areas.")
    return Finding(f"The lightest gray area prints with {round(100 * min(shades))}% ink.", problems)


def pictures(e: Evidence) -> Finding:
    """Coarse pictures print as the author supplied them; whether KDP takes them is for
    the interior preflight to decide, which blocks publishing."""
    problems: list[Problem] = []
    coarsest = float("inf")
    for reading in e.pages:
        for picture in reading.printed.page.pictures:
            coarsest = min(coarsest, picture.dpi)
            if picture.dpi < KDP.min_image_dpi - 0.5:
                message = (
                    f"A picture prints at {picture.dpi:.0f} dots per inch. KDP asks for at "
                    f"least {KDP.min_image_dpi:g}."
                )
                remedy = "Use a larger original, or print the picture smaller."
                problems.append(
                    Problem(message, remedy, Severity.WARNING, page=reading.printed.number)
                )
    if coarsest == float("inf"):
        return Finding.not_applicable("The book prints no pictures.")
    return Finding(f"The coarsest picture prints at {coarsest:.0f} dots per inch.", problems)
