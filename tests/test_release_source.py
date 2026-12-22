"""A release records what it was made from, so a later edit can be named, not guessed."""

import pytest

from puzzlepress import load_project, validate_project
from puzzlepress.production.release import changed_since, made_from
from tests.helpers import ROOT


@pytest.fixture(scope="module")
def book():
    return load_project(ROOT / "books" / "publishing-demo").project


def edited(project, edit):
    data = project.to_dict()
    edit(data)
    return validate_project(data).require_project()


@pytest.mark.parametrize(
    "edit, changed",
    [
        (lambda d: None, ()),
        # Neither is printed or sent anywhere.
        (lambda d: d.update(catalog={"subject": "Gardens"}), ()),
        (lambda d: d["output"].update(directory="../elsewhere"), ()),
        (lambda d: d["book"].update(title="Another Title"), ("book",)),
        (lambda d: d["build"].update(seed=7), ("book",)),
        (lambda d: d.update(interior={"version": 1, "preset": "modern"}), ("interior",)),
        (lambda d: d["cover"].update(back_text="New words"), ("cover",)),
        (lambda d: d["publishing"].update(keywords=["garden puzzles"]), ("publishing",)),
        (lambda d: d.pop("cover"), ("cover",)),
    ],
)
def test_the_parts_that_changed_are_named(book, edit, changed) -> None:
    assert changed_since(made_from(book), made_from(edited(book, edit))) == changed


def test_a_release_from_before_the_record_says_only_what_it_can(book) -> None:
    now = made_from(book)
    old = {"build_identity": now["build_identity"]}
    without_cover = made_from(edited(book, lambda d: d.pop("cover")))
    assert changed_since(old, now) == changed_since(old, without_cover) == ()
    reseeded = made_from(edited(book, lambda d: d["build"].update(seed=7)))
    assert changed_since(old, reseeded) == ("book",)
    assert changed_since({}, now) == ("book",)
