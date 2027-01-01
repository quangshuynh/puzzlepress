"""`book produce`: one reproducible run, protected sources, sorted validation."""

import json
import os
import shutil
from pathlib import Path

import pytest

from puzzlepress import load_project, renaming, validate_project
from puzzlepress.cli import main
from puzzlepress.cover_template import apply_template
from puzzlepress.cover_template_store import find_template
from puzzlepress.duplicates import compare_inventories
from puzzlepress.errors import ProjectError
from puzzlepress.inventory import Coverage, Inventory, InventoryPuzzle
from puzzlepress.production import release as release_folder
from puzzlepress.production.produce import (
    ProductionError,
    check_disjoint,
    classify,
    produce,
)
from puzzlepress.yaml_io import dump_project
from tests.cover_helpers import cover_project
from tests.helpers import demo_variant


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    """A previous book (source plus its built release folder) and a new cover book."""
    from puzzlepress.interior import build_interior, write_interior
    from puzzlepress.interior.spec import PAPERBACK_LETTER

    root = tmp_path_factory.mktemp("produce")
    previous = root / "previous book"
    previous.mkdir()
    old = demo_variant()
    (previous / "book.yaml").write_text(dump_project(old), encoding="utf-8")
    release = root / "releases" / "review 1"
    write_interior(build_interior(old, PAPERBACK_LETTER), release, previous)
    source, _ = cover_project(root / "new", puzzles=16, build_interior=False)
    return root, previous, release, source, len(old.word_search.puzzles)


def _files(directory):
    return {p.name: p.read_bytes() for p in sorted(directory.iterdir()) if p.is_file()}


def test_run_writes_every_artifact_and_is_reproducible(books) -> None:
    root, _, release, source, count = books
    first = produce(source, root / "run a", [release], expected_puzzles=count)
    second = produce(source, root / "run b", [release], expected_puzzles=count)
    names = set(_files(first.directory))
    assert {
        "interior.pdf",
        "interior.json",
        "preflight.json",
        "cover.pdf",
        "cover.json",
        "cover-preflight.json",
        "duplicate-report.json",
        "duplicate-report.md",
        "publishing-validation.json",
        "publishing-validation.md",
        "production.json",
        "quality-report.json",
        "quality-report.md",
        "answer-key.md",
    } <= names
    assert _files(first.directory) == _files(second.directory)
    manifest = json.loads((first.directory / "production.json").read_text(encoding="utf-8"))
    assert manifest["book_id"] == "composition-demo"
    assert {f["name"] for f in manifest["files"]} == names - {"production.json"}
    assert str(root) not in (first.directory / "production.json").read_text(encoding="utf-8")


def test_validation_is_sorted_and_never_claims_more_than_checked(books) -> None:
    root, _, release, source, count = books
    result = produce(source, root / "run c", [release], expected_puzzles=count)
    validation = json.loads((root / "run c" / "publishing-validation.json").read_bytes())
    assert set(validation) >= {"blocking", "warnings", "manual_review", "verified"}
    assert any(i["code"] == "physical_proof" for i in validation["manual_review"])
    assert "Nothing here is a KDP approval" in validation["note"]
    # The 16-puzzle book repeats the demo's word lists, so duplicates block it.
    assert any(i["source"] == "duplicates" for i in validation["blocking"])
    assert not result.ready
    assert any(v.startswith("Answer key: all 16") for v in validation["verified"])


def test_unconfirmed_previous_coverage_blocks(books) -> None:
    root, _, release, source, _ = books
    result = produce(source, root / "run d", [release])
    codes = [i.code for i in result.validation.blocking]
    assert "incomplete_coverage" in codes


@pytest.mark.parametrize("where", ["source", "previous", "release", "parent"])
def test_output_may_not_overlap_protected_folders(books, where) -> None:
    root, previous, release, source, _ = books
    target = {
        "source": source / "out",
        "previous": previous / "out",
        "release": release,
        "parent": release.parent.parent,
    }[where]
    with pytest.raises(ProductionError):
        produce(source, target, [previous, release])
    assert not (release / "production.json").exists()


