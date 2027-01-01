"""Match every printed page with what the source calls for, by content alone.

A page is recognised by what it holds: its text, its word list, the words hidden in its
grid and the answers it marks. Where it sits in the file is compared afterwards, so a
lost, repeated or misplaced page is named instead of making every later page look wrong.
"""

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .expected import ExpectedBook, ExpectedPage, ExpectedPuzzle, Kind
from .grids import PrintedGrid, PrintedPage
from .text import SAME_LINE, Cell, printing, words_of
from .words import appears

ENOUGH = 0.5  # Holding half of what a page must hold identifies it.
PAGE_NUMBER = re.compile(r"[0-9]+|[ivxlc]+")


@dataclass(frozen=True)
class Answer:
    """One answer grid, filed under the puzzle its caption names."""

    puzzle: int
    grid: PrintedGrid
    reference: str | None  # The page its caption sends the reader to.


@dataclass(frozen=True)
class PageReading:
    printed: PrintedPage
    expected: ExpectedPage | None  # None: nothing in the source looks like this page.
    fit: float = 0.0  # How well both agree, from 0 to 1: nothing absent, nothing extra.
    number: Cell | None = None  # The page number as printed.
    absent: tuple[str, ...] = ()  # Authored text the page lacks.
    words: tuple[Cell, ...] = ()  # The word list as printed.
    absent_words: tuple[str, ...] = ()
    reference: str | None = None  # The page a puzzle sends the reader to for its answer.
    answers: tuple[Answer, ...] = ()
    listed: tuple[str | None, ...] = ()  # The page numbers beside a contents page's parts.
    stray: tuple[Cell, ...] = ()  # Printed text the source does not account for.


@dataclass(frozen=True)
class BookReading:
    book: ExpectedBook
    pages: tuple[PageReading, ...]  # Every printed page, in the order of the file.
    missing: tuple[ExpectedPage, ...]
    displaced: tuple[PageReading, ...]
    repeated: tuple[PageReading, ...]
    unknown: tuple[PageReading, ...]

    def page_of(self, kind: Kind, ordinal: int) -> PageReading | None:
        """The first printed page of this kind that holds a puzzle."""
        for page in self.pages:
            if page.expected and page.expected.kind is kind and ordinal in page.expected.puzzles:
                return page
        return None


def read_book(printed: Sequence[PrintedPage], book: ExpectedBook) -> BookReading:
    readings: dict[tuple[int, int], PageReading] = {}
    texts = [Counter(w for cell in page.cells for w in cell.text.split()) for page in printed]

    def reading(i: int, j: int) -> PageReading:
        if (i, j) not in readings:
            readings[i, j] = _read(printed[i], book.pages[j], book, texts[i])
        return readings[i, j]

    likely: dict[int, list[int]] = {}

    def looks_like(i: int) -> list[int]:
        """The source pages this printed page fits best; empty when it fits none."""
        if i not in likely:
            fits = [reading(i, j).fit for j in range(len(book.pages))]
            best = max(fits, default=0.0)
            likely[i] = [j for j, fit in enumerate(fits) if best >= ENOUGH and fit == best]
        return likely[i]

    def complete(i: int, j: int) -> bool:
        return reading(i, j).fit == 1

    found = dict(_align(len(printed), len(book.pages), complete, looks_like))
    left = [j for j in range(len(book.pages)) if j not in found.values()]
    displaced, repeated, unknown = [], [], []
    for i in range(len(printed)):
        if i in found:
            continue
        # A blank page has nothing that says where it belongs.
        likely_pages = [j for j in looks_like(i) if book.pages[j].kind is not Kind.BLANK]
        if not likely_pages:
            unknown.append(PageReading(printed[i], None))
            continue
        unused = [j for j in likely_pages if j in left]
        j = min(unused or likely_pages, key=lambda j: (abs(i - j), j))
        found[i] = j
        if unused:
            left.remove(j)
            displaced.append(reading(i, j))
        else:
            repeated.append(reading(i, j))
    strangers = {page.printed.number: page for page in unknown}
    return BookReading(
        book,
        tuple(
            reading(i, found[i]) if i in found else strangers[page.number]
            for i, page in enumerate(printed)
        ),
        tuple(book.pages[j] for j in left),
        tuple(displaced),
        tuple(repeated),
        tuple(unknown),
    )


def _align(
    printed: int,
    expected: int,
    complete: Callable[[int, int], bool],
    looks_like: Callable[[int], list[int]],
) -> list[tuple[int, int]]:
    """Pair printed pages with source pages, both in order, leaving out as few as possible."""
    first = 0
    while first < min(printed, expected) and complete(first, first):
        first += 1
    last = 0
    while last < min(printed, expected) - first and (
        complete(printed - 1 - last, expected - 1 - last)
    ):
        last += 1
    rows, columns = printed - first - last, expected - first - last
    alike = [{j - first for j in looks_like(first + r)} for r in range(rows)]
    longest = [[0] * (columns + 1) for _ in range(rows + 1)]
    for r in range(rows):
        for c in range(columns):
            longest[r + 1][c + 1] = (
                longest[r][c] + 1 if c in alike[r] else max(longest[r][c + 1], longest[r + 1][c])
            )
    middle: list[tuple[int, int]] = []
    r, c = rows, columns
    while r and c:
        if c - 1 in alike[r - 1]:
            r, c = r - 1, c - 1
            middle.append((first + r, first + c))
        elif longest[r][c] == longest[r - 1][c]:
            r -= 1
        else:
            c -= 1
    return [
        *((n, n) for n in range(first)),
        *reversed(middle),
        *((printed - last + n, expected - last + n) for n in range(last)),
    ]


