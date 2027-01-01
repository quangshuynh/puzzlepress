"""What the authored source calls for, page by page, read without the planner.

`docs/book-composition.md` and `docs/coloring.md` state how a book's source becomes
pages. This module applies those rules to the source alone. It never sees the plan, the
generated puzzles or the layout, so a page that any of them loses, repeats or moves
cannot also be missing here.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from itertools import groupby

from ..coloring_config import ColoringBook
from ..composition import (
    Composition,
    MatterItem,
    MatterKind,
    NumberingScheme,
    PuzzleLayout,
    RunningHead,
    SectionStart,
    SolutionPlacement,
)
from ..content import WordSearchContent
from ..models import Project


class Kind(StrEnum):
    MATTER = "matter"  # Title, copyright, contents, instructions, about and notes pages.
    BLANK = "blank"
    DIVIDER = "divider"
    WORDS = "words"  # The word list of a puzzle that takes two pages.
    PUZZLE = "puzzle"
    SOLUTIONS = "solutions"
    DRAWING = "drawing"


@dataclass(frozen=True)
class ExpectedPuzzle:
    ordinal: int  # From 1, in the order the book prints them.
    id: str
    title: str
    theme: str
    words: tuple[str, ...]  # As printed in the word list.
    columns: int
    rows: int
    level: str
    steps: frozenset[tuple[int, int]]  # Directions its level allows, as (right, down).

    @property
    def searches(self) -> tuple[str, ...]:
        """The words as they are hidden in the grid: capital letters without spaces."""
        return tuple(search_form(word) for word in self.words)


@dataclass(frozen=True)
class ExpectedPage:
    number: int  # The page's place in the PDF, from 1. Odd pages are right-hand pages.
    kind: Kind
    name: str  # What a person calls it, for messages.
    label: str  # Its page number as a reader sees it, for example "iii" or "12".
    numbered: bool  # Whether the page prints that number.
    texts: tuple[str, ...] = ()  # Authored text the page must print.
    puzzles: tuple[int, ...] = ()  # Ordinals of the puzzles or answers it holds.
    reason: str = ""  # Why a blank page is there: "so that ..." or "as ...".
    lists: tuple[tuple[str, int], ...] = ()  # A contents page's parts, with the PDF page of each.
    head: str | None = None  # The running head at the top of the page.
    explains: bool = False  # Whether it tells the reader how to play.
    pictures: int = 0  # Photographs or drawings it prints.


@dataclass(frozen=True)
class ExpectedBook:
    pages: tuple[ExpectedPage, ...]
    puzzles: tuple[ExpectedPuzzle, ...]
    numbered_puzzles: bool = False  # Whether puzzle pages print the puzzle's own number.
    answer_reference: str | None = None  # Authored text around {page} on puzzle pages.
    caption_reference: str = "{page}"  # The same, beside each answer's title.

    def page_of(self, kind: Kind, ordinal: int) -> ExpectedPage | None:
        """The page of this kind that holds a puzzle (its grid, word list or answer)."""
        return next((p for p in self.pages if p.kind is kind and ordinal in p.puzzles), None)


class _Part(Enum):
    FRONT = "front matter"
    BODY = "body"
    ANSWERS = "answers"
    BACK = "back matter"


@dataclass(frozen=True)
class _Side:
    """A page that must fall on one side of the open book, and why."""

    right: bool
    reason: str
    # A blank that lets a section start on the right closes the part before it.
    closes: bool


@dataclass(frozen=True)
class _Unit:
    part: _Part
    kind: Kind
    name: str
    texts: tuple[str, ...] = ()
    puzzles: tuple[int, ...] = ()
    sides: tuple[_Side, ...] = ()
    blank_back: bool = False
    reason: str = ""
    begins: str | None = None  # The part of the book that starts here, as a reader knows it.
    contents: bool = False  # Lists the parts that begin after it.
    within: str | None = None  # The part its running head can name; None: it never has one.
    explains: bool = False
    opens: bool = False  # A title or copyright page.
    pictures: int = 0


def search_form(word: str) -> str:
    return "".join(word.split()).upper()


def expected_book(project: Project) -> ExpectedBook:
    """The pages the source calls for, in order, and the puzzles they hold."""
    composition = project.composition
    if composition is None:
        raise ValueError("A book without a composition has no pages")
    front = [_matter(item, project, _Part.FRONT) for item in composition.front_matter]
    back = [_matter(item, project, _Part.BACK) for item in composition.back_matter]
    puzzles: tuple[ExpectedPuzzle, ...] = ()
    if project.word_search is not None:
        puzzles = _puzzles(project.word_search)
        body = _puzzle_units(puzzles, project, composition) + _answer_units(puzzles, composition)
    elif project.coloring is not None:
        body = _drawing_units(project.coloring, composition)
    else:
        raise ValueError("A book without puzzles or drawings has no pages")
    pages = _paginate([*front, *body, *back], composition, project.book.title)
    style = project.interior
    if style is None:
        return ExpectedBook(pages, puzzles)
    return ExpectedBook(
        pages,
        puzzles,
        bool(style.puzzle_pages.puzzle_number),
        style.puzzle_pages.answer_reference,
        style.solution_pages.page_label or "{page}",
    )


def _puzzles(content: WordSearchContent) -> tuple[ExpectedPuzzle, ...]:
    banks = {bank.id: {e.id: e.display for e in bank.entries} for bank in content.banks}
    levels = {profile.id: profile.config for profile in content.profiles}
    puzzles = []
    for ordinal, puzzle in enumerate(content.puzzles, start=1):
        level = levels[puzzle.difficulty]
        puzzles.append(
            ExpectedPuzzle(
                ordinal,
                puzzle.id,
                puzzle.title,
                puzzle.theme,
                tuple(banks[puzzle.bank][target].strip(" ") for target in puzzle.target_ids),
                level.size.width,
                level.size.height,
                puzzle.difficulty,
                frozenset((direction.dx, direction.dy) for direction in level.directions),
            )
        )
    return tuple(puzzles)


def _matter(item: MatterItem, project: Project, part: _Part) -> _Unit:
    if item.kind is MatterKind.TITLE_PAGE:
        book = project.book
        details = (book.title, book.subtitle, book.author, book.imprint)
        texts = tuple(t for t in details if t)
        style = project.interior
        photo = style is not None and style.title_page.photo is not None
        return _Unit(part, Kind.MATTER, "the title page", texts, opens=True, pictures=int(photo))
    texts = tuple(t for t in (item.title, item.text) if t)
    if item.kind is MatterKind.CONTENTS:
        return _Unit(part, Kind.MATTER, "the contents page", texts, contents=True)
    name = "the copyright page" if item.title is None else f"“{item.title}”"
    return _Unit(
        part,
        Kind.MATTER,
        name,
        texts,
        begins=item.title,
        explains=item.kind is MatterKind.INSTRUCTIONS,
        opens=item.kind is MatterKind.COPYRIGHT_PAGE,
    )


def _puzzle_units(
    puzzles: Sequence[ExpectedPuzzle], project: Project, composition: Composition
) -> list[_Unit]:
    style = project.interior
    labelled = style is None or style.puzzle_pages.theme_label is not False
    spread = composition.puzzle_layout is PuzzleLayout.SPREAD
    dividers = composition.dividers
    photographed = {photo.theme for photo in style.dividers.photos} if style else set()
    units: list[_Unit] = []
    # The first page of the section carries the section's own starting side.
    sides = _right(composition.puzzles_start, "the puzzles start", closes=True)
    for theme, group in groupby(puzzles, key=lambda puzzle: puzzle.theme):
        within = theme
        if dividers is not None:
            entry = dividers.entry(theme)
            title = within = entry.title or theme
            credit = f"— {entry.attribution}" if entry.quote and entry.attribution else None
            texts = tuple(t for t in (title, entry.text, entry.quote, credit) if t)
            sides += _right(dividers.start, f"the “{title}” divider is", closes=False)
            name = f"the “{title}” divider"
            units.append(
                _Unit(
                    _Part.BODY,
                    Kind.DIVIDER,
                    name,
                    texts,
                    sides=sides,
                    begins=title,
                    pictures=int(theme in photographed),
                )
            )
            sides = ()
        begins = theme if dividers is None else None
        for puzzle in group:
            texts = (puzzle.title, *([theme] if labelled else []))
            name = f"puzzle {puzzle.ordinal}, “{puzzle.title}”"
            if spread:
                facing = _Side(False, "so that a word list faces its grid", closes=False)
                units.append(
                    _Unit(
                        _Part.BODY,
                        Kind.WORDS,
                        f"the word list of {name}",
                        texts,
                        (puzzle.ordinal,),
                        (*sides, facing),
                        begins=begins,
                        within=within,
                    )
                )
                sides, begins = (), None
            units.append(
                _Unit(
                    _Part.BODY,
                    Kind.PUZZLE,
                    name,
                    texts,
                    (puzzle.ordinal,),
                    sides,
                    begins=begins,
                    within=within,
                )
            )
            sides, begins = (), None
    return units


def _answer_units(puzzles: Sequence[ExpectedPuzzle], composition: Composition) -> list[_Unit]:
    policy = composition.solutions
    if policy.placement is not SolutionPlacement.END:
        return []
    units = []
    for first in range(0, len(puzzles), policy.per_page):
        ordinals = tuple(p.ordinal for p in puzzles[first : first + policy.per_page])
        name = (
            f"the answer to puzzle {ordinals[0]}"
            if len(ordinals) == 1
            else f"the answers to puzzles {ordinals[0]}–{ordinals[-1]}"
        )
        opening = first == 0
        units.append(
            _Unit(
                _Part.ANSWERS,
                Kind.SOLUTIONS,
                name,
                (policy.title,) if opening and policy.title else (),
                ordinals,
                _right(policy.start, "the answers start", closes=True) if opening else (),
                begins=policy.title if opening else None,
                within=None if opening else policy.title,
            )
        )
    return units


def _drawing_units(book: ColoringBook, composition: Composition) -> list[_Unit]:
    single = book.layout.blank_reverse
    start = SectionStart.ANY if composition.artwork is None else composition.artwork.start
    sides = _right(start, "the drawings start", closes=True)
    units: list[_Unit] = []
    ordinal = 0
    for page in book.pages:
        if page.divider is not None:
            title = page.divider.title
            sides += _right(SectionStart.RECTO, f"the “{title}” divider is", closes=True)
            units.append(
                _Unit(
                    _Part.BODY,
                    Kind.DIVIDER,
                    f"the “{title}” divider",
                    tuple(t for t in (title, page.divider.text) if t),
                    sides=sides,
                    blank_back=single,
                    begins=title,
                )
            )
        else:
            ordinal += 1
            artwork = book.artwork_by_id(page.artwork or "")
            title = f", “{artwork.title}”" if artwork is not None and artwork.title else ""
            if single:
                sides += _right(SectionStart.RECTO, "a single-sided drawing is", closes=True)
            units.append(
                _Unit(
                    _Part.BODY,
                    Kind.DRAWING,
                    f"drawing {ordinal}{title}",
                    sides=sides,
                    blank_back=single,
                    pictures=1,
                )
            )
        sides = ()
    return units


def _right(start: SectionStart, what: str, closes: bool) -> tuple[_Side, ...]:
    if start is not SectionStart.RECTO:
        return ()
    return (_Side(True, f"so that {what} on a right-hand page", closes),)


def _paginate(
    units: Sequence[_Unit], composition: Composition, book_title: str
) -> tuple[ExpectedPage, ...]:
    placed: list[_Unit] = []

    def blank(part: _Part, reason: str) -> None:
        placed.append(_Unit(part, Kind.BLANK, "a blank page", reason=reason))

    for unit in units:
        for side in unit.sides:
            next_is_right = len(placed) % 2 == 0
            if next_is_right is not side.right:
                blank(placed[-1].part if side.closes and placed else unit.part, side.reason)
        placed.append(unit)
        if unit.blank_back:
            blank(unit.part, "as the back of a single-sided page")

    policy = composition.page_numbers
    shown = {
        _Part.FRONT: policy.show_front_matter,
        _Part.BODY: policy.show_artwork is not False,  # Puzzle pages always print theirs.
        _Part.ANSWERS: policy.show_solutions,
        _Part.BACK: policy.show_back_matter,
    }
    roman = policy.scheme is NumberingScheme.ROMAN_FRONT_MATTER
    front = sum(unit.part is _Part.FRONT for unit in placed) if roman else 0
    heads = composition.running_heads

    def head(number: int, unit: _Unit) -> str | None:
        if heads is None or unit.within is None:
            return None
        names = heads.right if number % 2 else heads.left
        return book_title if names is RunningHead.BOOK_TITLE else unit.within

    parts = [(unit.begins, number) for number, unit in enumerate(placed, start=1) if unit.begins]
    return tuple(
        ExpectedPage(
            number,
            unit.kind,
            unit.name,
            _roman(number) if roman and unit.part is _Part.FRONT else str(number - front),
            shown[unit.part]
            and unit.kind not in (Kind.BLANK, Kind.DIVIDER)
            and (policy.show_title_pages or not unit.opens),
            unit.texts,
            unit.puzzles,
            unit.reason,
            tuple(part for part in parts if part[1] > number) if unit.contents else (),
            head(number, unit),
            unit.explains,
            unit.pictures,
        )
        for number, unit in enumerate(placed, start=1)
    )


def _roman(number: int) -> str:
    letters = ""
    for value, numeral in (
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ):
        letters += numeral * (number // value)
        number %= value
    return letters
