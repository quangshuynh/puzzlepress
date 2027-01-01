import json
import os
import subprocess
import sys

import pytest

from puzzlepress import __version__, build_identity, dump_project, load_project
from puzzlepress.cli import main
from tests.helpers import demo_variant, installed_puzzlepress


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "puzzlepress", *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_version():
    result = run_cli("--version")
    assert result.returncode == 0
    assert result.stdout.strip() == f"PuzzlePress {__version__}"
    assert not result.stderr


def test_validate_and_inspect(example_path):
    result = run_cli("validate", example_path.parent)
    assert result.returncode == 0
    assert "Valid: automotive-word-search" in result.stdout
    assert not result.stderr
    result = run_cli("inspect", example_path)
    assert result.returncode == 0
    for expected in (
        "Title: Automotive Word Search",
        "Seed: 2026",
        "Schema version: 1",
        str(example_path),
        build_identity(load_project(example_path).project),
    ):
        assert expected in result.stdout


@pytest.mark.parametrize("command", ["book plan", "book audit", "inspect", "publish validate"])
def test_a_title_the_terminal_cannot_show_is_escaped_not_a_crash(tmp_path, command):
    """Output that is piped on Windows has a small character set; so has an old console."""

    def rename(data):
        data["book"]["title"] = "From \u0391 to \u03a9"
        data["word_search"]["puzzles"][0]["title"] = "\u0391 Greek Start"

    book = tmp_path / "book.yaml"
    book.write_text(dump_project(demo_variant(rename)), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "puzzlepress", *command.split(), str(book)],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    assert b"Traceback" not in result.stderr
    assert result.stdout


@pytest.mark.parametrize(
    "command",
    [
        "puzzle inventory {book}",
        "puzzle compare {book} --json",
        "book produce {book} --output {out} --json",
        "book plan {book} --json",
    ],
)
def test_printed_json_is_plain_ascii_whatever_the_terminal_shows(tmp_path, command):
    """An escape for a character the terminal lacks is not JSON unless JSON wrote it."""

    def rename(data):
        data["book"]["title"] = "Caf\u00e9 \u201cOne\u201d"
        data["word_search"]["puzzles"][0]["title"] = "At the Caf\u00e9 \u201cOne\u201d"

    book = tmp_path / "source" / "book.yaml"
    book.parent.mkdir()
    book.write_text(dump_project(demo_variant(rename)), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "puzzlepress",
            *(part.format(book=book, out=tmp_path / "out") for part in command.split()),
        ],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    printed = json.dumps(json.loads(result.stdout), ensure_ascii=False)
    assert "Caf\u00e9" in printed or "inventory" not in command  # The others hold no titles.


def test_a_stopped_production_names_the_page_and_the_puzzle(tmp_path, capsys):
    def rename(data):
        data["word_search"]["puzzles"][1]["title"] = "Harbour \u2713"

    book = tmp_path / "source" / "book.yaml"
    book.parent.mkdir()
    project = demo_variant(rename, puzzles=3)
    book.write_text(dump_project(project), encoding="utf-8")
    assert main(["book", "produce", str(book), "--output", str(tmp_path / "out")]) == 1
    error = capsys.readouterr().err
    assert "Production stopped at layout:" in error
    assert "no character for \u2713 in 'Harbour \u2713'" in error
    assert "page " in error and "puzzle, p2, puzzle_title" in error


@pytest.mark.parametrize(
    "source", ["book: [", "schema_version: 7", "schema_version: 1\nbook: {}\nbuild: {}"]
)
def test_configuration_failure_exit_code_and_no_traceback(tmp_path, source):
    path = tmp_path / "book.yaml"
    path.write_text(source, encoding="utf-8")
    result = run_cli("validate", path)
    assert result.returncode == 1
    assert result.stderr
    assert not result.stdout
    assert "Traceback" not in result.stderr


def test_missing_path(tmp_path):
    result = run_cli("inspect", tmp_path / "missing")
    assert result.returncode == 1
    assert "[not_found]" in result.stderr


