"""What a book's own pages promise, held against what they print."""

import pytest
from qa_helpers import changed, interior, problems, quality, small_book, small_interior

from puzzlepress.publishing.text import puzzle_claims
from puzzlepress.qa.model import Outcome, Severity

# The small book: puzzles 1 and 3 are 10 x 8 and run right or down; puzzles 2 and 4 are
# 10 x 10. Pages 6, 7, 9 and 10 hold the puzzles, pages 11 and 12 two answers each.


def told(text, **changes):
    """The findings when the How to Play page says `text`."""

    def mutate(data):
        data["composition"]["front_matter"][2]["text"] = text
        for path, value in changes.items():
            section, field = path.split("__")
            data[section][field] = value

    project = changed(small_book(), mutate)
    return quality(interior(project), project)


def notes(text, **changes):
    return problems(told(text, **changes), "promises")


@pytest.mark.parametrize(
    "text",
    [
        "Four word searches about the coast. Solutions begin on page 11, two to a page.",
        "Pages 6 and 9: 10 by 8 grids with 3 words, reading across or down.",
        "Pages 7 to 7: a 10 x 10 grid with 3 or 4 words, reading in any direction.",
        "The 10 x 10 grids hide words diagonally, down and backwards.",
        "Two easy puzzles come first. Each of them takes ten minutes.",
        "Mark each word as you find it. Write down the time you took.",
        "Answers are on pages 11 and 12.",
    ],
)
def test_promises_the_book_keeps_pass(text):
    assert notes(text) == []


def test_a_wrong_page_for_the_answers_is_an_error():
    check = told("Solutions begin on page 61.").check("promises")
    assert check.outcome is Outcome.FAILED
    assert [(p.page, p.message) for p in check.problems] == [
        (3, "“Solutions begin on page 61”, but the answers begin on page 11.")
    ]


def test_a_page_the_book_does_not_have_is_an_error():
    assert notes("See the chart on page 99.") == [
        (3, "“page 99” is not in this book. Its last numbered page is 13.")
    ]


BROKEN = [
    ("Sixty word searches await.", "Sixty word searches", "the book has 4 puzzles."),
    (
        "Answers are at the back, four to a page.",
        "four to a page",
        "the book prints 2 answers on a page.",
    ),
    (
        "Every puzzle is a 12 x 12 grid.",
        "12 x 12",
        "no grid has that size. The grids are 10 x 8 and 10 x 10.",
    ),
    ("Pages 6 to 7: 10 x 8 grids.", "Pages 6 to 7: 10 x 8", "puzzle 2 on page 7 is 10 x 10."),
    ("The 10 x 8 grids hold 12 to 14 words.", "12 to 14 words", "puzzle 1 has 3."),
    (
        "Words run in all eight directions.",
        "all eight directions",
        "the words here run in only 6: right, left, down, up, down-right and up-left.",
    ),
    (
        "In the 10 x 8 grids words may read backwards.",
        "backwards",
        "no word here reads that way.",
    ),
    (
        "In the 10 x 8 grids words also run diagonally.",
        "diagonally",
        "no word here runs that way.",
    ),
    (
        "Words run across and down.",
        "across and down",
        "some words also run diagonally and backwards. Puzzle 2 has one.",
    ),
    (
        "A large print book for everyone.",
        "large print",
        "the word lists are 13 pt. Large print starts at 16 pt.",
    ),
]


@pytest.mark.parametrize(("text", "phrase", "truth"), BROKEN)
def test_a_promise_the_book_breaks_is_a_warning(text, phrase, truth):
    check = told(text).check("promises")
    assert [(p.page, p.message) for p in check.problems] == [(3, f"“{phrase}”, but {truth}")]
    assert check.problems[0].severity is Severity.WARNING


def test_promised_answers_that_are_left_out_are_a_warning():
    found = notes("Answers are at the back.", composition__solutions={"placement": "omit"})
    assert found == [(3, "“Answers”, but the book prints no answers.")]


def test_the_title_is_read_too():
    project = changed(small_book(), lambda data: data["book"].update(subtitle="50 Coast Puzzles"))
    assert problems(quality(interior(project), project), "promises") == [
        (1, "“50 Coast Puzzles”, but the book has 4 puzzles.")
    ]


def test_a_book_that_promises_nothing_passes():
    assert quality(small_interior()).check("promises").outcome is Outcome.PASSED


@pytest.mark.parametrize(
    ("text", "counts"),
    [
        ("From 13 by 13 grids to 17 by 17 grids", []),
        ("13 x 13 grids", []),
        ("75 Coast, Harbour, Island & Lighthouse History Puzzles with Solutions", [75]),
        ("60 Minutes of Puzzles", []),
        ("100 Days Of Puzzles", []),
        ("Sixty word searches", [60]),
        ("60 themed puzzles", [60]),
        ("In 30 minutes, solve easy puzzles", []),
    ],
)
def test_puzzle_counts_are_read_from_titles_and_not_from_grid_sizes(text, counts):
    assert [number for _, number in puzzle_claims(text)] == counts
