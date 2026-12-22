"""Strings on a printed page, rebuilt from letter positions alone."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .reader import Glyph, Rect

# Two letters of one string touch (a space is a character of its own); a gap wider
# than this share of the type size starts another string.
STRING_GAP = 0.35
SAME_LINE = 0.2  # Points between baselines that still count as one line.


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


def holds(cells: Iterable[Cell], text: str) -> bool:
    """Whether the page prints `text` in one face and size, over any number of lines."""
    return bool(printing(cells, text))


def printing(cells: Iterable[Cell], text: str) -> tuple[Cell, ...]:
    """The strings that together print `text`; empty when the page does not hold it.

    Text wraps where the page needs it, so words are compared, not lines. A string
    in another style between two lines (a number beside a title) does not interrupt.
    """
    wanted = text.split()
    if not wanted:
        return ()
    styles: dict[tuple[str, float], list[tuple[str, Cell]]] = {}
    for cell in cells:
        key = (cell.font, round(cell.size, 2))
        styles.setdefault(key, []).extend((word, cell) for word in cell.text.split())
    for words in styles.values():
        for start in range(len(words) - len(wanted) + 1):
            span = words[start : start + len(wanted)]
            if [word for word, _ in span] == wanted:
                return tuple(dict.fromkeys(cell for _, cell in span))
    return ()
