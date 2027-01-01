"""Every command the documentation shows is one the CLI accepts, on a folder that exists."""

import re
import shlex
from pathlib import Path

import pytest

from puzzlepress.cli import command_line

ROOT = Path(__file__).resolve().parents[1]
# The interval reports are records of commands run at the time.
GUIDES = [p for p in sorted((ROOT / "docs").glob("*.md")) if not p.name.startswith("interval-")]
PAGES = [ROOT / "README.md", ROOT / "AGENTS.md", *GUIDES]
# Usage lines such as `book build BOOK [--json]` describe a command instead of being one.
DESCRIPTION = re.compile(r"[\[\]|]|\.\.\.|\b[A-Z]{2,}\b(?!\.)")
# Folders the reader makes, or a script writes first.
MADE = ("books/my-book", "books/woodland-coloring", "build/", ".pytest_cache/", "releases/", "../")


def commands():
    """Each command line of a code block, once, with a comment or continuation resolved."""
    found = {}
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        for block in re.findall(r"^```(?:text|powershell|bash)?\n(.*?)^```", text, re.S | re.M):
            for line in re.sub(r"\n +(?=[-\[])", " ", block).splitlines():
                command = line.split("  #")[0].strip()
                if command.startswith("puzzlepress ") and command not in found:
                    found[command] = page.name
    return [pytest.param(command, id=f"{page}: {command}") for command, page in found.items()]


@pytest.mark.parametrize("command", commands())
def test_documented_command_is_accepted(command, capsys):
    words = shlex.split(command)[1:]
    if DESCRIPTION.search(re.sub(r"--word [A-Z]+|--title \"[^\"]*\"", "", command)):
        pytest.skip("describes the usage")
    try:
        command_line().parse_args(words)
    except SystemExit as stop:
        assert stop.code == 0, capsys.readouterr().err
    for word in words:
        if word.startswith("books/") and not word.startswith(MADE):
            assert (ROOT / word).is_dir(), f"{word} is not in this repository"


def test_the_first_book_guide_shows_the_whole_way():
    guide = (ROOT / "docs" / "first-book.md").read_text(encoding="utf-8")
    steps = ["validate", "book plan", "book build", "book preflight", "cover build",
             "cover preflight", "book produce", "publish inspect"]  # fmt: skip
    places = [guide.index(f"\npuzzlepress {step} books/") for step in steps]
    assert places == sorted(places)
