"""Find words in a printed letter grid, independently of the generator and its checks.

The generator places words letter by letter and its own screening walks outward from
each cell. This module instead writes the grid out as strings, every row, column and
diagonal, and searches those strings for a word and its reversal.
"""

from collections.abc import Iterator, Sequence
from functools import lru_cache

Position = tuple[int, int]  # (column, row), from the top-left cell.
Span = tuple[Position, Position]  # A word's end cells, in reading order of position.


def appears(rows: tuple[str, ...], word: str) -> bool:
    """Whether `word` can be read anywhere in the grid, in any direction."""
    text = _every_line(rows)
    return word in text or word[::-1] in text


@lru_cache(maxsize=512)
def _every_line(rows: tuple[str, ...]) -> str:
    return "\n".join(text for text, _ in _lines(rows))


def occurrences(rows: Sequence[str], word: str) -> tuple[Span, ...]:
    """Every place `word` can be read, in any of eight directions, each counted once."""
    found: set[Span] = set()
    for text, cells in _lines(rows):
        for form in {word, word[::-1]}:
            at = text.find(form)
            while at >= 0:
                ends = sorted((cells[at], cells[at + len(form) - 1]))
                found.add((ends[0], ends[1]))
                at = text.find(form, at + 1)
    return tuple(sorted(found))


def spelled(rows: Sequence[str], start: Position, end: Position) -> str | None:
    """The letters from `start` to `end`; None unless they lie on one straight line."""
    (column, row), (last_column, last_row) = start, end
    across, down = last_column - column, last_row - row
    steps = max(abs(across), abs(down))
    if across and down and abs(across) != abs(down):
        return None
    step_x, step_y = (across > 0) - (across < 0), (down > 0) - (down < 0)
    path = [(column + step_x * i, row + step_y * i) for i in range(steps + 1)]
    if any(not (0 <= y < len(rows) and 0 <= x < len(rows[y])) for x, y in path):
        return None
    return "".join(rows[y][x] for x, y in path)


def covered(start: Position, end: Position) -> tuple[Position, ...]:
    """Every cell on the straight line between two cells, ends included."""
    (column, row), (last_column, last_row) = start, end
    across, down = last_column - column, last_row - row
    step_x, step_y = (across > 0) - (across < 0), (down > 0) - (down < 0)
    steps = max(abs(across), abs(down))
    return tuple((column + step_x * i, row + step_y * i) for i in range(steps + 1))


def _lines(rows: Sequence[str]) -> Iterator[tuple[str, tuple[Position, ...]]]:
    height, width = len(rows), len(rows[0]) if rows else 0
    paths: list[list[Position]] = [[(x, y) for x in range(width)] for y in range(height)]
    paths += [[(x, y) for y in range(height)] for x in range(width)]
    for offset in range(-(height - 1), width):
        paths.append([(offset + y, y) for y in range(height) if 0 <= offset + y < width])
    for total in range(width + height - 1):
        paths.append([(total - y, y) for y in range(height) if 0 <= total - y < width])
    for path in paths:
        yield "".join(rows[y][x] for x, y in path), tuple(path)
