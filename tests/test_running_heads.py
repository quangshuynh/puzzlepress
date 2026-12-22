"""Optional running heads: what they say, where they print, and how they are checked."""

from dataclasses import replace

import pytest
from coloring_helpers import composed_coloring_book
from helpers import DEMO
from qa_helpers import changed, interior, problems, quality, redrawn, small_book

from puzzlepress import build_identity, dump_project, load_project, parse_project, validate_project
from puzzlepress.book_cli import describe
from puzzlepress.interior import InteriorError, layout_interior
from puzzlepress.interior.build import answer_layouts
from puzzlepress.interior.design import resolve_design
from puzzlepress.interior.model import LetterGrid, TextLine
from puzzlepress.interior.spec import PAPERBACK_LETTER, print_profile
from puzzlepress.interior.validation import validate_layout
from puzzlepress.publication import PageKind, build_publication
from puzzlepress.publication_verification import verify_publication_plan

TITLE = "Seaside Word Searches"


def headed(heads=None, **changes):
    """`small_book` with running heads: the book's title on the left, the part on the right."""

    def add(data):
        data["composition"]["running_heads"] = heads or {}

    return changed(small_book(**changes), add)


def planned(project):
    report, plan = build_publication(project)
    verification = verify_publication_plan(plan, project, report)
    assert verification.valid, verification.issues
    return report, plan


def heads(plan):
    return {page.index: page.running_head for page in plan.pages if page.running_head is not None}


def drawn(layout):
    return {
        page.number: element
        for page in layout.pages
        for element in page.elements
        if isinstance(element, TextLine) and element.role == "running_head"
    }


def issues(data):
    return {(issue.path, issue.code) for issue in validate_project(data).issues}


# ---------------------------------------------------------------- source


def test_an_empty_section_turns_running_heads_on_with_both_choices_written_out():
    project = headed()
    assert project.to_dict()["composition"]["running_heads"] == {
        "left": "book_title",
        "right": "section",
    }
    assert parse_project(dump_project(project)) == project
    assert build_identity(project) != build_identity(small_book())


def test_unknown_choices_are_refused_where_they_stand():
    data = headed().to_dict()
    data["composition"]["running_heads"] = {"left": "author", "middle": "section"}
    path = "composition.running_heads"
    assert issues(data) == {(f"{path}.left", "choice"), (f"{path}.middle", "unknown_field")}


def test_a_book_without_running_heads_keeps_its_source_and_plan():
    project = load_project(DEMO).project
    assert "running_heads" not in project.to_dict()["composition"]
    _, plan = planned(project)
    assert all("running_head" not in page for page in plan.to_dict()["pages"])


def test_drawings_keep_the_whole_page(tmp_path):
    data = load_project(composed_coloring_book(tmp_path, 3)).project.to_dict()
    data["composition"]["running_heads"] = {}
    assert issues(data) == {("composition.running_heads", "not_applicable_for_engine")}


# ---------------------------------------------------------------- plan


def test_left_pages_name_the_book_and_right_pages_the_part():
    _, plan = planned(headed())
    # Page 11 opens the answers with their heading, so it needs no running head.
    assert heads(plan) == {6: TITLE, 7: "The Shore", 9: "Harbour", 10: TITLE, 12: TITLE}
    pages = plan.to_dict()["pages"]
    assert pages[6]["running_head"] == "The Shore" and "running_head" not in pages[7]
    assert describe(plan.pages[6], plan).endswith(" | head: The Shore")


def test_either_side_can_name_either():
    _, plan = planned(headed({"left": "section", "right": "book_title"}))
    assert heads(plan) == {6: "The Shore", 7: TITLE, 9: TITLE, 10: "Harbour", 12: "Solutions"}


def test_without_dividers_a_part_is_named_after_its_theme():
    project = changed(headed(), lambda data: data["composition"]["puzzles"].pop("dividers"))
    _, plan = planned(project)
    assert heads(plan) == {5: "Shore", 6: TITLE, 7: "Harbour", 8: TITLE, 10: TITLE}


def test_both_pages_of_a_spread_have_one():
    changes = {"composition__puzzles__start": "any", "composition__puzzles__layout": "spread"}
    _, plan = planned(headed(**changes))
    for page in plan.pages:
        if page.kind is PageKind.PUZZLE_WORDS:
            assert page.running_head == TITLE
        if page.kind is PageKind.PUZZLE:
            assert page.running_head == ("The Shore" if page.puzzle.theme == "Shore" else "Harbour")


