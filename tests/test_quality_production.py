"""A production run judges the printed pages and builds the book twice."""

import json

import pytest
import yaml
from coloring_helpers import composed_coloring_book
from qa_helpers import changed, small_book

from puzzlepress.interior import print_profile
from puzzlepress.production import quality as production_quality
from puzzlepress.production.produce import produce
from puzzlepress.production.rebuild import rebuild
from puzzlepress.qa.model import Finding

DATA, PAGE = "quality-report.json", "quality-report.md"


def save(tmp_path, project):
    folder = tmp_path / "book"
    folder.mkdir()
    text = yaml.safe_dump(project.to_dict(), sort_keys=False)
    (folder / "book.yaml").write_text(text, encoding="utf-8")
    return folder


def items(found, source="quality"):
    return [(item.code, item.message) for item in found if item.source == source]


def test_a_production_run_builds_the_book_twice_and_keeps_the_report(tmp_path):
    steps = []
    result = produce(save(tmp_path, small_book()), tmp_path / "out", progress=steps.append)
    data = json.loads((result.directory / DATA).read_bytes())
    assert data["complete"] is True
    assert {name for name, _, _ in result.files} >= {DATA, PAGE}
    assert steps.index("answer_key") < steps.index("quality") < steps.index("validation")
    assert items(result.validation.blocking) == []
    assert (
        "kept_out_words",
        "No words are listed to keep out of the grids, so nobody has looked for offensive "
        "words among the filler letters.",
    ) in items(result.validation.warnings)
    verified = " ".join(result.validation.verified)
    assert "a second PDF reader" in verified and "built twice" in verified


def test_what_is_wrong_on_a_page_blocks_the_release(tmp_path):
    def mutate(data):
        data["composition"]["front_matter"][2]["text"] = "Solutions begin on page 61."

    result = produce(save(tmp_path, changed(small_book(), mutate)), tmp_path / "out")
    assert not result.ready
    assert items(result.validation.blocking) == [
        (
            "promises",
            "“Solutions begin on page 61”, but the answers begin on page 11. (PDF page 3)",
        )
    ]
    assert "a second PDF reader" not in " ".join(result.validation.verified)


def test_a_second_build_that_did_not_happen_blocks_the_release(tmp_path, monkeypatch):
    late = Finding.not_evaluated("The second build was stopped after 15 minutes.")
    monkeypatch.setattr(production_quality, "built_again", lambda *_, **__: late)
    result = produce(save(tmp_path, small_book()), tmp_path / "out")
    assert items(result.validation.blocking) == [
        ("reproducible", "Not evaluated: The second build was stopped after 15 minutes.")
    ]


def test_many_problems_of_one_kind_are_counted_not_repeated(tmp_path):
    def mutate(data):
        lines = [f"See page {number}." for number in range(50, 60)]
        data["composition"]["front_matter"][2]["text"] = " ".join(lines)

    result = produce(save(tmp_path, changed(small_book(), mutate)), tmp_path / "out")
    found = items(result.validation.blocking)
    assert len(found) == 6
    assert found[-1] == (
        "promises",
        "Promises in the text: 5 more, all listed in quality-report.md.",
    )


def test_a_rebuilt_interior_gets_a_new_report(tmp_path):
    project = small_book()
    folder, output = save(tmp_path, project), tmp_path / "out"
    (step,) = rebuild(
        project, folder, output, print_profile("paperback-8.5x11"), ("build_interior",)
    )
    assert step.status == "succeeded"
    manifest = json.loads((output / "interior.json").read_bytes())
    data = json.loads((output / DATA).read_bytes())
    assert data["pdf"]["sha256"] == manifest["pdf"]["sha256"]


@pytest.fixture(scope="module")
def coloring(tmp_path_factory):
    folder = tmp_path_factory.mktemp("coloring")
    source = composed_coloring_book(folder / "book", 2, size=(2175, 2925))
    return produce(source, folder / "out")


def test_a_coloring_book_is_judged_too(coloring):
    data = json.loads((coloring.directory / DATA).read_bytes())
    outcomes = {check["id"]: check["outcome"] for check in data["checks"]}
    assert data["complete"] is True and data["errors"] == 0
    assert outcomes["reproducible"] == outcomes["page_order"] == "passed"
    assert not {"solvable", "difficulty"} & outcomes.keys()  # It has no puzzles.
    assert DATA in {name for name, _, _ in coloring.files}
    assert items(coloring.validation.blocking) == []
