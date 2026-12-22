"""What the authored source calls for, read without the engine's planner.

The planner and `qa.expected` are two readings of the same source. They must agree on
every page, or one of them is wrong.
"""

import random

import pytest
from coloring_helpers import composed_coloring_book
from helpers import demo_variant
from qa_helpers import interior, quality

from puzzlepress import load_project, validate_project
from puzzlepress.engines.registry import engine_for
from puzzlepress.publication import PageKind, build_publication
from puzzlepress.qa.expected import Kind, expected_book

KINDS = {
    PageKind.BLANK: Kind.BLANK,
    PageKind.DIVIDER: Kind.DIVIDER,
    PageKind.PUZZLE: Kind.PUZZLE,
    PageKind.PUZZLE_WORDS: Kind.WORDS,
    PageKind.SOLUTIONS: Kind.SOLUTIONS,
    PageKind.COLORING: Kind.DRAWING,
}
FRONT = (
    {"kind": "title_page"},
    {"kind": "copyright_page", "text": "Copyright line one.\nLine two."},
    {"kind": "instructions", "title": "How to Play", "text": "Find every word."},
)
BACK = (
    {"kind": "about", "title": "About", "text": "Made by hand."},
    {"kind": "notes", "title": "Notes"},
)


def random_book(seed):
    """A small word-search book with every composition choice drawn at random."""
    rng = random.Random(seed)

    def pick(*options):
        return rng.choice(options)

    def mutate(data):
        themes = iter(("Alpha", "Alpha", "Beta", "Beta", "Gamma", "Gamma", "Gamma"))
        for puzzle in data["word_search"]["puzzles"]:
            puzzle["theme"] = next(themes)
        puzzles = {"start": pick("any", "recto")}
        if rng.random() < 0.6:
            puzzles["dividers"] = {"start": pick("any", "recto"), "themes": []}
        if rng.random() < 0.5:
            puzzles["layout"] = "spread"
            if "dividers" not in puzzles:
                puzzles["start"] = "any"  # A spread cannot open on a right-hand page.
        solutions = {"placement": "omit"}
        if rng.random() < 0.8:
            solutions = {
                "placement": "end",
                "title": "Solutions",
                "per_page": pick(1, 2, 4, 6),
                "start": pick("any", "recto"),
            }
        front = [item for item in FRONT if rng.random() < 0.7]
        if rng.random() < 0.5:
            front.append({"kind": "contents", "title": "Contents"})
        data["composition"] = {
            "front_matter": front,
            "puzzles": puzzles,
            "solutions": solutions,
            "back_matter": [item for item in BACK if rng.random() < 0.6],
            "page_numbers": {
                "scheme": pick("continuous", "roman_front_matter") if front else "continuous",
                "show_front_matter": pick(True, False),
                "show_title_pages": pick(True, False),
                "show_solutions": pick(True, False),
                "show_back_matter": pick(True, False),
            },
        }
        if rng.random() < 0.5:
            names = ("book_title", "section")
            data["composition"]["running_heads"] = {"left": pick(*names), "right": pick(*names)}

    return demo_variant(mutate, puzzles=7)


@pytest.mark.parametrize("seed", range(40))
def test_the_source_and_the_planner_call_for_the_same_pages(seed):
    project = random_book(seed)
    _, plan = build_publication(project)
    expected = expected_book(project).pages
    assert [page.number for page in expected] == [page.index for page in plan.pages]
    for page, planned in zip(expected, plan.pages, strict=True):
        assert page.kind is KINDS.get(planned.kind, Kind.MATTER), page
        assert page.label == planned.number.label, page
        assert page.numbered == planned.number.displayed, page
        if planned.puzzle is not None:
            assert page.puzzles == (planned.puzzle.ordinal,), page
        if planned.solutions:
            assert page.puzzles == tuple(s.puzzle.ordinal for s in planned.solutions), page
        assert page.lists == tuple((entry.title, entry.page) for entry in planned.contents), page
        assert page.head == planned.running_head, page


