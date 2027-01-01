"""Checks of the printed puzzles, solved here from the page alone.

Nothing in this module asks how a grid was made. A word counts as hidden when it can be
read in the printed letters, and an answer counts as right when it marks that place.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from math import comb

from ..content import QualityConfig
from .evidence import Evidence, PuzzlePages
from .expected import ExpectedPuzzle, Kind
from .file_checks import REBUILD
from .grids import PrintedGrid
from .model import Finding, Problem, Severity, counted
from .words import Span, covered, occurrences, spelled

REDRAW = (
    "Draw another grid for this puzzle (“Try another grid” on the Puzzles page, or a new "
    "variant number in book.yaml)."
)
RULE_THIS_OUT = (
    "To rule this out for the whole book, choose version 2 of the grid rules (Puzzles page, or "
    "generation_version: 2 in book.yaml), which draws every grid anew."
)
Step = tuple[int, int]
DIRECTIONS: dict[Step, str] = {
    (1, 0): "right",
    (-1, 0): "left",
    (0, 1): "down",
    (0, -1): "up",
    (1, 1): "down-right",
    (-1, 1): "down-left",
    (1, -1): "up-right",
    (-1, -1): "up-left",
}
SHORT_WORD = 3  # Letters; anything shorter turns up in the filler letters by chance.
CHANCE = 0.01


def named(puzzle: ExpectedPuzzle) -> str:
    return f"puzzle {puzzle.ordinal}, “{puzzle.title}”,"


def joined(items: Iterable[object], most: int = 8) -> str:
    """ "a, b and c", or "a, b and 12 more"."""
    names = [str(item) for item in items]
    if len(names) > most:
        names = [*names[:most], f"{len(names) - most} more"]
    return " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)


def _page(item: PuzzlePages) -> int | None:
    return item.page.printed.number if item.page else None


def _answer_page(item: PuzzlePages) -> int | None:
    return item.answer_page.printed.number if item.answer_page else None


def _found(items: Sequence[PuzzlePages]) -> Iterable[tuple[PuzzlePages, PrintedGrid]]:
    return ((item, item.grid) for item in items if item.grid is not None)


# ---------------------------------------------------------------- what is there


def puzzle_count(e: Evidence) -> Finding:
    problems: list[Problem] = []
    answers_wanted = any(page.kind is Kind.SOLUTIONS for page in e.book.pages)
    for item in e.puzzles:
        name = named(item.puzzle)
        if item.page is None:
            message = f"{name[0].upper()}{name[1:]} is not in the book."
            problems.append(Problem(message, REBUILD, puzzle=item.puzzle.id))
        elif item.grid is None:
            message = f"{name[0].upper()}{name[1:]} has no letter grid."
            problems.append(Problem(message, REBUILD, page=_page(item), puzzle=item.puzzle.id))
        if answers_wanted and item.answer is None:
            page = e.reading.page_of(Kind.SOLUTIONS, item.puzzle.ordinal)
            problems.append(
                Problem(
                    f"The answer to {name} is not in the book.",
                    REBUILD,
                    page=page.printed.number if page else None,
                    puzzle=item.puzzle.id,
                )
            )
    printed = counted(len(e.puzzles), "puzzle")
    if answers_wanted:
        return Finding(f"{printed} and {counted(len(e.puzzles), 'answer')} are printed.", problems)
    return Finding(f"{printed} are printed. The source leaves the answers out.", problems)


def word_lists(e: Evidence) -> Finding:
    problems: list[Problem] = []
    words = 0
    for item in e.puzzles:
        page = e.reading.page_of(Kind.WORDS, item.puzzle.ordinal) or item.page
        if page is None:
            continue
        words += len(page.words)
        if page.absent_words:
            message = (
                f"The word list of puzzle {item.puzzle.ordinal} lacks {joined(page.absent_words)}."
            )
            problems.append(
                Problem(message, REBUILD, page=page.printed.number, puzzle=item.puzzle.id)
            )
    if not words and not problems:
        return Finding.not_evaluated("No word list could be read.")
    return Finding(f"All {counted(words, 'word')} to find are listed beside their grids.", problems)


def letter_grids(e: Evidence) -> Finding:
    problems: list[Problem] = []
    sizes: Counter[str] = Counter()
    for item, grid in _found(e.puzzles):
        puzzle = item.puzzle
        name = f"The grid of puzzle {puzzle.ordinal}"
        messages = []
        if (grid.columns, grid.height) != (puzzle.columns, puzzle.rows):
            messages.append(
                f"{name} is {grid.columns} letters wide and {grid.height} high. Its level "
                f"calls for {puzzle.columns} and {puzzle.rows}."
            )
        if grid.missing:
            gaps = counted(len(grid.missing), "letter")
            verb = "is" if len(grid.missing) == 1 else "are"
            messages.append(f"{gaps} {verb} missing from {name[0].lower()}{name[1:]}.")
        if grid.strong:
            some = counted(len(grid.strong), "letter")
            verb = "is" if len(grid.strong) == 1 else "are"
            messages.append(
                f"{some} in {name[0].lower()}{name[1:]} {verb} darker or bolder than the "
                "others, which gives something away."
            )
        odd = sorted({c for row in grid.rows for c in row if not "A" <= c <= "Z" and c != " "})
        if odd:
            messages.append(f"{name} holds characters other than A to Z: {' '.join(odd)}.")
        problems += [
            Problem(message, REBUILD, page=_page(item), puzzle=puzzle.id) for message in messages
        ]
        sizes[f"{grid.columns} x {grid.height}"] += 1
    if not sizes:
        return Finding.not_evaluated("No letter grid could be read.")
    listed = joined(f"{size} ({count})" for size, count in sizes.items())
    return Finding(f"Every grid is complete. Sizes in letters: {listed}.", problems)


# ---------------------------------------------------------------- solving it


def _steps(grid: PrintedGrid, word: str, span: Span) -> set[Step]:
    """The directions in which a word can be read between two cells."""
    (start, end), steps = span, set()
    for first, last in ((start, end), (end, start)):
        if spelled(grid.rows, first, last) == word:
            across, down = last[0] - first[0], last[1] - first[1]
            steps.add(((across > 0) - (across < 0), (down > 0) - (down < 0)))
    return steps


def answer_steps(item: PuzzlePages) -> tuple[Step, ...]:
    """The direction each listed word runs in, as found in the printed grid."""
    if item.grid is None:
        return ()
    grid, puzzle = item.grid, item.puzzle
    return tuple(
        step
        for search in puzzle.searches
        for span in _own_places(grid, search, puzzle.searches)[:1]
        for step in ordered(_steps(grid, search, span) & puzzle.steps)[:1]
    )


def solvable(e: Evidence) -> Finding:
    problems: list[Problem] = []
    words = 0
    for item, grid in _found(e.puzzles):
        puzzle = item.puzzle
        for word, search in zip(puzzle.words, puzzle.searches, strict=True):
            words += 1
            spans = occurrences(grid.rows, search)
            steps = {step for span in spans for step in _steps(grid, search, span)}
            if not spans:
                message = f"{word} cannot be found in the grid of puzzle {puzzle.ordinal}."
            elif not steps & puzzle.steps:
                message = (
                    f"{word} runs {joined(DIRECTIONS[step] for step in ordered(steps))} in "
                    f"puzzle {puzzle.ordinal}. The level “{puzzle.level}” allows only "
                    f"{joined(DIRECTIONS[step] for step in ordered(puzzle.steps))}."
                )
            else:
                continue
            problems.append(Problem(message, REBUILD, page=_page(item), puzzle=puzzle.id))
    if not words:
        return Finding.not_evaluated("No letter grid could be read.")
    return Finding(
        f"All {counted(words, 'word')} can be found in their printed grids, each in a direction "
        "its level allows.",
        problems,
    )


def ordered(steps: Iterable[Step]) -> list[Step]:
    order = list(DIRECTIONS)
    return sorted(steps, key=order.index)


def one_solution(e: Evidence) -> Finding:
    """Whether a listed word can be found in a second place, which no answer shows."""
    if _version_two(e):
        severity, remedy = Severity.ERROR, REBUILD  # The book rules it out.
    else:
        severity, remedy = Severity.WARNING, f"{REDRAW} {RULE_THIS_OUT}"
    problems: list[Problem] = []
    words = 0
    for item, grid in _found(e.puzzles):
        puzzle = item.puzzle
        for word, search in zip(puzzle.words, puzzle.searches, strict=True):
            words += 1
            places = _own_places(grid, search, puzzle.searches)
            if len(places) > 1:
                message = f"{word} can be found {len(places)} times in puzzle {puzzle.ordinal}."
                problems.append(
                    Problem(message, remedy, severity, page=_page(item), puzzle=puzzle.id)
                )
    if not words:
        return Finding.not_evaluated("No letter grid could be read.")
    return Finding(f"Each of {counted(words, 'word')} can be found in one place only.", problems)


def _version_two(e: Evidence) -> bool:
    """Whether the book draws its grids by the rules that keep each word in one place and
    spread the words over their level's directions."""
    return e.project.word_search is not None and e.project.word_search.generation_version > 1


