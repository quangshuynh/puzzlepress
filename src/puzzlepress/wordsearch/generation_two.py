"""Generation 2: every word in one place, screened words kept out, directions spread evenly.

Placing and filling keep one promise at every step: a listed or screened word that can be
read in the grid lies wholly inside one placed word. A letter that would break it is not used.
"""

from collections import Counter
from random import Random

from .budget import Budget
from .models import (
    ALPHABET,
    Coordinate,
    Direction,
    GenerationConfig,
    GridSize,
    Placement,
    Target,
)


def place_and_fill(
    targets: tuple[Target, ...], config: GenerationConfig, rng: Random, budget: Budget
) -> tuple[dict[str, Placement], tuple[str, ...]] | None:
    """One pass over an empty grid; None when a word or a letter finds no room."""
    board = _Board(config.size, (*(target.search for target in targets), *config.avoid))
    used: Counter[Direction] = Counter()
    placements: dict[str, Placement] = {}
    order = list(targets)
    rng.shuffle(order)
    order.sort(key=lambda target: -len(target.search))
    for target in order:
        placement = _place(target, config, board, used, rng, budget)
        if placement is None:
            return None
        placements[target.id] = placement
        used[placement.direction] += 1
    if not _fill(board, rng, budget):
        return None
    return placements, board.rows()


def _place(
    target: Target,
    config: GenerationConfig,
    board: "_Board",
    used: Counter[Direction],
    rng: Random,
    budget: Budget,
) -> Placement | None:
    """The first free place in the direction used least so far, then in the next one."""
    directions = list(config.directions)
    rng.shuffle(directions)
    for direction in sorted(directions, key=used.__getitem__):
        starts = _starts(len(target.search), direction, config.size)
        rng.shuffle(starts)
        for start in starts:
            budget.spend()
            if board.place(target, start, direction, budget):
                return Placement(target.id, target.search, start, direction)
    return None


def _starts(length: int, direction: Direction, size: GridSize) -> list[Coordinate]:
    """Every first cell from which a word of this length stays inside the grid."""
    across, down = (length - 1) * direction.dx, (length - 1) * direction.dy
    return [
        Coordinate(x, y)
        for y in range(max(0, -down), size.height - max(0, down))
        for x in range(max(0, -across), size.width - max(0, across))
    ]


def _fill(board: "_Board", rng: Random, budget: Budget) -> bool:
    """Any letter with equal chance, among those that complete no listed or screened word."""
    for cell in board.empty():
        letters = ALPHABET
        while letters:
            budget.spend()
            letter = board.letters[cell] = rng.choice(letters)
            if not board.spells(cell):
                break
            letters = letters.replace(letter, "")
        else:
            return False
    return True


class _Board:
    """A grid that knows which placed words cover a cell and which words to watch for.

    Cells are numbered row by row inside a blank border, so a run of letters ends at the edge
    of the grid as it does at an empty cell.
    """

    def __init__(self, size: GridSize, words: tuple[str, ...]) -> None:
        self.size = size
        self.stride = size.width + 2
        self.letters = [""] * (self.stride * (size.height + 2))
        self.watched = {form for word in words for form in (word, word[::-1])}
        self.lengths = sorted({len(word) for word in words})
        self.holders: dict[int, set[str]] = {}

    def _rows(self) -> list[range]:
        firsts = (self.stride * (y + 1) + 1 for y in range(self.size.height))
        return [range(first, first + self.size.width) for first in firsts]

    def rows(self) -> tuple[str, ...]:
        return tuple("".join(self.letters[cell] for cell in row) for row in self._rows())

    def empty(self) -> list[int]:
        return [cell for row in self._rows() for cell in row if not self.letters[cell]]

    def place(
        self, target: Target, start: Coordinate, direction: Direction, budget: Budget
    ) -> bool:
        """Write a word unless a letter differs or another word would appear with it."""
        letters, word = self.letters, target.search
        first = self.stride * (start.y + 1) + start.x + 1
        step = self.stride * direction.dy + direction.dx
        cells = range(first, first + len(word) * step, step)
        if any(letters[cell] not in ("", letter) for cell, letter in zip(cells, word, strict=True)):
            return False
        new = [cell for cell in cells if not letters[cell]]
        for cell, letter in zip(cells, word, strict=True):
            letters[cell] = letter
            self.holders.setdefault(cell, set()).add(target.id)
        for cell in new:
            budget.spend()
            if self.spells(cell):
                break
        else:
            return True
        for cell in new:
            letters[cell] = ""
        for cell in cells:
            self.holders[cell].discard(target.id)
        return False

    def spells(self, cell: int) -> bool:
        """Whether a watched word runs through this cell outside every placed word."""
        letters, watched, reach = self.letters, self.watched, self.lengths[-1]
        for step in (1, self.stride, self.stride + 1, 1 - self.stride):
            text, first = letters[cell], cell
            while len(text) < reach and letters[first - step]:
                first -= step
                text = letters[first] + text
            at, end, following = len(text) - 1, len(text) - 1 + reach, cell + step
            while len(text) < end and letters[following]:
                text += letters[following]
                following += step
            for length in self.lengths:
                for start in range(max(0, at - length + 1), min(at, len(text) - length) + 1):
                    if text[start : start + length] in watched:
                        beginning = first + start * step
                        if not self._held(range(beginning, beginning + length * step, step)):
                            return True
        return False

    def _held(self, cells: range) -> bool:
        """Whether one placed word covers all these cells."""
        return bool(set.intersection(*(self.holders.get(cell, set()) for cell in cells)))
