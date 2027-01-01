"""Tell the word list of a printed page from its other texts, without the book's source.

A list prints its words as the author wrote them: in capitals, in small letters or in
both. Its look therefore says little, but its puzzle does not: the words are the texts
that the letter grid spells, in one type size, in rows close together. A title that is
also a word stands apart in size or place. A text inside the list that the grid does not
spell is returned too, so that no reader of the page takes the list for complete.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from .qa.words import appears

ROW_LIMIT = 4.0  # Rows of one list are at most this many type sizes apart.
SAME_ROW = 0.3  # Of the type size.
MIN_LONE_LIST = 5  # Words in capitals, without a grid, that count as a list.

_DIGIT = re.compile(r"\d")
_NUMBER = re.compile(r"[\d ,–-]+|[ivxlcdm]+")
_CAPITALS = re.compile(r"[A-Z]+(?: [A-Z]+)*")


@dataclass(frozen=True)
class TextItem:
    """One text as the page prints it: where it starts, its type size and its weight."""

    x: float
    y: float
    size: float
    text: str
    bold: bool = False


@dataclass(frozen=True)
class PrintedList:
    words: tuple[TextItem, ...] = ()
    unknown: tuple[TextItem, ...] = ()  # In the list, but not in the grid.


def normalize_word(display: str) -> str:
    """The letters as a grid holds them: "Fuel pump" and "FUEL-PUMP" are both FUELPUMP."""
    plain = unicodedata.normalize("NFKD", display).upper()
    return "".join(c for c in plain if "A" <= c <= "Z")


def printed_list(items: Sequence[TextItem], rows: Sequence[str]) -> PrintedList:
    """The word list among `items`, which stand beside the letter grid `rows` or face it."""
    texts = [i for i in items if len(i.text) > 1]
    spelled = [i for i in texts if _is_spelled(i.text, rows)]
    block = _largest_block(spelled)
    if not block:
        return PrintedList()
    size = block[0].size
    heights = sorted({i.y for i in block})
    near = SAME_ROW * size
    in_rows = [
        i
        for i in texts
        if i.size == size and heights[0] - near <= i.y <= heights[-1] + near and i not in block
    ]
    if all(_CAPITALS.fullmatch(i.text) for i in block):
        # A row of its own above or below, in capitals like the list, belongs to it.
        pitch = _pitch(heights, size)
        in_rows += [
            i
            for i in texts
            if i.size == size
            and _CAPITALS.fullmatch(i.text)
            and (near < heights[0] - i.y <= pitch * 1.3 or near < i.y - heights[-1] <= pitch * 1.3)
        ]
    words = {normalize_word(i.text): i for i in reversed(block)}
    first = {id(i) for i in words.values()}
    return PrintedList(tuple(i for i in block if id(i) in first), tuple(in_rows))


def lone_list(items: Sequence[TextItem]) -> tuple[TextItem, ...]:
    """Words in capitals on a page whose grid cannot be read; empty when it has no list.

    Lines of a title are fewer, and the entries of a contents page end in page numbers."""
    numbered = [i for i in items if _NUMBER.fullmatch(i.text)]
    capitals = [
        i
        for i in items
        if len(i.text) > 1
        and _CAPITALS.fullmatch(i.text)
        and not any(n.x > i.x and abs(n.y - i.y) <= SAME_ROW * i.size for n in numbered)
    ]
    block = _largest_block(capitals)
    return tuple(block) if len(block) >= MIN_LONE_LIST else ()


def _is_spelled(text: str, rows: Sequence[str]) -> bool:
    form = normalize_word(text)
    return len(form) > 1 and not _DIGIT.search(text) and appears(rows, form)


def _largest_block(items: Sequence[TextItem]) -> list[TextItem]:
    """The most texts of one size in rows close together, in the order of `items`."""
    best: list[TextItem] = []
    for size in sorted({i.size for i in items}):
        group = sorted((i for i in items if i.size == size), key=lambda i: -i.y)
        block: list[TextItem] = []
        for item in group:
            if block and block[-1].y - item.y > ROW_LIMIT * size:
                best = max(best, block, key=len)
                block = []
            block.append(item)
        best = max(best, block, key=len)
    chosen = Counter(id(i) for i in best)
    return [i for i in items if id(i) in chosen]


def _pitch(heights: Sequence[float], size: float) -> float:
    gaps = [b - a for a, b in zip(heights, heights[1:], strict=False) if b - a > SAME_ROW * size]
    return median(gaps) if gaps else 1.6 * size