class _Text:
    """The strings of a page that nothing has accounted for yet."""

    def __init__(self, cells: Sequence[Cell]) -> None:
        self.left = list(cells)

    def take(self, cells: Sequence[Cell]) -> None:
        taken = {id(cell) for cell in cells}
        self.left = [cell for cell in self.left if id(cell) not in taken]

    def find(self, text: str) -> bool:
        cells = printing(self.left, text)
        self.take(cells)
        return bool(cells)

    def beside(self, title: Cell) -> str | None:
        """The page number on the same line as a title, if there is one."""
        for cell in self.left:
            same_line = abs(cell.baseline - title.baseline) <= SAME_LINE
            if same_line and PAGE_NUMBER.fullmatch(cell.text):
                self.take([cell])
                return cell.text
        return None


def _read(
    page: PrintedPage, unit: ExpectedPage, book: ExpectedBook, printed: Counter[str]
) -> PageReading:
    """Read `page` as if it were `unit`: what is there, what is absent, what is extra."""
    if unit.kind is Kind.BLANK:
        empty = not (page.cells or page.grids or page.shapes or page.page.pictures)
        return PageReading(page, unit, float(empty))
    if unit.kind is Kind.DRAWING:
        text = _Text(page.cells)
        number = _page_number(text, unit)
        alone = len(page.page.pictures) == 1 and not page.grids
        fit = (alone + (not text.left)) / 2 if alone else 0.0
        return PageReading(page, unit, fit, number, stray=tuple(text.left))

    votes = [_share(text, printed) for text in (*unit.texts, *(title for title, _ in unit.lists))]
    puzzles = [book.puzzles[ordinal - 1] for ordinal in unit.puzzles]
    if unit.kind in (Kind.MATTER, Kind.DIVIDER, Kind.WORDS):
        votes.append(float(not page.grids))
    if unit.kind in (Kind.WORDS, Kind.PUZZLE):
        if _lists_words(unit, book):
            votes.append(_share(" ".join(puzzles[0].words), printed))
        if unit.kind is Kind.PUZZLE:
            open_grids = [grid for grid in page.grids if not grid.marks]
            votes.append(max((_hidden(grid, puzzles[0]) for grid in open_grids), default=0.0))
    elif unit.kind is Kind.SOLUTIONS:
        for puzzle in puzzles:
            marked = [grid for grid in page.grids if grid.marks]
            votes.append(max((_hidden(grid, puzzle) for grid in marked), default=0.0))
            votes.append(_share(puzzle.title, printed) if page.grids else 0.0)
    likely = sum(votes) / len(votes) if votes else 0.0
    if likely < ENOUGH:
        return PageReading(page, unit, likely)

    text = _Text(page.cells)
    number = _page_number(text, unit)
    absent = [] if _running_head(text, unit) else [unit.head or ""]
    absent += [wanted for wanted in unit.texts if not text.find(wanted)]
    listed: list[str | None] = []
    for title, _ in unit.lists:
        cells = printing(text.left, title)
        if not cells:
            absent.append(title)
        text.take(cells)
        listed.append(text.beside(cells[0]) if cells else None)
    words: tuple[Cell, ...] = ()
    absent_words: list[str] = []
    reference: str | None = None
    answers: tuple[Answer, ...] = ()
    if unit.kind in (Kind.WORDS, Kind.PUZZLE):
        puzzle = puzzles[0]
        if book.numbered_puzzles and not text.find(str(puzzle.ordinal)):
            absent.append(str(puzzle.ordinal))
        if unit.kind is Kind.PUZZLE and book.answer_reference is not None:
            reference = _reference(text, book.answer_reference)
        if _lists_words(unit, book):
            words, absent_words = _word_list(text, puzzle)
    elif unit.kind is Kind.SOLUTIONS:
        answers, untitled = _answers(text, page, puzzles, book.caption_reference)
        absent += untitled
    # A page that prints much else belongs elsewhere: every puzzle page of a theme also
    # prints the one line its divider asks for.
    extra = sum(len(cell.text.split()) for cell in text.left)
    votes.append(1 - extra / max(1, sum(printed.values())))
    return PageReading(
        page,
        unit,
        sum(votes) / len(votes),
        number,
        tuple(absent),
        words,
        tuple(absent_words),
        reference,
        answers,
        tuple(listed),
        tuple(text.left),
    )


