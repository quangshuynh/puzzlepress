"""Text that was meant to be replaced before the book is printed.

A new word-search book starts with a puzzle whose title says so; authors leave notes to
themselves in other places. Word lists are not read: "placeholder" may be a real word
there.
"""

import re

from .evidence import Evidence
from .expected import Kind
from .model import Finding, Problem, Severity
from .page_checks import quoted
from .promise_checks import SENTENCE

STARTER = re.compile(r"\breplace before publishing\b", re.I)
LEFTOVER = re.compile(
    r"\bplaceholders?\b|\blorem\s+ipsum\b|"
    r"\binsert\s+(?:[\w’']+\s+){1,4}here\b|"
    r"\byour\s+(?:own\s+)?(?:name|title|text|address|website)\s+here\b|"
    r"\bto\s+be\s+(?:added|announced|completed|confirmed|decided|determined|written)"
    r"(?=\s*(?:[^\w\s]|$))",
    re.I,
)
NOTE = re.compile(r"\b(?:TODO|FIXME|TB[ACD])\b")  # Capitals only: "todo" is a Spanish word.
FINISH = "Write the final text (Settings, Puzzles or Book page), or remove it."
ADDED = "New puzzle"  # The title Studio gives a puzzle until its author names it.


def unfinished_text(e: Evidence) -> Finding:
    problems: dict[str, Problem] = {}  # Each text once, on the first page that prints it.
    for page in e.pages:
        if page.expected is None:
            continue
        puzzle = None
        if page.expected.kind in (Kind.PUZZLE, Kind.WORDS):
            puzzle = e.book.puzzles[page.expected.puzzles[0] - 1].id
        for text in page.expected.texts:
            for match in SENTENCE.finditer(text):
                sentence = " ".join(match[0].split())
                starter = STARTER.search(sentence)
                found = starter or LEFTOVER.search(sentence) or NOTE.search(sentence)
                if found is None or sentence in problems:
                    continue
                problems[sentence] = Problem(
                    f"{quoted(sentence)} still says {quoted(found[0])}.",
                    FINISH,
                    Severity.ERROR if starter else Severity.WARNING,
                    page.printed.number,
                    puzzle,
                )
    unnamed = [
        Problem(
            f"Puzzle {item.puzzle.ordinal} has the title every added puzzle starts with, "
            f"{quoted(ADDED)}.",
            "Give the puzzle a title of its own (Puzzles page).",
            Severity.WARNING,
            item.page.printed.number if item.page else None,
            item.puzzle.id,
        )
        for item in e.puzzles
        if item.puzzle.title.strip() == ADDED
    ]
    return Finding("No starter or placeholder text is left.", [*problems.values(), *unnamed])