def test_output_owned_by_another_book_is_refused(books) -> None:
    root, _, release, source, _ = books
    other = root / "other"
    other.mkdir()
    (other / "production.json").write_text('{"kind": "x"}', encoding="utf-8")
    with pytest.raises(ProductionError):
        produce(source, other, [release])


def test_missing_cover_and_no_previous_book_are_reported() -> None:
    validation = classify(None, None, False, None, None, None)
    assert [i.code for i in validation.blocking] == ["cover_not_configured"]
    assert "Cover page" in validation.blocking[0].message
    assert [i.code for i in validation.warnings] == ["no_previous_book"]
    assert validation.verified == ()


def test_words_an_earlier_book_used_are_left_to_the_author() -> None:
    def book(label: str, *words: str) -> Inventory:
        puzzle = InventoryPuzzle("p1", words, None, "verified")
        coverage = Coverage("complete", None, 1)
        return Inventory(label, "inventory", "x.json", "0" * 64, (puzzle,), coverage)

    def said(new: Inventory) -> dict[str, str]:
        report = compare_inventories(new, [book("volume-1", "BOLT", "VALVE", "ZINC")])
        validation = classify(None, None, False, report, None, None)
        assert not [i for i in validation.blocking if i.source == "duplicates"]
        assert any(text.startswith("Duplicates: no exact") for text in validation.verified)
        return {i.code: i.message for i in validation.manual if i.source == "duplicates"}

    assert said(book("new", "BOLT", "CAMSHAFT", "SPOKE")) == {
        "words_used_before": "1 of this book's 3 words is also in an earlier book. "
        "duplicate-report.md lists it; judge whether a reader of both will mind."
    }
    assert said(book("new", "BOLT", "CAMSHAFT", "SPOKE", "ZINC")) == {
        "words_used_before": "2 of this book's 4 words are also in an earlier book. "
        "duplicate-report.md lists them; judge whether a reader of both will mind."
    }
    assert said(book("new", "CAMSHAFT", "SPOKE")) == {}


def test_cli_produce_and_compare(books, capsys) -> None:
    root, previous, release, source, count = books
    out = root / "cli run"
    assert main(["book", "produce", str(source), "--output", str(out), "--previous", str(release),
                 "--expected-puzzles", str(count)]) == 1  # fmt: skip
    assert "Blocking failures" in capsys.readouterr().out
    assert main(["puzzle", "compare", str(previous), "--previous", str(release),
                 "--expected-puzzles", str(count), "--json"]) == 1  # fmt: skip
    report = json.loads(capsys.readouterr().out)
    assert report["counts"]["exact"] == count and report["coverage_complete"]
    assert main(["puzzle", "inventory", str(release), "--expected-puzzles", str(count)]) == 0
    assert json.loads(capsys.readouterr().out)["coverage"]["status"] == "complete"
    assert main(["puzzle", "inventory", str(release), "--output", str(release / "x.json")]) == 1


def test_photo_manifest_is_checked_and_its_archive_protected(books) -> None:
    from tests.cover_helpers import photo_bytes

    root, _, release, source, count = books
    archive = root / "cameras ü"
    archive.mkdir()
    (archive / "shot.jpg").write_bytes(photo_bytes(600, 400))
    manifest = root / "photos.yaml"
    manifest.write_text(
        f"photo_manifest_version: 1\nbase_directory: '{archive}'\nphotos: [shot.jpg]\n",
        encoding="utf-8",
    )
    with pytest.raises(ProductionError):
        produce(source, archive / "out", [release], count, photo_manifest=manifest)
    result = produce(source, root / "run p", [release], count, photo_manifest=manifest)
    assert (result.directory / "photo-check.json").is_file()
    assert any(i.code == "image_too_small" for i in result.validation.blocking)
    assert sorted(p.name for p in archive.iterdir()) == ["shot.jpg"]
    # On a smaller page the same photograph delivers more pixels per inch.
    small = produce(
        source, root / "run s", [release], count, photo_manifest=manifest, profile="paperback-6x9"
    )
    reports = [
        json.loads((d / "photo-check.json").read_bytes())
        for d in (result.directory, small.directory)
    ]
    assert [r["photos"][0]["max_dpi"] for r in reports] == [35.6, 43.2]