def _own_places(grid: PrintedGrid, search: str, others: Sequence[str]) -> list[Span]:
    """Where a word can be found, apart from inside a longer word of the same list.

    A short word inside a longer one is the word list's doing, which `word_choice` reports.
    """
    longer = [other for other in others if len(other) > len(search) and _within(search, other)]
    inside = [set(covered(*span)) for other in longer for span in occurrences(grid.rows, other)]
    places = list(occurrences(grid.rows, search))
    own = [p for p in places if not any(set(covered(*p)) <= cells for cells in inside)]
    return own or places[:1]


def _within(word: str, other: str) -> bool:
    return word in other or word[::-1] in other


def answers(e: Evidence) -> Finding:
    problems: list[Problem] = []
    checked = 0
    for item, grid in _found(e.puzzles):
        if item.answer is None:
            continue
        checked += 1
        problems += [
            Problem(message, REBUILD, page=_answer_page(item), puzzle=item.puzzle.id)
            for message in _wrong_answers(item.puzzle, grid, item.answer.grid)
        ]
    if not checked:
        if any(page.kind is Kind.SOLUTIONS for page in e.book.pages):
            return Finding.not_evaluated("No answer could be read beside its puzzle.")
        return Finding.not_applicable("The source leaves the answers out.")
    return Finding(
        f"{counted(checked, 'answer')} show the same letters as the puzzle and mark each "
        "listed word where it can be found.",
        problems,
    )


