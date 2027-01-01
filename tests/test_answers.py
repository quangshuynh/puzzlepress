"""The answer key written beside a production: where every word is, as a page to read."""

import re

import pytest
from qa_helpers import interior, small_book

from puzzlepress.answers import answers_markdown
from puzzlepress.interior import print_profile
from puzzlepress.publication import build_publication
from puzzlepress.qa.evidence import gather

STEPS = {
    "right": (0, 1),
    "left": (0, -1),
    "down": (1, 0),
    "up": (-1, 0),
    "down right": (1, 1),
    "down left": (1, -1),
    "up right": (-1, 1),
    "up left": (-1, -1),
}


def answers(project):
    report, plan = build_publication(project)
    return answers_markdown(project, report, plan)


def sections(text):
    """Each puzzle's heading, the line under it and its rows of (word, row, column, way)."""
    for part in text.split("\n## ")[1:]:
        heading, _, rest = part.partition("\n")
        place = next(line for line in rest.splitlines() if line)
        rows = re.findall(r"^\| ([A-Z' -]+) \| (\d+) \| (\d+) \| ([a-z ]+) \|$", rest, re.M)
        yield heading, place, [(w, int(r), int(c), way) for w, r, c, way in rows]


@pytest.mark.parametrize("spread", [False, True], ids=["one page", "spreads"])
def test_every_answer_reads_its_word_from_the_printed_letters(spread):
    layout = {"layout": "spread"} if spread else {"start": "recto"}
    project = small_book(composition__puzzles=layout)
    evidence = gather(project, interior(project), print_profile("paperback-8.5x11"))
    found = list(sections(answers(project)))
    assert len(found) == len(evidence.puzzles) == 4
    for (heading, place, rows), printed in zip(found, evidence.puzzles, strict=True):
        assert heading == f"{printed.puzzle.ordinal}. {printed.puzzle.title}"
        assert [word for word, *_ in rows] == list(printed.puzzle.words)
        letters = printed.grid.rows
        for word, row, column, way in rows:
            down, right = STEPS[way]
            read = "".join(
                letters[row - 1 + down * n][column - 1 + right * n]
                for n in range(len(word.replace(" ", "")))
            )
            assert read == word.replace(" ", ""), (heading, word)
        # The numbers are the ones a reader sees on the pages.
        page = evidence.book.pages[printed.page.expected.number - 1]
        answer = evidence.book.pages[printed.answer_page.expected.number - 1]
        assert place.startswith(f"Page {page.label},")
        assert place.endswith(f"solution on page {answer.label}")


def test_a_book_that_leaves_its_solutions_out_still_has_an_answer_key():
    text = answers(small_book(composition__solutions={"placement": "omit"}))
    found = list(sections(text))
    assert len(found) == 4 and all(rows for _, _, rows in found)
    assert all(place.endswith("solution not printed in the book") for _, place, _ in found)


def test_the_key_says_what_it_covers_and_how_to_read_it():
    text = answers(small_book())
    words = sum(len(rows) for _, _, rows in sections(text))
    assert text.startswith("# Answer key: ")
    assert f"4 puzzles, {words} words." in text
    assert "Rows count from the top of the grid and columns from its left, both from 1." in text
    assert text.endswith("|\n")
