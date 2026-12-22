"""How a book asks for generation 2 and for another grid of the same words."""

import pytest

from puzzlepress.batch import derive_puzzle_seed, generate_batch
from puzzlepress.errors import ProjectError
from puzzlepress.identity import build_identity
from puzzlepress.interior import build_interior
from puzzlepress.interior.spec import PAPERBACK_LETTER
from puzzlepress.publication import plan_publication
from puzzlepress.publication_verification import verify_publication_plan
from puzzlepress.validation import validate_project
from tests.helpers import demo_variant


def book(version=2, unwanted=(), **puzzle):
    def change(data):
        if version is not None:
            data["word_search"]["generation_version"] = version
        if unwanted:
            data["word_search"]["quality"] = {"prohibited_words": list(unwanted)}
        data["word_search"]["puzzles"][1].update(puzzle)

    return demo_variant(change)


def grids(project):
    return {p.id: p.puzzle.grid.rows for p in generate_batch(project).puzzles}


def issues(data):
    return [(i.path, i.code, i.message) for i in validate_project(data).issues]


# ---------------------------------------------------------------- generation version


def test_a_book_without_a_version_keeps_generation_1_and_its_identity():
    plain, explicit = demo_variant(), book(version=1)
    assert "generation_version" not in plain.to_dict()["word_search"]
    assert explicit == plain and build_identity(explicit) == build_identity(plain)
    assert {p.puzzle.generation_version for p in generate_batch(plain).puzzles} == {1}


def test_a_book_can_choose_generation_2():
    project = book(unwanted=("cat", "dog"))
    assert project.to_dict()["word_search"]["generation_version"] == 2
    assert build_identity(project) != build_identity(book(version=1, unwanted=("cat", "dog")))
    report = generate_batch(project)
    assert report.success and not report.findings
    for item, shown in zip(report.puzzles, report.to_dict()["puzzles"], strict=True):
        assert item.puzzle.generation_version == item.puzzle.config.version == 2
        assert item.puzzle.config.avoid == ("CAT", "DOG")
        assert shown["puzzle"]["generation_version"] == 2
        assert shown["puzzle"]["config"]["avoid"] == ["CAT", "DOG"]
    first = generate_batch(book(version=1)).to_dict()["puzzles"][0]["puzzle"]
    assert "avoid" not in first["config"]  # Reports of existing books keep their shape.


@pytest.mark.parametrize("version", [0, 3, "2", True, 2.0, None])
def test_an_unknown_version_is_refused(version):
    data = demo_variant().to_dict()
    data["word_search"]["generation_version"] = version
    ((path, code, message),) = issues(data)
    assert (path, code) == ("word_search.generation_version", "version")
    assert "1 or 2" in message


def test_generation_2_names_the_words_that_hide_in_each_other():
    data = demo_variant().to_dict()
    bank = data["word_search"]["banks"][0]
    bank["entries"] += [
        {"id": "tide-pool", "display": "Tide pool"},
        {"id": "loop", "display": "Loop"},
    ]
    puzzle = data["word_search"]["puzzles"][0]
    puzzle["target_ids"] = [*puzzle["target_ids"], "loop", "tide-pool"]
    at = len(puzzle["target_ids"]) - 2
    assert validate_project(data).project is not None
    data["word_search"]["generation_version"] = 2
    ((path, code, message),) = issues(data)
    assert (path, code) == (f"word_search.puzzles.0.target_ids.{at}", "nested_target")
    assert message.startswith("Loop is part of Tide pool read backwards")


# ---------------------------------------------------------------- variants


def test_a_variant_draws_another_grid_for_that_puzzle_only():
    before, after = grids(book(version=None)), grids(book(version=None, variant=1))
    changed = {name for name in before if before[name] != after[name]}
    (target,) = changed
    assert target == book().word_search.puzzles[1].id
    assert grids(book(version=None, variant=2))[target] not in (before[target], after[target])
    assert grids(book(version=None, variant=1)) == after


def test_variant_0_is_the_original_grid_and_is_not_written():
    plain, zero = demo_variant(), book(version=None, variant=0)
    assert zero == plain and build_identity(zero) == build_identity(plain)
    assert all("variant" not in p for p in zero.to_dict()["word_search"]["puzzles"])
    assert book(variant=7).to_dict()["word_search"]["puzzles"][1]["variant"] == 7


def test_puzzle_seeds_of_existing_books_do_not_move():
    assert derive_puzzle_seed(2026, "garage") == derive_puzzle_seed(2026, "garage", 0)
    seeds = {derive_puzzle_seed(2026, "garage", variant) for variant in range(5)}
    assert len(seeds) == 5
    # First 8 bytes of SHA-256 over ["puzzlepress-word-search",1,2026,"garage",1].
    assert derive_puzzle_seed(2026, "garage", 1) == 16300836203990842574


@pytest.mark.parametrize("variant", [-1, 1000, "1", True, 1.0, None])
def test_an_impossible_variant_is_refused(variant):
    data = demo_variant().to_dict()
    data["word_search"]["puzzles"][1]["variant"] = variant
    ((path, code, message),) = issues(data)
    assert (path, code) == ("word_search.puzzles.1.variant", "range")
    assert "0 to 999" in message


def test_the_plan_check_derives_the_seed_with_the_variant():
    project = book(variant=3)
    report = generate_batch(project)
    plan = plan_publication(project, report)
    assert verify_publication_plan(plan, project, report).valid
    codes = {i.code for i in verify_publication_plan(plan, book(variant=4), report).issues}
    assert {"identity", "seed"} <= codes


def test_a_book_with_both_builds_a_verified_interior(tmp_path):
    project = book(unwanted=("cat",), variant=2)
    built = build_interior(project, PAPERBACK_LETTER, tmp_path)
    assert built.facts.page_count == len(built.plan.pages)


def test_too_many_screened_words_are_still_refused_once():
    data = demo_variant().to_dict()
    data["word_search"]["generation_version"] = 2
    data["word_search"]["quality"] = {"prohibited_words": ["c4t"]}
    ((path, code, _),) = issues(data)
    assert (path, code) == ("word_search.quality.prohibited_words.0", "characters")
    with pytest.raises(ProjectError):
        validate_project(data).require_project()