@pytest.mark.parametrize(
    ("index", "text"), [(7, None), (7, "Harbour"), (8, "Harbour"), (11, "Solutions"), (4, TITLE)]
)
def test_a_wrong_running_head_never_passes_the_plan_check(index, text):
    project = headed()
    report, plan = planned(project)
    pages = tuple(
        replace(page, running_head=text) if page.index == index else page for page in plan.pages
    )
    found = verify_publication_plan(replace(plan, pages=pages), project, report).issues
    assert [(issue.path, issue.code) for issue in found] == [
        (f"pages.{index - 1}.running_head", "running_head")
    ]


# ---------------------------------------------------------------- layout


def test_it_stands_at_the_top_where_the_page_number_stands_below():
    report, plan = planned(headed())
    layout = layout_interior(plan, report, PAPERBACK_LETTER)
    assert not validate_layout(layout, plan, report)
    lines = drawn(layout)
    assert {number: line.text for number, line in lines.items()} == heads(plan)
    for number, line in lines.items():
        page = layout.pages[number - 1]
        content = page.frame.content
        folio = next(e for e in page.elements if getattr(e, "role", "") == "folio")
        assert (line.x, line.anchor, line.size) == (folio.x, folio.anchor, folio.size)
        assert content.top - line.bounds.top < 3
        others = [e.bounds.top for e in page.elements if e is not line]
        assert max(others) < line.bounds.y - 6


def test_it_moves_to_the_outer_edge_with_the_page_number():
    project = headed(interior__folio="outside")
    report, plan = planned(project)
    layout = layout_interior(plan, report, PAPERBACK_LETTER, resolve_design(project.interior))
    assert not validate_layout(layout, plan, report)
    for number, line in drawn(layout).items():
        content = layout.pages[number - 1].frame.content
        edge = line.bounds.right - content.right if number % 2 else line.bounds.x - content.x
        assert abs(edge) < 1


def test_a_layout_without_its_running_head_is_refused():
    report, plan = planned(headed())
    layout = layout_interior(plan, report, PAPERBACK_LETTER)
    page = layout.pages[6]
    without = replace(page, elements=tuple(e for e in page.elements if e.role != "running_head"))
    damaged = replace(layout, pages=(*layout.pages[:6], without, *layout.pages[7:]))
    found = validate_layout(damaged, plan, report)
    assert [(issue.code, issue.page) for issue in found] == [("running_head_mismatch", 7)]


def test_one_that_is_too_wide_is_refused_and_never_cut():
    title = "The Long Way Round the Harbour Wall Past Every Boat and Every Gull to the Old Pier"
    project = headed(composition__puzzles__dividers__themes__0__title=title)
    report, plan = planned(project)
    layout = layout_interior(plan, report, PAPERBACK_LETTER)
    assert drawn(layout)[7].text == title
    with pytest.raises(InteriorError) as caught:
        layout_interior(plan, report, print_profile("paperback-5x8"))
    issue = next(i for i in caught.value.issues if i.region == "running_head")
    assert (issue.code, issue.page) == ("text_overflow", 7)


@pytest.mark.parametrize("density", ["compact", "balanced", "spacious"])
def test_answers_never_print_smaller_than_their_choice_promises(density):
    project = headed(interior__density=density)
    report, plan = planned(project)
    spec = print_profile("paperback-5x8")  # Two answers above each other: height decides.
    choice = {f.per_page: f for f in answer_layouts(project, spec, (report, plan))}
    layout = layout_interior(plan, report, spec, resolve_design(project.interior))
    letters = {
        page.number: e.letter_size
        for page in layout.pages
        for e in page.elements
        if isinstance(e, LetterGrid) and e.role == "solution_grid"
    }
    assert choice[2].letter_size == pytest.approx(letters[11]) and letters[11] < letters[12]


# ---------------------------------------------------------------- the finished PDF


def test_the_finished_book_passes_every_check():
    project = headed()
    report = quality(interior(project), project)
    assert report.errors == 0
    assert "authored texts" in report.check("printed_text").summary


def test_a_lost_or_wrong_running_head_is_named():
    project = headed()

    def lost(page, element):
        return None if element.role == "running_head" and page.number == 7 else element

    def wrong(page, element):
        if getattr(element, "role", "") == "running_head" and page.number == 9:
            return replace(element, text="The Shore")
        return element

    found = problems(quality(redrawn(project, lost), project), "printed_text")
    assert found == [(7, "“The Shore” is not printed here.")]
    found = problems(quality(redrawn(project, wrong), project), "printed_text")
    assert found == [
        (9, "“Harbour” is not printed here."),
        (9, "“The Shore” is printed here, but the book's source does not contain it."),
    ]


def test_one_nobody_asked_for_is_named():
    pdf = interior(headed())
    found = problems(quality(pdf, small_book()), "printed_text")
    assert (7, "“The Shore” is printed here, but the book's source does not contain it.") in found
