"""Strings on a printed page, rebuilt from letter positions alone."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .reader import Glyph, Rect

# Two letters of one string touch (a space is a character of its own); a gap wider
# than this share of the type size starts another string.
STRING_GAP = 0.35
SAME_LINE = 0.2  # Points between baselines that still count as one line.
# A PDF holds the letters of these joined characters, each on its own.
JOINED = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})


@dataclass(frozen=True)
class Cell:
    """One string as set: letters in a row, in one face, size and tone."""

    text: str
    ink: Rect
    baseline: float
    size: float
    font: str
    gray: int
    glyphs: tuple[Glyph, ...]


def strings(glyphs: Sequence[Glyph]) -> tuple[Cell, ...]:
    """Every string on the page in reading order: down the page, then left to right.

    Letters join in drawing order, so two strings printed over each other stay two
    strings instead of one shuffled line.
    """
    runs: list[list[Glyph]] = []
    for glyph in glyphs:
        if runs and _continues(runs[-1][-1], glyph):
            runs[-1].append(glyph)
        else:
            runs.append([glyph])
    cells = [cell for run in runs if (cell := _cell(run)) is not None]
    return tuple(_reading_order(cells))


def _continues(before: Glyph, glyph: Glyph) -> bool:
    if glyph.cell == before.cell:
        return True  # Joined letters, such as “ﬁ”: one shape, read as two letters.
    gap = glyph.cell.left - before.cell.right
    reach = STRING_GAP * glyph.size
    return (
        abs(before.baseline - glyph.baseline) <= SAME_LINE
        and before.font == glyph.font
        and abs(before.size - glyph.size) < 0.01
        and before.gray == glyph.gray
        and -reach <= gap <= reach
    )


def _cell(run: list[Glyph]) -> Cell | None:
    while run and run[-1].char.isspace():
        run = run[:-1]
    while run and run[0].char.isspace():
        run = run[1:]
    if not run:
        return None
    inked = [g.ink for g in run if not g.char.isspace()]
    first = run[0]
    return Cell(
        "".join(g.char for g in run),
        Rect(
            min(b.left for b in inked),
            min(b.bottom for b in inked),
            max(b.right for b in inked),
            max(b.top for b in inked),
        ),
        first.baseline,
        first.size,
        first.font,
        first.gray,
        tuple(run),
    )


def _reading_order(cells: list[Cell]) -> list[Cell]:
    ordered: list[Cell] = []
    line: list[Cell] = []
    for cell in sorted(cells, key=lambda c: -c.baseline):
        if line and line[0].baseline - cell.baseline > SAME_LINE:
            ordered += sorted(line, key=lambda c: c.glyphs[0].cell.left)
            line = []
        line.append(cell)
    return ordered + sorted(line, key=lambda c: c.glyphs[0].cell.left)


def words_of(text: str) -> list[str]:
    """The words of an authored text as a page prints them."""
    return text.translate(JOINED).split()


def holds(cells: Iterable[Cell], text: str) -> bool:
    """Whether the page prints `text` in one face and size, over any number of lines."""
    return bool(printing(cells, text))


def printing(cells: Iterable[Cell], text: str) -> tuple[Cell, ...]:
    """The strings that together print `text`; empty when the page does not hold it.

    Text wraps where the page needs it, so words are compared, not lines, but it fills
    the lines it is on: “Shore” is not found in “The Shore”. A string in another style
    between two lines (a number beside a title) does not interrupt.
    """
    wanted = words_of(text)
    if not wanted:
        return ()
    styles: dict[tuple[str, float], list[Cell]] = {}
    for cell in cells:
        styles.setdefault((cell.font, round(cell.size, 2)), []).append(cell)
    for lines in styles.values():
        for start in range(len(lines)):
            words: list[str] = []
            for end in range(start, len(lines)):
                words += lines[end].text.split()
                if words == wanted:
                    return tuple(lines[start : end + 1])
                if words != wanted[: len(words)]:
                    break
    return ()
