"""The answers a built interior prints, read back from the file and held to the book's words."""

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from puzzlepress.answer_key import SolutionGrid, check_answer_key, marking_problem
from puzzlepress.interior import build_interior
from puzzlepress.interior.spec import PAPERBACK_LETTER
from puzzlepress.models import Project
from tests.helpers import SPELLINGS, demo_variant


def printed(project: Project, folder: Path) -> Path:
    pdf = folder / "interior.pdf"
    pdf.write_bytes(build_interior(project, PAPERBACK_LETTER).pdf)
    return pdf


@pytest.mark.parametrize("per_page", [1, 2, 4])
@pytest.mark.parametrize("change", SPELLINGS.values(), ids=SPELLINGS)
def test_a_correct_book_passes_however_its_texts_are_written(change, per_page, tmp_path) -> None:
    def edit(data):
        change(data)
        data["composition"]["solutions"]["per_page"] = per_page

    project = demo_variant(edit)
    result = check_answer_key(printed(project, tmp_path), project)
    assert result.issues == ()
    assert result.complete and result.puzzles == result.solutions == result.matched == 4


def swapped(pdf: Path, target: Path, replacements: dict[int, object]) -> Path:
    """A copy of `pdf` with some pages, counted from 1, replaced."""
    writer = PdfWriter()
    for number, page in enumerate(PdfReader(pdf).pages, 1):
        writer.add_page(replacements.get(number, page))
    with open(target, "wb") as stream:
        writer.write(stream)
    return target


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    """The demo prints its puzzles on PDF pages 5 to 8, its solutions on 9 and 10."""
    project = demo_variant(lambda d: d["composition"]["solutions"].update(per_page=2))
    return project, printed(project, tmp_path_factory.mktemp("answers"))


BLANK = PdfWriter().add_blank_page(612, 792)


def test_a_missing_solution_names_its_puzzle(book, tmp_path) -> None:
    project, pdf = book
    result = check_answer_key(swapped(pdf, tmp_path / "cut.pdf", {10: BLANK}), project)
    assert not result.complete
    assert (result.puzzles, result.solutions, result.matched) == (4, 2, 2)
    assert result.issues == (
        "By the Harbour (PDF page 7): no solution shows the same letters.",
        "Over the Dunes (PDF page 8): no solution shows the same letters.",
    )


def test_a_missing_puzzle_is_named_and_its_solution_stands_alone(book, tmp_path) -> None:
    project, pdf = book
    result = check_answer_key(swapped(pdf, tmp_path / "cut.pdf", {5: BLANK}), project)
    assert result.issues == (
        "Along the Shoreline: no page prints its words beside a grid that holds them all.",
        "PDF page 9: a solution belongs to no puzzle.",
    )


def test_solutions_of_another_edition_are_refused(book, tmp_path) -> None:
    project, pdf = book
    other = demo_variant(lambda d: d["build"].update(seed=d["build"]["seed"] + 1))
    pages = PdfReader(printed(other, tmp_path)).pages
    mixed = swapped(pdf, tmp_path / "mixed.pdf", {9: pages[8], 10: pages[9]})
    result = check_answer_key(mixed, project)
    assert result.matched == 0
    assert sum("no solution shows the same letters" in issue for issue in result.issues) == 4
    assert sum("belongs to no puzzle" in issue for issue in result.issues) == result.solutions


def test_a_puzzle_the_book_does_not_have_is_reported(book) -> None:
    _, pdf = book
    shorter = demo_variant(lambda d: d["word_search"]["puzzles"].pop(0))
    assert check_answer_key(pdf, shorter).issues == (
        "PDF page 5: this puzzle is not in the book.",
        "PDF page 9: a solution belongs to no puzzle.",
    )


def test_marks_must_spell_the_listed_words_and_nothing_else() -> None:
    rows = ("OAKX", "XXLX", "XXMX")
    oak, elm = {(0, 0), (1, 0), (2, 0)}, {(2, 1), (2, 2)}
    assert marking_problem(["Oak"], SolutionGrid(1, rows, frozenset(oak))) is None
    assert marking_problem(["Oak", "Klm"], SolutionGrid(1, rows, frozenset(oak | elm))) is None
    assert marking_problem(["Oak", "Klm"], SolutionGrid(1, rows, frozenset(oak))) == (
        "its solution does not mark Klm"
    )
    assert marking_problem(["Oak"], SolutionGrid(1, rows, frozenset(oak | elm))) == (
        "its solution marks 2 letters outside the listed words"
    )
