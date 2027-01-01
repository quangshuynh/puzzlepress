"""Everything the checks judge, gathered once from a finished PDF and its source."""

from dataclasses import dataclass
from functools import cached_property

from ..interior.spec import KDP, PrintSpecification
from ..models import Project
from .expected import ExpectedBook, ExpectedPuzzle, Kind, expected_book
from .grids import PrintedGrid, read_page
from .ink import DPI, PageInk, inspect_ink
from .pages import Answer, BookReading, PageReading, read_book
from .reader import Rect, open_book

SAME_SIZE = 0.5  # Points; a printer cannot cut finer.


@dataclass(frozen=True)
class PuzzlePages:
    """A puzzle with its printed grid and answer; None where the book lacks them."""

    puzzle: ExpectedPuzzle
    page: PageReading | None
    grid: PrintedGrid | None
    answer_page: PageReading | None
    answer: Answer | None


@dataclass(frozen=True)
class Evidence:
    project: Project
    spec: PrintSpecification
    reading: BookReading
    ink: tuple[PageInk, ...]
    bookmarks: int
    encrypted: bool

    @property
    def pages(self) -> tuple[PageReading, ...]:
        return self.reading.pages

    @property
    def book(self) -> ExpectedBook:
        return self.reading.book

    @cached_property
    def puzzles(self) -> tuple[PuzzlePages, ...]:
        found = []
        answers = {answer.puzzle: (page, answer) for page in self.pages for answer in page.answers}
        for puzzle in self.book.puzzles:
            page = self.reading.page_of(Kind.PUZZLE, puzzle.ordinal)
            open_grids = [g for g in page.printed.grids if not g.marks] if page else []
            answer_page, answer = answers.get(puzzle.ordinal, (None, None))
            found.append(
                PuzzlePages(
                    puzzle, page, open_grids[0] if open_grids else None, answer_page, answer
                )
            )
        return tuple(found)

    def number_on(self, page: PageReading) -> str:
        """The number a reader finds a page by: the printed one, or the one it stands for."""
        if page.number is not None:
            return page.number.text
        return page.expected.label if page.expected else str(page.printed.number)

    def is_right_hand(self, number: int) -> bool:
        return number % 2 == 1

    def has_right_size(self, number: int) -> bool:
        """Whether a page is as large as the book's paper, so that its cut edges are known."""
        page = self.pages[number - 1].printed.page
        width, height, _ = self.page_area(number)
        return abs(page.width - width) <= SAME_SIZE and abs(page.height - height) <= SAME_SIZE

    def page_area(self, number: int) -> tuple[float, float, Rect]:
        """The paper size a page must have, and where the trimmed page sits on it."""
        trim = self.spec.trim
        if not self.spec.bleed:
            return trim.width, trim.height, Rect(0, 0, trim.width, trim.height)
        bleed = KDP.interior_bleed
        left = 0 if self.is_right_hand(number) else bleed  # No bleed on the binding side.
        area = Rect(left, bleed, left + trim.width, bleed + trim.height)
        return trim.width + bleed, trim.height + 2 * bleed, area


def gather(project: Project, pdf: bytes, spec: PrintSpecification) -> Evidence:
    """Read and render every page. Raises `UnreadablePdf` when PDFium cannot open it."""
    pages, ink = [], []
    with open_book(pdf) as book:
        for number in range(1, book.page_count + 1):
            page = read_page(book.page(number))
            pages.append(page)
            ink.append(inspect_ink(page, book.render(number, DPI)))
        bookmarks, encrypted = book.bookmarks, book.encrypted
    reading = read_book(pages, expected_book(project))
    return Evidence(project, spec, reading, tuple(ink), bookmarks, encrypted)