def _wrong_answers(puzzle: ExpectedPuzzle, grid: PrintedGrid, answer: PrintedGrid) -> list[str]:
    name = f"The answer to puzzle {puzzle.ordinal}"
    if answer.rows != grid.rows:
        if (answer.columns, answer.height) != (grid.columns, grid.height):
            return [f"{name} shows a grid of another size."]
        differ = sum(
            a != b
            for left, right in zip(answer.rows, grid.rows, strict=True)
            for a, b in zip(left, right, strict=True)
        )
        verb = "differs" if differ == 1 else "differ"
        return [f"{name} shows another grid: {counted(differ, 'letter')} {verb}."]
    messages: list[str] = []
    marks = [(mark.start, mark.end) for mark in answer.marks]
    # A word and its reversal are read in the same places, so they are counted together.
    alike: dict[str, list[str]] = {}
    for word, search in zip(puzzle.words, puzzle.searches, strict=True):
        alike.setdefault(min(search, search[::-1]), []).append(word)
    for search, words in alike.items():
        places = occurrences(answer.rows, search)
        marked = sum(span in places for span in marks)
        marks = [span for span in marks if span not in places]
        if marked == 0:
            messages += [f"{name} does not mark {word}." for word in words]
        elif marked < len(words):
            messages.append(f"{name} marks only one of {joined(words)}.")
        elif marked > len(words):
            messages.append(f"{name} marks {joined(words)} more than once.")
    for start, end in marks:
        letters = spelled(answer.rows, start, end) or "letters that lie on no straight line"
        messages.append(f"{name} marks {letters}, which the word list does not contain.")
    bold = {cell for mark in answer.marks for cell in covered(mark.start, mark.end)}
    if answer.strong and answer.strong != bold:
        messages.append(
            f"In the answer to puzzle {puzzle.ordinal} the bold letters and the outlined words "
            "disagree."
        )
    return messages


# ---------------------------------------------------------------- what the author chose


def word_choice(e: Evidence) -> Finding:
    problems: list[Problem] = []
    for item in e.puzzles:
        puzzle = item.puzzle
        messages = []
        pairs = list(zip(puzzle.words, puzzle.searches, strict=True))
        for word, search in pairs:
            for other, longer in pairs:
                if len(longer) <= len(search):
                    if len(longer) == len(search) and search < longer == search[::-1]:
                        messages.append(
                            f"{word} is {other} read backwards, so a reader can find each in "
                            "two places."
                        )
                    continue
                if search in longer:
                    messages.append(
                        f"{word} is part of {other}, so a reader can find it in two places."
                    )
                elif search[::-1] in longer:
                    messages.append(
                        f"{word} is part of {other} read backwards, so a reader can find it in "
                        "two places."
                    )
        messages += [
            f"{word} has {counted(len(search), 'letter')}, so it is likely to appear again by "
            "chance."
            for word, search in pairs
            if len(search) < SHORT_WORD
        ]
        problems += [
            Problem(
                f"Puzzle {puzzle.ordinal}: {message}",
                "Replace one of the words in this puzzle's list.",
                Severity.WARNING,
                page=_page(item),
                puzzle=puzzle.id,
            )
            for message in messages
        ]
    return Finding(
        f"Every listed word has at least {SHORT_WORD} letters, and none hides inside another "
        "word of its list.",
        problems,
    )


