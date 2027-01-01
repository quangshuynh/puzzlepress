"""`book build` and `book quality`: every build comes with a quality report."""

import io
import json
import sys

import pytest
import yaml
from qa_helpers import changed, overprinted, small_book, text

from puzzlepress.cli import main

DATA, PAGE = "quality-report.json", "quality-report.md"


def save(tmp_path, project=None):
    folder = tmp_path / "book"
    folder.mkdir(exist_ok=True)
    data = (project or small_book()).to_dict()
    (folder / "book.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return folder


def run(capsys, *arguments):
    code = main([str(argument) for argument in arguments])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def book(tmp_path, capsys):
    """A saved book, its output folder and what `book build` said."""
    folder, output = save(tmp_path), tmp_path / "out"
    return folder, output, run(capsys, "book", "build", folder, "--output", output)


def test_every_build_writes_a_quality_report(book):
    _, output, (code, out, _) = book
    assert code == 0
    assert {path.name for path in output.iterdir()} == {
        "interior.pdf",
        "interior.json",
        DATA,
        PAGE,
    }
    assert "Quality: No errors; " in out and str(output / PAGE) in out
    report = json.loads((output / DATA).read_bytes())
    manifest = json.loads((output / "interior.json").read_bytes())
    assert report["pdf"]["sha256"] == manifest["pdf"]["sha256"]
    assert (output / PAGE).read_text("utf-8").startswith("# Quality report: ")


def test_a_build_that_prints_something_wrong_fails_but_keeps_the_file(tmp_path, capsys):
    def mutate(data):
        data["composition"]["front_matter"][2]["text"] = "Solutions begin on page 61."

    folder, output = save(tmp_path, changed(small_book(), mutate)), tmp_path / "out"
    code, out, err = run(capsys, "book", "build", folder, "--output", output)
    assert code == 1
    assert (output / "interior.pdf").is_file()
    assert "Not ready to print: 1 error" in out
    assert "PDF page 3: “Solutions begin on page 61”, but the answers begin on page 11." in err


def test_a_build_can_leave_the_report_out(tmp_path, capsys):
    folder, output = save(tmp_path), tmp_path / "out"
    code, out, _ = run(capsys, "book", "build", folder, "--output", output, "--no-report")
    assert code == 0 and "Quality" not in out
    assert not (output / DATA).exists()


def test_the_structured_build_result_carries_the_verdict(tmp_path, capsys):
    folder, output = save(tmp_path), tmp_path / "out"
    code, out, _ = run(capsys, "book", "build", folder, "--output", output, "--json")
    quality = json.loads(out)["quality"]
    assert code == 0
    assert quality["verdict"] == "passed_with_warnings" and quality["errors"] == 0
    assert quality["complete"] is False
    assert quality["report"] == str(output / PAGE)


def test_a_built_interior_can_be_checked_again(book, capsys):
    folder, output, _ = book
    before = (output / DATA).read_bytes()
    (output / DATA).unlink()
    code, out, _ = run(capsys, "book", "quality", folder, "--output", output)
    assert code == 0
    assert (output / DATA).read_bytes() == before
    assert "No errors; " in out and "Page count" in out and str(output / PAGE) in out


def test_checking_can_print_the_data_and_write_nothing(book, monkeypatch):
    folder, output, _ = book
    before = {path.name: path.stat().st_mtime_ns for path in output.iterdir()}
    printed = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", printed)
    code = main(["book", "quality", str(folder), "--output", str(output), "--json", "--no-write"])
    assert code == 0
    assert printed.buffer.getvalue() == (output / DATA).read_bytes()
    assert {path.name: path.stat().st_mtime_ns for path in output.iterdir()} == before


def test_an_altered_file_fails_the_check(book, capsys):
    folder, output, _ = book
    pdf = output / "interior.pdf"
    pdf.write_bytes(overprinted(pdf.read_bytes(), 6, lambda c: text(c, 5, 5, "Printed too low")))
    code, out, _ = run(capsys, "book", "quality", folder, "--output", output)
    assert code == 1
    assert "Not ready to print" in out and "PDF page 6" in out


def test_building_twice_is_one_option_away(book, capsys):
    folder, output, _ = book
    code, _, _ = run(capsys, "book", "quality", folder, "--output", output, "--reproduce")
    report = json.loads((output / DATA).read_bytes())
    assert code == 0 and report["complete"]


def test_a_second_build_that_was_not_made_is_no_success(book, capsys, monkeypatch):
    from puzzlepress.production import quality as production_quality
    from puzzlepress.qa.model import Finding

    late = Finding.not_evaluated("The second build was stopped after 15 minutes.")
    monkeypatch.setattr(production_quality, "built_again", lambda *_, **__: late)
    folder, output, _ = book
    for command in ("quality", "build"):
        code, out, err = run(capsys, "book", command, folder, "--output", output, "--reproduce")
        assert code == 1 and "stopped after 15 minutes" in out + err, command


def test_a_report_in_use_does_not_deny_the_interior(book, capsys, monkeypatch):
    from puzzlepress.interior import build
    from puzzlepress.interior.build import QUALITY_PAGE_NAME

    folder, output, _ = book
    move = build.replace_when_free

    def busy(old, new):
        if new.name == QUALITY_PAGE_NAME:
            raise PermissionError(13, "in use")
        move(old, new)

    monkeypatch.setattr(build, "replace_when_free", busy)
    code, out, err = run(capsys, "book", "build", folder, "--output", output)
    assert code == 1 and "no interior was written" not in err
    assert "The interior was written, its quality report was not" in err
    assert "Interior:" in out


def test_a_book_without_pages_is_told_so(tmp_path, capsys):
    from helpers import demo_variant

    folder = save(tmp_path, demo_variant(lambda data: data.pop("composition")))
    code, _, err = run(capsys, "book", "quality", folder, "--output", tmp_path / "out")
    assert code == 1 and "has no pages yet" in err


def test_there_must_be_an_interior_to_check(tmp_path, capsys):
    folder = save(tmp_path)
    code, _, err = run(capsys, "book", "quality", folder, "--output", tmp_path / "out")
    assert code == 1
    assert "interior.pdf is missing" in err and "book build" in err


def test_a_report_is_never_written_beside_another_book(book, tmp_path, capsys):
    _, output, _ = book
    other = changed(small_book(), lambda data: data["book"].update(id="another-book"))
    folder = tmp_path / "another"
    folder.mkdir()
    (folder / "book.yaml").write_text(yaml.safe_dump(other.to_dict()), encoding="utf-8")
    before = (output / DATA).read_bytes()
    code, _, err = run(capsys, "book", "quality", folder, "--output", output)
    assert code == 1 and "belongs to another book" in err
    assert (output / DATA).read_bytes() == before


def test_the_profile_the_book_was_built_with_is_the_one_checked(tmp_path, capsys):
    folder, output = save(tmp_path), tmp_path / "out"
    profile = ("--profile", "paperback-6x9-cream")
    code, _, _ = run(capsys, "book", "build", folder, "--output", output, *profile)
    assert code == 0
    code, out, _ = run(capsys, "book", "quality", folder, "--output", output)
    assert code == 0 and "Page size" not in out
    assert json.loads((output / DATA).read_bytes())["source"]["profile"] == "paperback-6x9-cream"