def test_a_book_may_leave_its_solutions_out(tmp_path) -> None:
    book = demo_variant(lambda d: d["composition"].update(solutions={"placement": "omit"}))
    source = tmp_path / "book"
    source.mkdir()
    (source / "book.yaml").write_text(dump_project(book), encoding="utf-8")
    run = produce(source, tmp_path / "out")
    validation = run.validation
    assert not [i for i in validation.blocking if i.source == "answer_key"]
    assert not [text for text in validation.verified if "Answer key" in text]
    (left,) = [i for i in validation.manual if i.source == "answer_key"]
    assert left.code == "solutions_not_printed"
    assert left.message == (
        "The book prints no solutions, as you chose. Decide how readers get them; "
        "answer-key.md lists where every word is."
    )
    assert "SHELL" in (run.directory / "answer-key.md").read_text(encoding="utf-8")


def test_a_cover_without_photographs_is_not_asked_about_them(tmp_path) -> None:
    project = demo_variant(lambda data: None, puzzles=16)
    template = find_template(None, "classic-puzzle-collection")
    cover = apply_template(template, project, 6.0).cover
    data = {**project.to_dict(), "cover": cover.to_dict()}
    source = tmp_path / "source"
    source.mkdir()
    (source / "book.yaml").write_text(
        dump_project(validate_project(data).require_project()), encoding="utf-8"
    )
    result = produce(source, tmp_path / "run")
    assert (result.directory / "cover.pdf").is_file()
    said = [i.message for i in result.validation.manual] + list(result.validation.verified)
    assert not [text for text in said if "photo" in text or "watermark" in text]
    assert "Check text legibility and RGB-to-CMYK color in the proof." in said
    assert any(text.startswith("Cover: wrap dimensions") for text in said)


def _edited(source, root):
    """A copy of the book with another seed, so that every file of its release differs."""
    copy = root / "edited"
    shutil.copytree(source, copy, dirs_exist_ok=True)
    data = load_project(copy).project.to_dict()
    data["build"]["seed"] = str(int(data["build"]["seed"]) + 1)
    (copy / "book.yaml").write_text(
        dump_project(validate_project(data).require_project()), encoding="utf-8"
    )
    return copy


@pytest.mark.parametrize("busy", ["answer-key.md", "production.json", "interior.pdf"])
def test_a_file_open_in_another_program_leaves_the_earlier_release_whole(
    books, monkeypatch, busy
) -> None:
    root, _, _, source, _ = books
    output = root / f"run busy {busy}"
    produce(source, output)
    (output / "notes.txt").write_text("mine", encoding="utf-8")
    before = _files(output)
    replace = os.replace

    def refuse(old, new):
        if Path(old) == output / busy or Path(new) == output / busy:
            raise PermissionError(13, "in use", str(new))
        replace(old, new)

    monkeypatch.setattr(renaming, "PAUSE", 0)
    monkeypatch.setattr(renaming.os, "replace", refuse)
    with pytest.raises(ProductionError) as raised:
        produce(_edited(source, root), output)
    monkeypatch.undo()
    (issue,) = raised.value.issues
    assert issue.code == "write_failed"
    assert busy in issue.message and "nothing was replaced" in issue.message
    assert _files(output) == before
    assert sorted(p.name for p in output.iterdir()) == sorted(before)  # No leftovers.


