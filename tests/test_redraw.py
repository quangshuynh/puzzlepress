"""Another grid for one puzzle, or for every puzzle nobody has approved."""

import pytest

from puzzlepress.batch import generate_batch, generate_puzzle
from puzzlepress.errors import ProjectError
from puzzlepress.redraw import redraw_others, with_variant
from tests.helpers import demo_variant


def rows(project):
    return {p.id: p.puzzle.grid.rows for p in generate_batch(project).puzzles}


def variants(project):
    return {p.id: p.variant for p in project.word_search.puzzles}


def test_one_puzzle_generated_alone_equals_its_place_in_the_batch():
    project = demo_variant(puzzles=6)
    report = generate_batch(project)
    alone = [generate_puzzle(project, puzzle) for puzzle in project.word_search.puzzles]
    assert tuple(result for result, _ in alone) == report.puzzles
    own = [finding for _, findings in alone for finding in findings]
    assert own == [f for f in report.findings if f not in report.content.findings]


def test_one_puzzle_gets_another_grid_and_keeps_everything_else():
    before = demo_variant()
    first, *others = before.word_search.puzzles
    after = with_variant(before, first.id, 1)
    assert variants(after) == {**variants(before), first.id: 1}
    changed = {i for i in rows(before) if rows(before)[i] != rows(after)[i]}
    assert changed == {first.id}
    assert with_variant(after, first.id, 0) == before


def test_an_unknown_puzzle_or_impossible_variant_is_an_expected_error():
    project = demo_variant()
    with pytest.raises(ProjectError) as caught:
        with_variant(project, "missing", 1)
    assert caught.value.issues[0].code == "reference"
    with pytest.raises(ProjectError) as caught:
        with_variant(project, project.word_search.puzzles[1].id, 1000)
    (issue,) = caught.value.issues
    assert (issue.path, issue.code) == ("word_search.puzzles.1.variant", "range")


def test_approved_puzzles_keep_their_grids_when_the_others_are_redrawn():
    before = demo_variant(puzzles=5)
    approved = {"p2", "p4"}
    after = redraw_others(before, approved)
    old, new = rows(before), rows(after)
    assert {i for i in old if old[i] == new[i]} == approved
    again = rows(redraw_others(after, approved))
    assert all(again[i] not in (old[i], new[i]) for i in old if i not in approved)
    assert redraw_others(before, {f"p{n}" for n in range(1, 6)}) == before


def test_the_last_variant_starts_over_at_the_first_grid():
    project = demo_variant()
    first = project.word_search.puzzles[0].id
    after = redraw_others(with_variant(project, first, 999), set())
    assert variants(after)[first] == 0
