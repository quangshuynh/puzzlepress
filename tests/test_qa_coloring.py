"""The checks of a coloring book: no puzzles, but pages, numbers and pictures count."""

import re

import pytest
from coloring_helpers import composed_coloring_book
from qa_helpers import interior, problems, quality, rearranged, redrawn

from puzzlepress import load_project
from puzzlepress.qa.model import Outcome
from puzzlepress.qa.report import report_markdown

# Title, copyright, drawing, back, divider, back, drawing, back.
PAGES = 8


@pytest.fixture(scope="module")
def coloring(tmp_path_factory):
    folder = tmp_path_factory.mktemp("coloring") / "book"
    composed_coloring_book(folder, 2, dividers={1: "By the Sea"}, size=(2175, 2925))
    project = load_project(folder).project
    return folder, project, interior(project, source_directory=folder)


@pytest.fixture(scope="module")
def report(coloring):
    return quality(coloring[2], coloring[1])


def test_a_finished_coloring_book_raises_no_false_alarm(report):
    assert len(report.pages) == PAGES
    outcomes = {check.id: check.outcome for check in report.checks}
    assert {id_ for id_, outcome in outcomes.items() if outcome is Outcome.FAILED} == set()
    assert {id_ for id_, outcome in outcomes.items() if outcome is Outcome.WARNING} == {
        "page_count"
    }


PUZZLE_WORDS = re.compile(r"\b(puzzles?|solutions?|answers?|word lists?|grids?)\b", re.I)


def test_the_report_never_speaks_of_puzzles(coloring, report):
    assert {check.area for check in report.checks} == {"file", "pages", "print"}
    said = [report_markdown(report).decode()]
    # A file that cannot be read lists the same checks.
    said.append(report_markdown(quality(b"not a PDF", coloring[1])).decode())
    for text in said:
        assert PUZZLE_WORDS.findall(text) == []


def test_the_report_says_what_it_leaves_to_the_preflight(report):
    assert "Which drawing prints on which page" in report.check("page_order").summary
    assert report.check("blank_pages").summary == (
        "3 blank pages are there as the back of a single-sided page."
    )


def test_a_drawing_page_must_print_its_number(coloring):
    folder, project, _ = coloring

    def edit(page, element):
        return None if page.number == 3 and getattr(element, "role", "") == "folio" else element

    pdf = redrawn(project, edit, source_directory=folder)
    assert problems(quality(pdf, project), "page_numbers") == [
        (3, "This page prints no page number. It should print 3.")
    ]


def test_a_missing_drawing_page_is_named(coloring):
    _, project, pdf = coloring
    without = rearranged(pdf, [1, 2, 3, 4, 5, 6])
    found = [message for _, message in problems(quality(without, project), "page_order")]
    assert any("Drawing 2" in message or "drawing 2" in message for message in found)
