"""What the book's own text tells the reader, held against what the pages print.

Only plain statements are read: page numbers, grid sizes, counts, directions and type
size. A sentence about "13 by 13 grids" or "pages 1 to 20" is held against those puzzles
alone, and one in a paragraph about them or about a level is wrong only if it is true of
neither those puzzles nor the whole book. A program can misread prose, so apart from wrong
page numbers every finding is a warning that quotes the words it is about.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ..publishing import text as wording
from .evidence import Evidence, PuzzlePages
from .expected import ExpectedPage, Kind
from .model import Finding, Problem, Severity
from .puzzle_checks import DIRECTIONS, Step, answer_steps, joined, ordered

REWORD = "Correct the text (Book page), or change the book so that it keeps the promise."
LARGE_PRINT = 16.0  # Points: where UK and US guidance starts to call type large print.

_COUNT = r"(\d{1,3}|" + "|".join([*wording.UNITS, *wording.TENS]) + r")"
_TO = r"(?:to|through|or|and|[-–])"
SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?](?!\s)[^.!?\n]+)*[.!?]?")
PAGES = re.compile(r"\bpages?\s+(\d{1,4}(?:\s*(?:,|&|and|to|through|[-–])\s*\d{1,4})*)", re.I)
ANSWERS_AT = re.compile(
    r"\b(?:solutions?|answers?|answer\s+keys?)\b(?:\s+[a-z]+){0,4}?\s+(?:on|at|from)\s+"
    r"pages?\s+(\d{1,4})",
    re.I,
)
PER_PAGE = re.compile(
    rf"\b{_COUNT}\s+(?:(?:solutions?|answers?|grids?)\s+)?(?:to|on|per)\s+"
    r"(?:a\s+|each\s+|every\s+|the\s+)?page\b",
    re.I,
)
SIZE = re.compile(r"\b(\d{1,2})\s*(?:x|×|by)\s*(\d{1,2})\b(?!\s*(?:in|inch|inches|cm|mm)\b)", re.I)
WORDS_EACH = re.compile(rf"\b{_COUNT}(?:\s*{_TO}\s*{_COUNT})?\s+(?:hidden\s+)?words\b", re.I)
EACH_PUZZLE = re.compile(r"\b(?:each|every)\s+(?:puzzle|grid)\b", re.I)
WAYS = re.compile(rf"\b(?:all\s+)?{_COUNT}\s+(?:possible\s+|different\s+)?directions\b", re.I)
EVERY_WAY = re.compile(r"\b(?:any|every|all)\b[^.;:]{0,20}\bdirections?\b", re.I)
ACROSS = re.compile(r"\b(?:across|horizontal(?:ly)?|left\s+to\s+right)\b", re.I)
DOWN = re.compile(r"\b(?:(?<!upside )down|vertical(?:ly)?|top\s+to\s+bottom)\b", re.I)
DIAGONAL = re.compile(r"\bdiagonal(?:ly|s)?\b", re.I)
BACKWARD = re.compile(
    r"\b(?:backwards?|back\s+to\s+front|in\s+reverse|reversed|right\s+to\s+left|"
    r"bottom\s+to\s+top)\b",
    re.I,
)
DENIAL = re.compile(r"\b(?:no|not|never|none|neither|nor|without)\b|n['’]t\b", re.I)
LARGE = re.compile(r"\blarge[\s-]print\b", re.I)
TO_FIND = re.compile(r"\b(?:words?|puzzles?|grids?|hidden|hide)\b", re.I)


def promises(e: Evidence) -> Finding:
    problems: list[Problem] = []
    sentences = 0
    for page in e.pages:
        if page.expected is None or page.expected.kind not in (Kind.MATTER, Kind.DIVIDER):
            continue
        for paragraph in (line for text in page.expected.texts for line in text.splitlines()):
            for match in SENTENCE.finditer(paragraph):
                sentence = " ".join(match[0].split())
                sentences += 1
                for message, severity in _broken(e, page.expected, sentence, paragraph):
                    problems.append(Problem(message, REWORD, severity, page=page.printed.number))
    if not sentences:
        return Finding.not_applicable("The book has no text of its own.")
    named = "counts, pages, grid sizes and directions" if e.puzzles else "counts and pages"
    return Finding(f"The {named} named in the text match the book.", list(dict.fromkeys(problems)))


def _broken(
    e: Evidence, page: ExpectedPage, sentence: str, paragraph: str
) -> Iterator[tuple[str, Severity]]:
    yield from ((message, Severity.ERROR) for message in _pages(e, sentence))
    for judge in (_counts, _answers, _sizes, _type_size):
        yield from ((message, Severity.WARNING) for message in judge(e, sentence))
    # Elsewhere than on How to Play, "from left to right" may be about anything.
    about_words = page.explains or TO_FIND.search(sentence) is not None
    for judge_of in (_word_counts, *([_directions] if about_words else [])):
        readings = [list(judge_of(scope, sentence)) for scope in _scopes(e, sentence, paragraph)]
        if all(readings):
            yield from ((message, Severity.WARNING) for message in readings[0])


def _said(words: str) -> str:
    return f"“{' '.join(words.split())}”"


def _number(words: str) -> int:
    return wording.number_value(words)


# ---------------------------------------------------------------- pages and counts


def _labels(match: re.Match[str]) -> list[int]:
    """The page numbers a phrase names; "6 to 9" names all four."""
    numbers: list[int] = []
    for joint, digits in re.findall(r"(to|through|-|–|,|&|and)?\s*(\d+)", match[1]):
        number = int(digits)
        if joint in ("to", "through", "-", "–") and numbers and number - numbers[-1] < 1000:
            numbers += range(numbers[-1] + 1, number)
        numbers.append(number)
    return numbers


def _pages(e: Evidence, sentence: str) -> Iterator[str]:
    known = {page.expected.label for page in e.pages if page.expected is not None}
    printed = [page.number.text for page in e.pages if page.number is not None]
    if not printed:
        return
    answers = next((p for p in e.pages if p.expected and p.expected.kind is Kind.SOLUTIONS), None)
    placed = ANSWERS_AT.search(sentence)
    if placed is not None and answers is not None:
        first = e.number_on(answers)
        if placed[1] != first:
            yield f"{_said(placed[0])}, but the answers begin on page {first}."
            return
    for match in PAGES.finditer(sentence):
        if any(str(number) not in known for number in _labels(match)):
            yield f"{_said(match[0])} is not in this book. Its last numbered page is {printed[-1]}."


def _counts(e: Evidence, sentence: str) -> Iterator[str]:
    total = len(e.puzzles)
    if total:
        # A sentence may count a level, a theme or a level of a theme instead of the book.
        parts = wording.part_counts((item.puzzle.level, item.puzzle.theme) for item in e.puzzles)
        for phrase, number in wording.whole_claims(sentence, wording.puzzle_claims(sentence)):
            if number != total and number not in parts:
                yield f"{_said(phrase)}, but the book has {total} puzzles."
        return
    drawings = sum(page.kind is Kind.DRAWING for page in e.book.pages)
    for phrase, number in wording.whole_claims(sentence, wording.drawing_claims(sentence)):
        if drawings and number != drawings:
            yield f"{_said(phrase)}, but the book has {drawings} drawings."


def _answers(e: Evidence, sentence: str) -> Iterator[str]:
    mention = wording.SOLUTIONS.search(sentence)
    if mention is None or not e.puzzles:
        return
    pages = [page for page in e.pages if page.answers]
    if not any(page.kind is Kind.SOLUTIONS for page in e.book.pages):
        if not DENIAL.search(sentence):
            yield f"{_said(mention[0])}, but the book prints no answers."
        return
    each = PER_PAGE.search(sentence)
    if each is not None and pages:
        most = max(len(page.answers) for page in pages)
        if _number(each[1]) != most:
            yield f"{_said(each[0])}, but the book prints {most} answers on a page."


# ---------------------------------------------------------------- the puzzles a sentence means


@dataclass(frozen=True)
class _Scope:
    puzzles: Sequence[PuzzlePages]
    narrowed: bool  # The sentence itself names pages or a grid size.


def _named(e: Evidence, text: str) -> list[PuzzlePages]:
    """The puzzles a text names by page or by grid size."""
    pages = {str(n) for match in PAGES.finditer(text) for n in _labels(match)}
    sizes = {(int(a), int(b)) for a, b in SIZE.findall(text)}
    on_pages = [i for i in _printed(e) if i.page is not None and e.number_on(i.page) in pages]
    return on_pages or [
        i for i in _printed(e) if i.grid and (i.grid.columns, i.grid.height) in sizes
    ]


def _printed(e: Evidence) -> list[PuzzlePages]:
    return [item for item in e.puzzles if item.page is not None and item.grid is not None]


def _scopes(e: Evidence, sentence: str, paragraph: str) -> Iterator[_Scope]:
    """What a sentence may be about: the puzzles it names; or else the whole book, the puzzles
    its paragraph names, or those of a level its paragraph names."""
    own = _named(e, sentence)
    if own:
        yield _Scope(own, True)
        return
    yield _Scope(_printed(e), False)
    levels = {item.puzzle.level for item in e.puzzles if _names_level(paragraph, item.puzzle.level)}
    for near in (_named(e, paragraph), [i for i in _printed(e) if i.puzzle.level in levels]):
        if near:
            yield _Scope(near, False)


def _names_level(paragraph: str, level: str) -> bool:
    """Whether a text names a level by its ID: "warm-up" is also "Warm up"."""
    name = r"[\s_-]+".join(re.escape(word) for word in re.split(r"[_-]+", level) if word)
    return len(level) > 2 and re.search(rf"\b{name}\b", paragraph, re.I) is not None


def _sizes(e: Evidence, sentence: str) -> Iterator[str]:
    grids = [item.grid for item in e.puzzles if item.grid is not None]
    printed = list(dict.fromkeys((grid.columns, grid.height) for grid in grids))
    if not printed:
        return
    matches = list(SIZE.finditer(sentence))
    for match in matches:
        if (int(match[1]), int(match[2])) not in printed:
            noun = "The grids are" if len(printed) > 1 else "Every grid is"
            listed = joined(f"{columns} x {rows}" for columns, rows in printed)
            yield f"{_said(match[0])}, but no grid has that size. {noun} {listed}."
            return
    pages = list(PAGES.finditer(sentence))
    if len(pages) == 1 and len(matches) == 1:
        wanted = int(matches[0][1]), int(matches[0][2])
        for item in _named(e, sentence):
            assert item.page is not None and item.grid is not None
            size = item.grid.columns, item.grid.height
            if size != wanted and int(e.number_on(item.page) or 0) in _labels(pages[0]):
                yield (
                    f"“{pages[0][0]}: {matches[0][0]}”, but puzzle {item.puzzle.ordinal} on page "
                    f"{e.number_on(item.page)} is {size[0]} x {size[1]}."
                )
                return


def _word_counts(scope: _Scope, sentence: str) -> Iterator[str]:
    match = WORDS_EACH.search(sentence)
    if match is None or not (scope.narrowed or EACH_PUZZLE.search(sentence)):
        return
    least = _number(match[1])
    most = _number(match[2]) if match[2] else least
    for item in scope.puzzles:
        count = len(item.puzzle.words)
        if not least <= count <= most:
            yield f"{_said(match[0])}, but puzzle {item.puzzle.ordinal} has {count}."
            return


# ---------------------------------------------------------------- directions and type size


def _is_diagonal(step: Step) -> bool:
    return step[0] != 0 and step[1] != 0


def _is_backward(step: Step) -> bool:
    return step[0] < 0 or (step[0] == 0 and step[1] < 0)


def _directions(scope: _Scope, sentence: str) -> Iterator[str]:
    steps = {item.puzzle.ordinal: answer_steps(item) for item in scope.puzzles}
    used = ordered({step for found in steps.values() for step in found})
    if not used or DENIAL.search(sentence):
        return
    ways = WAYS.search(sentence)
    if ways is not None:
        promised = _number(ways[1])
        if promised > len(used) or (scope.narrowed and promised != len(used)):
            only = "only " if promised > len(used) else ""
            yield (
                f"{_said(ways[0])}, but the words here run in {only}{len(used)}: "
                f"{joined(DIRECTIONS[step] for step in used)}."
            )
        return
    kinds = (("diagonally", DIAGONAL, _is_diagonal), ("backwards", BACKWARD, _is_backward))
    for name, pattern, runs in kinds:
        mention = pattern.search(sentence)
        if mention is not None and not any(runs(step) for step in used):
            verb = "runs" if name == "diagonally" else "reads"
            yield f"{_said(mention[0])}, but no word here {verb} that way."
    across, down = ACROSS.search(sentence), DOWN.search(sentence)
    if across is None or down is None or EVERY_WAY.search(sentence):
        return
    unmentioned = [
        (name, runs)
        for name, pattern, runs in kinds
        if not pattern.search(sentence) and any(runs(step) for step in used)
    ]
    if unmentioned:
        phrase = sentence[min(across.start(), down.start()) : max(across.end(), down.end())]
        example = next(
            ordinal
            for ordinal, found in steps.items()
            if any(runs(step) for step in found for _, runs in unmentioned)
        )
        yield (
            f"{_said(phrase)}, but some words also run {joined(n for n, _ in unmentioned)}. "
            f"Puzzle {example} has one."
        )


def _type_size(e: Evidence, sentence: str) -> Iterator[str]:
    match = LARGE.search(sentence)
    if match is None:
        return
    lists = [cell.size for page in e.pages for cell in page.words]
    letters = [item.grid.letter_size for item in e.puzzles if item.grid is not None]
    smallest = (
        min(
            (min(sizes), name)
            for sizes, name in ((lists, "word lists"), (letters, "grid letters"))
            if sizes
        )
        if lists or letters
        else None
    )
    if smallest is not None and smallest[0] < LARGE_PRINT - 0.05:
        size, name = smallest
        yield (
            f"{_said(match[0])}, but the {name} are {size:g} pt. Large print starts at "
            f"{LARGE_PRINT:g} pt."
        )
