import sys
import sysconfig
from pathlib import Path


def installed_puzzlepress() -> Path:
    scripts_dir = Path(sysconfig.get_path("scripts"))
    executable = scripts_dir / ("puzzlepress.exe" if sys.platform == "win32" else "puzzlepress")

    assert executable.is_file(), f"Installed PuzzlePress console script not found: {executable}"

    return executable


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "books" / "composition-demo"
CANONICAL_BOOKS = ("composition-demo", "cover-demo", "garden-demo", "publishing-demo")
# The tiny legacy schema-v1 source books/automotive once held. Byte-identical, so its
# pinned build identity is unchanged. Real books live in the puzzlepress-books repository.
LEGACY_FIXTURE = ROOT / "tests" / "fixtures" / "legacy-automotive"


def demo_variant(mutate=None, puzzles: int | None = None):
    """A validated composition-demo copy, optionally with more puzzles or edits."""
    from puzzlepress import load_project, validate_project

    data = load_project(DEMO).project.to_dict()
    if puzzles is not None:
        bank = [e["id"] for e in data["word_search"]["banks"][0]["entries"]]
        data["word_search"]["puzzles"] = [
            {
                "id": f"p{n}",
                "title": f"Puzzle {n}",
                "theme": "Variant",
                "bank": "seaside",
                "target_ids": [bank[(n + k) % len(bank)] for k in range(3)],
                "difficulty": "gentle" if n % 2 else "varied",
            }
            for n in range(1, puzzles + 1)
        ]
    if mutate is not None:
        mutate(data)
    return validate_project(data).require_project()


# Ways to write the same book correctly: changes to composition-demo's data.


def respell(data, how):
    for entry in data["word_search"]["banks"][0]["entries"]:
        entry["display"] = how(entry["display"])


def retitle(data, how):
    for puzzle in data["word_search"]["puzzles"]:
        puzzle["title"] = how(puzzle["title"])


def named_after_its_word(data, key):
    names = {e["id"]: e["display"] for e in data["word_search"]["banks"][0]["entries"]}
    for puzzle in data["word_search"]["puzzles"]:
        puzzle[key] = names[puzzle["target_ids"][0]]


def spreads(data):
    data["composition"]["puzzles"] = {"layout": "spread"}
    named_after_its_word(data, "title")


SPELLINGS = {
    "as it is": lambda d: None,
    "words in title case": lambda d: respell(d, str.title),
    "words in small letters": lambda d: respell(d, str.lower),
    "one word in small letters": lambda d: d["word_search"]["banks"][0]["entries"][0].update(
        display=d["word_search"]["banks"][0]["entries"][0]["display"].lower()
    ),
    "titles in capitals": lambda d: retitle(d, str.upper),
    "titles that are listed words": lambda d: named_after_its_word(d, "title"),
    "themes that are listed words": lambda d: named_after_its_word(d, "theme"),
    "book title in capitals": lambda d: d["book"].update(title="WORDS BY THE SEA"),
    "solutions title in capitals": lambda d: d["composition"]["solutions"].update(title="ANSWERS"),
    "a spread for each puzzle": spreads,
}
