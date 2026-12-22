"""Starter and placeholder text that would otherwise reach the printed book."""

import pytest
from qa_helpers import changed, interior, problems, quality, small_book, small_interior

from puzzlepress import load_project
from puzzlepress.creation import NewProject, create_project
from puzzlepress.qa.model import Outcome, Severity


def unfinished(project):
    return quality(interior(project), project).check("unfinished_text")


def noticed(notice):
    project = changed(
        small_book(),
        lambda data: data["composition"]["front_matter"][1].update(text=notice),
    )
    return [(p.page, p.message, p.severity) for p in unfinished(project).problems]


def test_a_finished_book_passes():
    check = quality(small_interior()).check("unfinished_text")
    assert check.outcome is Outcome.PASSED
    assert check.summary == "No starter or placeholder text is left."


def test_the_puzzle_every_new_book_starts_with_is_an_error(tmp_path):
    created = create_project(tmp_path, NewProject("word_search", "my-words", "My Words"))
    project = load_project(created.path).project
    check = unfinished(project)
    assert check.outcome is Outcome.FAILED
    # Once, on the puzzle's own page: its title also stands above its answer.
    assert [(p.page, p.message, p.puzzle) for p in check.problems] == [
        (
            2,
            "“Starter puzzle: replace before publishing” still says “replace before publishing”.",
            "starter-puzzle",
        )
    ]


def test_a_puzzle_still_called_what_studio_called_it_is_a_warning():
    project = changed(
        small_book(),
        lambda data: data["word_search"]["puzzles"][1].update(title="New puzzle"),
    )
    (problem,) = unfinished(project).problems
    assert (problem.message, problem.severity, problem.puzzle) == (
        "Puzzle 2 has the title every added puzzle starts with, “New puzzle”.",
        Severity.WARNING,
        "p2",
    )


@pytest.mark.parametrize(
    ("notice", "said"),
    [
        ("Placeholder notice for a demonstration.", "Placeholder"),
        ("Lorem ipsum dolor sit amet.", "Lorem ipsum"),
        ("Copyright 2026 by [insert your name here].", "insert your name here"),
        ("Published by Your Name Here.", "Your Name Here"),
        ("ISBN to be added.", "to be added"),
        ("TODO: write this page.", "TODO"),
        ("ISBN TBD", "TBD"),
    ],
)
def test_placeholder_text_is_a_warning_that_quotes_it(notice, said):
    assert noticed(notice) == [(2, f"“{notice}” still says “{said}”.", Severity.WARNING)]


@pytest.mark.parametrize(
    "notice",
    [
        "Copyright 2026 by the author. All rights reserved.",
        "Todo lo que ves esta en el libro.",  # Spanish: “everything you see”.
        "Look here to add your own notes. Replace the cap on your pen.",
        "The answers are added at the back.",
    ],
)
def test_ordinary_text_is_left_alone(notice):
    assert noticed(notice) == []


def test_both_pages_of_a_spread_report_a_title_once():
    project = changed(
        small_book(),
        lambda data: (
            data["composition"]["puzzles"].update(layout="spread"),
            data["word_search"]["puzzles"][0].update(title="Title to be decided"),
        ),
    )
    found = problems(quality(interior(project), project), "unfinished_text")
    assert [message for _, message in found] == [
        "“Title to be decided” still says “to be decided”."
    ]