def _lists_words(unit: ExpectedPage, book: ExpectedBook) -> bool:
    """Whether this page carries the word list: not a grid that faces its own list."""
    return unit.kind is Kind.WORDS or book.page_of(Kind.WORDS, unit.puzzles[0]) is None


def _share(text: str, printed: Counter[str]) -> float:
    wanted = Counter(words_of(text))
    return sum((wanted & printed).values()) / max(1, sum(wanted.values()))


def _hidden(grid: PrintedGrid, puzzle: ExpectedPuzzle) -> float:
    found = sum(appears(grid.rows, word) for word in puzzle.searches)
    return found / max(1, len(puzzle.words))


def _page_number(text: _Text, unit: ExpectedPage) -> Cell | None:
    """The number at the foot of the page: the lowest line, when it is one."""
    lowest = min(text.left, key=lambda cell: cell.baseline, default=None)
    if lowest is None:
        return None
    if unit.numbered:
        if not PAGE_NUMBER.fullmatch(lowest.text):
            return None
    elif lowest.text != unit.label or lowest.text in unit.texts:
        return None
    text.take([lowest])
    return lowest


def _running_head(text: _Text, unit: ExpectedPage) -> bool:
    """Whether the page's highest line is the running head it should have, if any."""
    if unit.head is None:
        return True
    highest = max((cell.baseline for cell in text.left), default=0.0)
    line = [cell for cell in text.left if highest - cell.baseline <= SAME_LINE]
    cells = printing(line, unit.head)
    text.take(cells)
    return bool(cells)


def _reference(text: _Text, template: str) -> str | None:
    """The page named by a line that follows an authored template around {page}."""
    pattern = _pattern(template)
    for cell in text.left:
        if match := pattern.fullmatch(cell.text):
            text.take([cell])
            return match[1]
    return None


def _pattern(template: str) -> re.Pattern[str]:
    """Matches an authored template with any page label in place of {page}."""
    before, *after = (re.escape(part) for part in template.strip().split("{page}"))
    if not before and not any(after):
        return re.compile(r"([0-9]+)")  # Nothing else tells the number from a word.
    return re.compile(before + r"(\S+?)" + r"\1".join(after))


def _word_list(text: _Text, puzzle: ExpectedPuzzle) -> tuple[tuple[Cell, ...], list[str]]:
    found: list[Cell] = []
    absent: list[str] = []
    for word in puzzle.words:
        cell = next((c for c in text.left if c.text.split() == word.split()), None)
        if cell is None:
            absent.append(word)
        else:
            found.append(cell)
            text.take([cell])
    return tuple(found), absent


def _answers(
    text: _Text, page: PrintedPage, puzzles: Sequence[ExpectedPuzzle], template: str
) -> tuple[tuple[Answer, ...], list[str]]:
    """Each answer grid with its caption, and the titles no caption prints."""
    pattern = _pattern(template)
    titles = {puzzle.ordinal: " ".join(words_of(puzzle.title)) for puzzle in puzzles}
    answers: list[Answer] = []
    unfiled: list[tuple[PrintedGrid, str | None]] = []
    for grid in page.grids:
        caption = _caption(text.left, grid, page.grids)
        reference = None
        if len(caption) > 1 and (match := pattern.fullmatch(caption[-1].text)):
            reference = match[1]
            text.take([caption.pop()])
        title = " ".join(word for cell in caption for word in cell.text.split())
        named = [o for o, wanted in titles.items() if wanted == title]
        if named:
            ordinal = max(named, key=lambda o: _hidden(grid, puzzles[o - puzzles[0].ordinal]))
            del titles[ordinal]
            text.take(caption)
            answers.append(Answer(ordinal, grid, reference))
        else:
            unfiled.append((grid, reference))
    untitled = list(titles.values())
    for grid, reference in unfiled:  # No caption names it: file it by the words it hides.
        remaining = [puzzle for puzzle in puzzles if puzzle.ordinal in titles]
        if remaining:
            ordinal = max(remaining, key=lambda puzzle: _hidden(grid, puzzle)).ordinal
            del titles[ordinal]
            answers.append(Answer(ordinal, grid, reference))
    return tuple(sorted(answers, key=lambda answer: answer.puzzle)), untitled


def _caption(cells: Sequence[Cell], grid: PrintedGrid, grids: Sequence[PrintedGrid]) -> list[Cell]:
    """The line directly above a grid, left to right."""

    def nearest(cell: Cell) -> PrintedGrid:
        beneath = [g for g in grids if g.box.top <= cell.baseline] or list(grids)
        row = max(g.box.top for g in beneath)
        same_row = [g for g in beneath if g.box.top > row - g.box.height / 2]
        return min(same_row, key=lambda g: abs(g.box.center[0] - cell.ink.center[0]))

    above = [c for c in cells if c.baseline >= grid.box.top and nearest(c) is grid]
    if not above:
        return []
    line = min(cell.baseline for cell in above)
    return sorted(
        (cell for cell in above if cell.baseline - line <= 0.2), key=lambda cell: cell.ink.left
    )