def _limits(e: Evidence) -> QualityConfig:
    return e.project.word_search.quality if e.project.word_search else QualityConfig()


def kept_out_words(e: Evidence) -> Finding:
    unwanted = _limits(e).prohibited_words
    if not unwanted:
        return Finding(
            "",
            [
                Problem(
                    "No words are listed to keep out of the grids, so nobody has looked for "
                    "offensive words among the filler letters.",
                    "List them on the Puzzles page under Quality (word_search.quality."
                    "prohibited_words in book.yaml).",
                    Severity.WARNING,
                )
            ],
        )
    problems: list[Problem] = []
    read = 0
    for item, grid in _found(e.puzzles):
        read += 1
        listed = [
            (word, set(covered(*span)))
            for word, search in zip(item.puzzle.words, item.puzzle.searches, strict=True)
            for span in occurrences(grid.rows, search)
        ]
        for word in unwanted:
            for span in occurrences(grid.rows, word):
                holder = next((w for w, cells in listed if set(covered(*span)) <= cells), None)
                inside = f" inside the listed word {holder}" if holder else ""
                problems.append(
                    Problem(
                        f"The grid of puzzle {item.puzzle.ordinal} spells {word}{inside}, a word "
                        "this book keeps out.",
                        f"Replace {holder} in this puzzle's word list." if holder else REDRAW,
                        page=_page(item),
                        puzzle=item.puzzle.id,
                    )
                )
    if not read:
        return Finding.not_evaluated("No letter grid could be read.")
    return Finding(
        f"{counted(len(unwanted), 'word')} kept out of this book: none appears in a grid.",
        problems,
    )


def duplicate_puzzles(e: Evidence) -> Finding:
    problems: list[Problem] = []
    limits = _limits(e)
    seen: dict[tuple[str, ...], int] = {}
    earlier: list[tuple[PuzzlePages, PrintedGrid]] = []
    for item, grid in _found(e.puzzles):
        ordinal = item.puzzle.ordinal
        shape = min(_orientations(grid.rows))
        close = None
        if shape in seen:
            message = f"Puzzle {ordinal} prints the same grid as puzzle {seen[shape]}."
            problems.append(Problem(message, REDRAW, page=_page(item), puzzle=item.puzzle.id))
        else:
            seen[shape] = ordinal
            close = next(
                (
                    other.puzzle.ordinal
                    for other, printed in earlier
                    if _agreement(grid.rows, printed.rows) >= limits.grid_similarity_threshold
                ),
                None,
            )
        if close is not None:
            message = f"Puzzle {ordinal} prints almost the same grid as puzzle {close}."
            problems.append(
                Problem(message, REDRAW, Severity.WARNING, page=_page(item), puzzle=item.puzzle.id)
            )
        earlier.append((item, grid))
    change = "Choose other words for one of the two puzzles."
    for place, item in enumerate(e.puzzles):
        words = set(item.puzzle.searches)
        for other in e.puzzles[:place]:
            theirs = set(other.puzzle.searches)
            shared = len(words & theirs)
            if words == theirs:
                message = (
                    f"Puzzle {item.puzzle.ordinal} hides exactly the words of puzzle "
                    f"{other.puzzle.ordinal}."
                )
            elif shared / len(words | theirs) >= limits.target_similarity_threshold:
                message = (
                    f"Puzzle {item.puzzle.ordinal} shares {shared} of its {len(words)} words "
                    f"with puzzle {other.puzzle.ordinal}."
                )
            else:
                continue
            problems.append(
                Problem(message, change, Severity.WARNING, page=_page(item), puzzle=item.puzzle.id)
            )
            break
    titles: dict[str, list[PuzzlePages]] = {}
    for item in e.puzzles:
        titles.setdefault(" ".join(item.puzzle.title.split()).casefold(), []).append(item)
    for group in titles.values():
        if len(group) > 1:
            numbers = joined(item.puzzle.ordinal for item in group)
            message = f"Puzzles {numbers} share the title “{group[0].puzzle.title}”."
            problems.append(
                Problem(
                    message,
                    "Give each puzzle a title of its own.",
                    Severity.WARNING,
                    page=_page(group[1]),
                    puzzle=group[1].puzzle.id,
                )
            )
    return Finding("Every puzzle has its own grid, words and title.", problems)


