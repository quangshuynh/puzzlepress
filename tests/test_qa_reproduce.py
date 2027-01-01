"""Building the same source again, in a fresh process, must give the same file."""

import pytest
import yaml
from qa_helpers import changed, quality, small_book, small_interior

from puzzlepress.interior import build_interior, print_profile
from puzzlepress.qa.book import inspect_book
from puzzlepress.qa.model import Outcome
from puzzlepress.qa.reproduce import built_again

PROFILE = "paperback-8.5x11"


def save(project, folder):
    folder.mkdir(exist_ok=True)
    path = folder / "book.yaml"
    path.write_text(yaml.safe_dump(project.to_dict(), sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def build():
    return build_interior(small_book(), print_profile(PROFILE))


def compare(source, build, pdf=None):
    return built_again(source, PROFILE, pdf or build.pdf, build.manifest["interior_identity"])


def test_the_same_source_gives_the_same_file(tmp_path, build):
    finding = compare(save(small_book(), tmp_path / "book"), build)
    assert not finding.problems and finding.outcome is None
    assert "byte for byte" in finding.summary


def test_a_file_built_from_another_source_is_told_apart(tmp_path, build):
    newer = changed(small_book(), lambda data: data["build"].update(seed="99"))
    (problem,) = compare(save(newer, tmp_path / "book"), build).problems
    assert problem.message == (
        "The saved source builds a different book: it was edited after this file was built, "
        "or the file was built with another print profile or PuzzlePress version."
    )
    assert "Build the book again" in problem.remedy


def test_a_build_that_changes_by_itself_is_named(tmp_path, build):
    source = save(small_book(), tmp_path / "book")
    (problem,) = compare(source, build, build.pdf + b"\n% altered").problems
    assert problem.message == "Building the same source again gave a different file."


def test_a_source_that_no_longer_builds_is_an_error(tmp_path, build):
    source = save(small_book(), tmp_path / "book")
    source.write_text(source.read_text("utf-8").replace("target_ids:", "targets:"), "utf-8")
    (problem,) = compare(source, build).problems
    assert problem.message.startswith("The saved source does not build any more: ")


def test_a_second_build_that_takes_too_long_is_not_a_pass(tmp_path, build):
    source = save(small_book(), tmp_path / "book")
    identity = build.manifest["interior_identity"]
    finding = built_again(source, PROFILE, build.pdf, identity, seconds=0.01)
    assert finding.outcome is Outcome.NOT_EVALUATED


def test_the_second_build_leaves_nothing_behind(tmp_path, build, monkeypatch):
    import tempfile

    scratch = tmp_path / "temporary"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    compare(save(small_book(), tmp_path / "book"), build)
    assert list(scratch.iterdir()) == []


def test_the_report_always_says_whether_the_book_was_built_twice(tmp_path, build):
    unchecked = quality(small_interior()).check("reproducible")
    assert unchecked.outcome is Outcome.NOT_EVALUATED
    assert "puzzlepress book produce" in unchecked.summary
    source = save(small_book(), tmp_path / "book")
    report = inspect_book(
        small_book(), build.pdf, print_profile(PROFILE), lambda: compare(source, build)
    )
    assert report.check("reproducible").outcome is Outcome.PASSED
    assert report.complete
    assert [check.id for check in report.checks][:7] == [
        "print_file",
        "page_size",
        "page_count",
        "fonts",
        "black_ink",
        "reproducible",
        "page_order",
    ]