def test_cli_rejects_source_output_overlap(source, tmp_path):
    path = tmp_path / "book.yaml"
    path.write_text(source.replace("../../build/automotive-word-search", "."), encoding="utf-8")
    before = path.read_bytes()
    result = run_cli("validate", path)
    assert result.returncode == 1
    assert "[source_overlap]" in result.stderr
    assert path.read_bytes() == before


@pytest.mark.parametrize("args", [(), ("build",), ("inspect",)])
def test_usage_failure(args):
    result = run_cli(*args)
    assert result.returncode == 2
    assert "usage:" in result.stderr


def test_installed_console_script(example_path):
    result = subprocess.run(
        [str(installed_puzzlepress()), "validate", str(example_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "Valid:" in result.stdout


def test_unexpected_programmer_error_is_not_misreported(monkeypatch):
    def broken_loader(path):
        raise RuntimeError("internal defect")

    monkeypatch.setattr("puzzlepress.cli.load_project", broken_loader)
    with pytest.raises(RuntimeError, match="internal defect"):
        main(["validate", "anything"])


def test_puzzle_cli_success_determinism_and_solution():
    args = (
        "puzzle",
        "generate",
        "--width",
        "8",
        "--height",
        "6",
        "--seed",
        "2026",
        "--word",
        "FUEL PUMP",
        "--word",
        "AXLE",
        "--solution",
    )
    result = run_cli(*args)
    assert result.returncode == 0
    assert not result.stderr
    assert result.stdout == run_cli(*args).stdout
    for expected in (
        "Seed: 2026",
        "Grid: 8 x 6",
        "FUEL PUMP; AXLE",
        "Verified:",
        "zero-based",
        "FUELPUMP",
    ):
        assert expected in result.stdout
    assert len(result.stdout.splitlines()[2:8]) == 6
    assert "Solution" not in run_cli(*args[:-1]).stdout


def test_puzzle_cli_offers_generation_2():
    args = ("puzzle", "generate", "--width", "8", "--height", "6", "--seed", "2026")
    words = ("--word", "FUEL PUMP", "--word", "AXLE", "--word", "GEAR")
    result = run_cli(*args, *words, "--generation", "2", "--avoid", "OIL")
    assert result.returncode == 0 and not result.stderr
    assert "N G S P Q Q E Z" in result.stdout  # The grid test_generation_two.py pins.
    assert "each target can be found in one place only" in result.stdout
    assert "one place only" not in run_cli(*args, *words).stdout


@pytest.mark.parametrize(
    "extra,code",
    [
        (("--word", "A", "--avoid", "B"), "version"),
        (("--word", "AB", "--word", "A", "--generation", "2"), "nested_target"),
        (("--word", "A!"), "characters"),
        (("--word", "ABCD"), "cannot_fit"),
        (("--word", "ABC", "--word", "DEF", "--max-restarts", "0"), "search_exhausted"),
        (("--word", "A", "--seed", "-1"), "seed"),
        (("--word", "A", "--width", "0"), "range"),
        (("--word", "A", "--word", "a"), "duplicate_search"),
    ],
)
def test_puzzle_cli_expected_failures(extra, code):
    result = run_cli("puzzle", "generate", "--width", "3", "--height", "1", "--seed", "1", *extra)
    assert result.returncode == 1
    assert f"[{code}]" in result.stderr
    assert "Traceback" not in result.stderr
    assert not result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ("puzzle",),
        ("puzzle", "generate"),
        ("puzzle", "generate", "--direction", "sideways"),
        ("puzzle", "generate", "--width", "wide"),
    ],
)
def test_puzzle_cli_usage(args):
    assert run_cli(*args).returncode == 2


def test_puzzle_cli_direction_subset():
    result = run_cli(
        "puzzle",
        "generate",
        "--width",
        "3",
        "--height",
        "1",
        "--seed",
        "0",
        "--word",
        "ABC",
        "--direction",
        "left",
        "--solution",
    )
    assert result.returncode == 0
    assert "C B A" in result.stdout
    assert "(2, 0) -> (0, 0) left" in result.stdout