def _orientations(rows: tuple[str, ...]) -> list[tuple[str, ...]]:
    """The grid turned and mirrored in all eight ways."""
    found = []
    for _ in range(4):
        rows = tuple("".join(row[x] for row in reversed(rows)) for x in range(len(rows[0])))
        found += [rows, tuple(row[::-1] for row in rows)]
    return found


def _agreement(rows: tuple[str, ...], other: tuple[str, ...]) -> float:
    if len(rows) != len(other) or len(rows[0]) != len(other[0]):
        return 0.0
    ours, theirs = "".join(rows), "".join(other)
    return sum(a == b for a, b in zip(ours, theirs, strict=True)) / len(ours)


def word_reuse(e: Evidence) -> Finding:
    most = _limits(e).max_word_reuse
    uses: Counter[str] = Counter()
    display: dict[str, str] = {}
    recycled: list[PuzzlePages] = []
    for item in e.puzzles:
        searches = dict(zip(item.puzzle.searches, item.puzzle.words, strict=True))
        if searches and all(uses[search] for search in searches):
            recycled.append(item)
        uses.update(searches.keys())
        for search, word in searches.items():
            display.setdefault(search, word)
    problems: list[Problem] = []
    over = sorted(
        ((search, count) for search, count in uses.items() if count > most),
        key=lambda entry: (-entry[1], entry[0]),
    )
    if over:
        listed = joined(f"{display[search]} ({count})" for search, count in over)
        if len(over) > 1:
            listed = listed.replace(" and ", ", ", 1) if len(over) <= 8 else listed
        verb = "word is" if len(over) == 1 else "words are"
        problems.append(
            Problem(
                f"{len(over)} {verb} used more often than the {most} times this book allows: "
                f"{listed}.",
                "Replace some of them, or raise the limit under Quality on the Puzzles page "
                "(word_search.quality.max_word_reuse).",
                Severity.WARNING,
            )
        )
    if recycled:
        many = len(recycled) > 1
        numbers = joined(item.puzzle.ordinal for item in recycled)
        problems.append(
            Problem(
                f"Every word of {'puzzles' if many else 'puzzle'} {numbers} appears in earlier "
                "puzzles.",
                "Give a later puzzle some words of its own.",
                Severity.WARNING,
                page=None if many else _page(recycled[0]),
                puzzle=None if many else recycled[0].puzzle.id,
            )
        )
    total = sum(uses.values())
    busiest = max(uses.values(), default=0)
    return Finding(
        f"{counted(len(uses), 'different word')} fill {counted(total, 'place')}; none is used "
        f"more than {counted(busiest, 'time')}.",
        problems,
    )


def difficulty(e: Evidence) -> Finding:
    problems: list[Problem] = []
    counts: dict[str, list[int]] = {}
    redraw = REDRAW if _version_two(e) else f"{REDRAW} {RULE_THIS_OUT}"
    for item in e.puzzles:
        counts.setdefault(item.puzzle.level, []).append(len(item.puzzle.words))
    for item, _ in _found(e.puzzles):
        puzzle = item.puzzle
        steps = answer_steps(item)
        used = ordered(set(steps))
        if steps and too_few_directions(len(used), len(puzzle.steps), len(steps)):
            message = (
                f"All {len(steps)} words of puzzle {puzzle.ordinal} run "
                f"{joined(DIRECTIONS[step] for step in used)}. Its level allows "
                f"{len(puzzle.steps)} directions."
            )
            problems.append(
                Problem(message, redraw, Severity.WARNING, page=_page(item), puzzle=puzzle.id)
            )
    for level, words in counts.items():
        least, most = min(words), max(words)
        if most >= 2 * least and most - least >= 4:
            problems.append(
                Problem(
                    f"Puzzles of the level “{level}” hold between {least} and {most} words.",
                    "Even out the number of words, or give the longer puzzles a level of their "
                    "own.",
                    Severity.WARNING,
                )
            )
    levels = joined(f"“{level}” ({len(words)})" for level, words in counts.items())
    return Finding(f"Puzzles of a level are alike in size and variety. Levels: {levels}.", problems)


def too_few_directions(used: int, allowed: int, words: int) -> bool:
    """Whether words run in far fewer directions than chance would give them.

    With every direction equally likely, the odds that `words` words use only `used` of
    `allowed` directions are at most C(allowed, used) * (used / allowed) ** words.
    """
    if used > max(1, allowed // 4) or used >= allowed:
        return False
    return comb(allowed, used) * (used / allowed) ** words < CHANCE