def test_a_new_run_removes_what_only_the_earlier_release_held(books) -> None:
    root, _, release, source, count = books
    output = root / "run retired"
    produce(source, output, [release], expected_puzzles=count)
    (output / "notes.txt").write_text("mine", encoding="utf-8")
    # A manifest of an earlier version listed every file it found in the folder.
    manifest = json.loads((output / "production.json").read_bytes())
    manifest["files"].append({"name": "notes.txt", "sha256": "0" * 64, "bytes": 4})
    (output / "production.json").write_text(json.dumps(manifest), encoding="utf-8")
    for _ in range(2):
        result = produce(source, output)
    left = set(_files(output))
    assert not {"duplicate-report.json", "duplicate-report.md"} & left
    assert "notes.txt" in left  # Not written by a run, so not removed by one.
    made = {name for name, _, _ in result.files}
    assert made == left - {"production.json", "notes.txt"}
    assert made < release_folder.MADE


@pytest.mark.parametrize("name", ["interior", "cover"])
def test_files_of_another_book_are_refused(books, name) -> None:
    root, _, _, source, _ = books
    output = root / f"foreign {name}"
    output.mkdir()
    (output / f"{name}.pdf").write_bytes(b"someone else's")
    with pytest.raises(ProductionError) as raised:
        produce(source, output)
    assert raised.value.issues[0].code == "output_collision"
    (output / f"{name}.json").write_text('{"book_id": "another"}', encoding="utf-8")
    with pytest.raises(ProductionError) as raised:
        produce(source, output)
    assert "belongs to another book" in raised.value.issues[0].message
    assert (output / f"{name}.pdf").read_bytes() == b"someone else's"


def test_a_failed_run_changes_nothing(books, monkeypatch) -> None:
    root, _, _, source, _ = books
    output = root / "run failed"
    produce(source, output)
    before = _files(output)

    def broken(*_, **__):
        raise OSError("disk full")

    monkeypatch.setattr("puzzlepress.answers.answers_markdown", broken)
    with pytest.raises(OSError, match="disk full"):
        produce(_edited(source, root), output)
    assert _files(output) == before
    assert sorted(p.name for p in output.iterdir()) == sorted(before)


def test_an_earlier_release_that_cannot_be_put_back_is_kept(tmp_path, monkeypatch) -> None:
    """A second refusal, while the first is being undone, may not cost the author a file."""
    output = tmp_path / "out"
    output.mkdir()
    for name in ("a.txt", "b.txt", "c.txt"):
        (output / name).write_text(f"old {name}")
    real, refused = release_folder.replace_when_free, []

    def busy(source, target):
        undoing = bool(refused)
        if source.name == ("b.txt" if undoing else "c.txt"):
            refused.append(source)
            raise PermissionError(13, "in use")
        real(source, target)

    monkeypatch.setattr(release_folder, "replace_when_free", busy)
    with (
        pytest.raises(ProductionError, match=r"b\.txt could not be put back"),
        release_folder.staging(output, "book") as staged,
    ):
        for name in ("a.txt", "b.txt", "c.txt"):
            (staged / name).write_text(f"new {name}")
        release_folder.move_in(staged, output)
    assert (output / "a.txt").read_text() == "old a.txt"
    assert (output / "c.txt").read_text() == "old c.txt"
    (kept,) = output.glob(f"{release_folder.STAGING}*/{release_folder.REPLACED}/b.txt")
    assert kept.read_text() == "old b.txt"


def test_an_inventory_beside_the_book_does_not_forbid_every_output(tmp_path) -> None:
    (tmp_path / "inventory.json").write_text("{}")
    output = tmp_path / "build"
    assert check_disjoint(output, [tmp_path / "inventory.json"]) == output.resolve()
    with pytest.raises(ProductionError):
        check_disjoint(tmp_path, [tmp_path / "inventory.json"])
    (tmp_path / "interior.pdf").write_bytes(b"")
    with pytest.raises(ProductionError):
        check_disjoint(output, [tmp_path / "interior.pdf"])


def test_a_refused_run_leaves_no_folder(books) -> None:
    root, _, _, source, _ = books
    with pytest.raises(ProjectError):
        produce(source, root / "never", [root / "not-there.json"])
    assert not (root / "never").exists()