@pytest.mark.parametrize(
    ("seed", "profile", "theme"),
    [
        (3, "paperback-8.5x11", None),
        (14, "paperback-8.5x8.5", "racing_orange"),
        (37, "paperback-5x8", None),
        (68, "paperback-8.25x6", "classic"),
        (111, "paperback-6x9", None),
    ],
)
def test_a_correct_book_raises_no_error_whatever_its_shape(seed, profile, theme):
    data = random_book(seed).to_dict()
    if theme is not None:
        data["interior"] = {"version": 2, "theme": theme}
    project = validate_project(data).require_project()
    report = quality(interior(project, profile), project, profile)
    found = [(check.id, p.message, p.severity) for check in report.checks for p in check.problems]
    assert [problem for problem in found if problem[2] == "error"] == []


def test_puzzles_carry_what_their_page_must_print():
    book = expected_book(random_book(3))
    puzzle = book.puzzles[0]
    assert (puzzle.ordinal, puzzle.id, puzzle.title) == (1, "p1", "Puzzle 1")
    assert puzzle.words and all(word == word.strip() for word in puzzle.words)
    assert (puzzle.columns, puzzle.rows) == (10, 8) or puzzle.columns > 0
    assert puzzle.level in {"gentle", "varied"}
    assert (1, 0) in puzzle.steps  # Every demo level allows left to right.


def test_pages_name_the_text_they_must_print():
    def mutate(data):
        data["book"]["subtitle"] = "A subtitle"
        data["composition"]["front_matter"] = list(FRONT)
        data["composition"]["puzzles"] = {
            "start": "any",
            "dividers": {
                "start": "any",
                "themes": [{"theme": "Variant", "title": "Part One", "text": "Warm up."}],
            },
        }

    project = demo_variant(mutate, puzzles=2)
    pages = expected_book(project).pages
    title, notice, how, divider = pages[:4]
    assert title.texts[:2] == (project.book.title, "A subtitle")
    assert notice.texts == ("Copyright line one.\nLine two.",)
    assert how.texts == ("How to Play", "Find every word.")
    assert divider.kind is Kind.DIVIDER and divider.texts == ("Part One", "Warm up.")
    solutions = next(page for page in pages if page.kind is Kind.SOLUTIONS)
    assert solutions.texts == (project.composition.solutions.title,)
    assert title.name == "the title page" and how.name == "“How to Play”"
    puzzle = next(page for page in pages if page.kind is Kind.PUZZLE)
    assert puzzle.name == "puzzle 1, “Puzzle 1”"


def test_a_blank_says_what_it_is_for():
    def mutate(data):
        data["composition"]["front_matter"] = [FRONT[0]]
        data["composition"]["puzzles"] = {"start": "recto"}

    pages = expected_book(demo_variant(mutate, puzzles=2)).pages
    assert pages[1].kind is Kind.BLANK
    assert pages[1].reason == "so that the puzzles start on a right-hand page"


@pytest.mark.parametrize("front", [0, 1, 2])
@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("scheme", ["continuous", "roman_front_matter"])
def test_coloring_pages_and_their_blank_backs_match_the_planner(tmp_path, front, reverse, scheme):
    if scheme == "roman_front_matter" and not front:
        pytest.skip("Roman numbering needs front matter")
    source = composed_coloring_book(
        tmp_path / "book",
        4,
        front=front,
        reverse=reverse,
        start="any" if front == 1 else "recto",
        dividers={0: "Part One", 2: "Part Two"},
        numbers={"scheme": scheme, "show_front_matter": True, "show_title_pages": reverse},
        back=[{"kind": "about", "title": "About", "text": "Synthetic."}],
    )
    data = load_project(source).project.to_dict()
    if front:
        data["composition"]["front_matter"].append({"kind": "contents", "title": "Contents"})
    project = validate_project(data).require_project()
    _, plan = engine_for(project).build_publication(project, source)
    expected = expected_book(project).pages
    assert [(page.number, page.kind, page.label, page.numbered) for page in expected] == [
        (
            planned.index,
            KINDS.get(planned.kind, Kind.MATTER),
            planned.number.label,
            planned.number.displayed,
        )
        for planned in plan.pages
    ]
    assert [page.lists for page in expected] == [
        tuple((entry.title, entry.page) for entry in planned.contents) for planned in plan.pages
    ]
