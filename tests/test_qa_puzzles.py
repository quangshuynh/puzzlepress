"""Quality checks of the printed puzzles, each against one deliberate defect.

Every defect is drawn into a real interior, so the checks have only the page to go by.
"""

from dataclasses import replace

from qa_helpers import (
    PAGES,
    changed,
    interior,
    problems,
    quality,
    rearranged,
    redrawn,
    small_book,
    small_interior,
)

from puzzlepress.interior.model import LetterGrid
from puzzlepress.qa.model import Outcome
from puzzlepress.qa.puzzle_checks import too_few_directions
from puzzlepress.qa.words import covered, occurrences

# How advice names the setting that puts every word in one place, in Studio and in the file.
GRID_RULES = "version 2 of the grid rules (Puzzles page, or generation_version: 2 in book.yaml)"


def grids(edit, page=None, index=0):
    """An edit of one letter grid: the `index`-th on a PDF page, or every grid."""
    seen = {}

    def change(at, element):
        if not isinstance(element, LetterGrid) or (page is not None and at.number != page):
            return element
        place = seen[at.number] = seen.get(at.number, -1) + 1
        return edit(element) if page is None or place == index else element

    return change


def lettered(*changes):
    """Replace letters of a grid: (column, row, letter)."""

    def edit(grid):
        rows = [list(row) for row in grid.rows]
        for column, row, letter in changes:
            rows[row][column] = letter
        return replace(grid, rows=tuple("".join(row) for row in rows))

    return edit


def found(edit, check, project=None):
    project = project or small_book()
    return problems(quality(redrawn(project, edit), project), check)


# ---------------------------------------------------------------- what is there


def test_every_puzzle_and_answer_is_counted():
    check = quality(small_interior()).check("puzzle_count")
    assert check.outcome is Outcome.PASSED
    assert check.summary == "4 puzzles and 4 answers are printed."


def test_puzzles_and_answers_that_are_not_printed_are_named():
    pdf = rearranged(small_interior(), [n for n in range(1, PAGES + 1) if n not in (7, 12)])
    assert problems(quality(pdf), "puzzle_count") == [
        (None, "Puzzle 2, “Puzzle 2”, is not in the book."),
        (None, "The answer to puzzle 3, “Puzzle 3”, is not in the book."),
        (None, "The answer to puzzle 4, “Puzzle 4”, is not in the book."),
    ]


def test_a_grid_or_answer_grid_missing_from_its_page_is_named():
    lost = found(grids(lambda grid: None, page=6), "puzzle_count")
    assert lost == [(6, "Puzzle 1, “Puzzle 1”, has no letter grid.")]
    lost = found(grids(lambda grid: None, page=11, index=1), "puzzle_count")
    assert lost == [(11, "The answer to puzzle 2, “Puzzle 2”, is not in the book.")]


def test_a_book_that_leaves_answers_out_says_so():
    book = small_book(composition__solutions={"placement": "omit"})
    check = quality(interior(book), book).check("puzzle_count")
    assert check.outcome is Outcome.PASSED
    assert check.summary == "4 puzzles are printed. The source leaves the answers out."


def test_a_word_missing_from_the_printed_list_is_named():
    def edit(page, element):
        lost = page.number == 6 and getattr(element, "text", "") == "SAND"
        return None if lost else element

    assert found(edit, "word_lists") == [(6, "The word list of puzzle 1 lacks SAND.")]


def test_a_grid_of_the_wrong_size_or_with_missing_letters_is_named():
    short = found(grids(lambda grid: replace(grid, rows=grid.rows[:-1]), page=6), "letter_grids")
    assert short == [
        (6, "The grid of puzzle 1 is 10 letters wide and 7 high. Its level calls for 10 and 8.")
    ]
    gaps = found(grids(lettered((0, 0, " "), (4, 7, " ")), page=6), "letter_grids")
    assert gaps == [(6, "2 letters are missing from the grid of puzzle 1.")]


def test_a_character_that_is_no_capital_letter_is_named():
    odd = found(grids(lettered((0, 0, "7"), (1, 0, "é")), page=6), "letter_grids")
    assert odd == [(6, "The grid of puzzle 1 holds characters other than A to Z: 7 é.")]


# ---------------------------------------------------------------- solving it


def test_a_word_that_is_not_hidden_is_named():
    assert found(grids(lettered((2, 1, "Q")), page=6), "solvable") == [
        (6, "SAND cannot be found in the grid of puzzle 1.")
    ]


def test_a_word_hidden_in_a_direction_its_level_forbids_is_named():
    backwards = lettered((3, 1, "E"), (4, 1, "V"), (5, 1, "A"), (6, 1, "W"))
    assert found(grids(backwards, page=6), "solvable") == [
        (6, "WAVE runs left in puzzle 1. The level “gentle” allows only right and down.")
    ]


def test_a_word_that_can_be_found_twice_is_a_warning():
    twice = lettered((0, 7, "C"), (1, 7, "R"), (2, 7, "A"), (3, 7, "B"))
    project = small_book()
    check = quality(redrawn(project, grids(twice, page=6)), project).check("one_solution")
    assert check.outcome is Outcome.WARNING
    assert [(p.page, p.message) for p in check.problems] == [
        (6, "CRAB can be found 2 times in puzzle 1.")
    ]
    assert GRID_RULES in check.problems[0].remedy


def test_a_generation_2_book_promises_one_place_for_every_word():
    project = small_book(word_search__generation_version=2)
    assert quality(interior(project), project).check("one_solution").outcome is Outcome.PASSED

    def written_again(grid):
        """Write CRAB over filler letters that no answer uses."""
        rows = [list(row) for row in grid.rows]
        used = {cell for word in ("CRAB", "WAVE", "SAND") for cell in _cells(grid.rows, word)}
        y, x = next(
            (y, x)
            for y in range(len(rows))
            for x in range(len(rows[0]) - 3)
            if not {(x + i, y) for i in range(4)} & used
        )
        rows[y][x : x + 4] = "CRAB"
        return replace(grid, rows=tuple("".join(row) for row in rows))

    pdf = redrawn(project, grids(written_again, page=6))
    check = quality(pdf, project).check("one_solution")
    assert check.outcome is Outcome.FAILED
    assert [(p.page, p.message) for p in check.problems] == [
        (6, "CRAB can be found 2 times in puzzle 1.")
    ]
    assert "Build the interior again" in check.problems[0].remedy


def _cells(rows, word):
    return {cell for span in occurrences(rows, word) for cell in covered(*span)}


def test_answers_must_show_the_puzzle_they_solve():
    assert found(grids(lettered((9, 0, "Z")), page=11), "answers") == [
        (11, "The answer to puzzle 1 shows another grid: 1 letter differs.")
    ]


def test_answers_must_mark_every_word_once_and_nothing_else():
    unmarked = grids(lambda grid: replace(grid, marks=grid.marks[1:]), page=11)
    assert (11, "The answer to puzzle 1 does not mark WAVE.") in found(unmarked, "answers")

    def shifted(grid):
        first, *others = grid.marks
        down = replace(
            first,
            start=(first.start[0], first.start[1] - grid.cell),
            end=(first.end[0], first.end[1] - grid.cell),
        )
        return replace(grid, marks=(down, *others))

    assert found(grids(shifted, page=11), "answers")[:2] == [
        (11, "The answer to puzzle 1 does not mark WAVE."),
        (11, "The answer to puzzle 1 marks RYHN, which the word list does not contain."),
    ]


def test_bold_letters_must_agree_with_the_marked_words():
    pale = grids(lambda grid: replace(grid, emphasized=frozenset(list(grid.emphasized)[1:])), 11)
    assert found(pale, "answers") == [
        (11, "In the answer to puzzle 1 the bold letters and the outlined words disagree.")
    ]


# ---------------------------------------------------------------- what the author chose


def with_words(*displays, **quality_settings):
    """The small book with other words in its first puzzle."""

    def mutate(data):
        bank = data["word_search"]["banks"][0]["entries"]
        ids = []
        for number, display in enumerate(displays):
            known = next((e["id"] for e in bank if e["display"] == display), None)
            if known is None:
                known = f"extra-{number}"
                bank.append({"id": known, "display": display})
            ids.append(known)
        data["word_search"]["puzzles"][0]["target_ids"] = ids
        data["word_search"]["quality"] = quality_settings

    return changed(small_book(), mutate)


def judged(project, check):
    return quality(interior(project), project).check(check)


def test_words_that_hide_inside_other_words_are_a_warning():
    check = judged(with_words("SAND", "SANDBAR", "WAVE", "EVA", "CRAB"), "word_choice")
    assert check.outcome is Outcome.WARNING
    assert [(p.page, p.message) for p in check.problems] == [
        (6, "Puzzle 1: SAND is part of SANDBAR, so a reader can find it in two places."),
        (6, "Puzzle 1: EVA is part of WAVE read backwards, so a reader can find it in two places."),
    ]


def test_very_short_words_are_a_warning():
    check = judged(with_words("OX", "SAND", "WAVE"), "word_choice")
    assert [p.message for p in check.problems] == [
        "Puzzle 1: OX has 2 letters, so it is likely to appear again by chance."
    ]


def test_words_kept_out_of_the_book_must_not_appear_in_a_grid():
    kept_out = with_words("SAND", "WAVE", "CRAB", prohibited_words=["ZEBRA"])
    clean = quality(interior(kept_out), kept_out).check("kept_out_words")
    assert clean.outcome is Outcome.PASSED
    assert clean.summary == "1 word kept out of this book: none appears in a grid."
    # The printed grid of puzzle 1 really spells RHA across its second row.
    listed = with_words("SAND", "WAVE", "CRAB", prohibited_words=["RHA"])
    check = quality(small_interior(), listed).check("kept_out_words")
    assert check.outcome is Outcome.FAILED
    assert [(p.page, p.message) for p in check.problems] == [
        (6, "The grid of puzzle 1 spells RHA, a word this book keeps out.")
    ]


def test_a_book_that_screens_nothing_says_so():
    check = quality(small_interior()).check("kept_out_words")
    assert check.outcome is Outcome.WARNING
    assert "No words are listed" in check.problems[0].message


def test_a_repeated_grid_is_an_error_however_it_is_turned():
    first = {}

    def edit(page, element):
        if not isinstance(element, LetterGrid) or page.number not in (6, 9):
            return element
        if page.number == 6:
            first["rows"] = element.rows
            return element
        return replace(element, rows=tuple(row[::-1] for row in first["rows"]))

    assert (9, "Puzzle 3 prints the same grid as puzzle 1.") in found(edit, "duplicate_puzzles")


def test_the_same_words_or_title_twice_are_warnings():
    def mutate(data):
        first, _, third, _ = data["word_search"]["puzzles"]
        third["target_ids"] = list(reversed(first["target_ids"]))
        third["title"] = first["title"]

    project = changed(small_book(), mutate)
    check = judged(project, "duplicate_puzzles")
    assert check.outcome is Outcome.WARNING
    assert [(p.page, p.message) for p in check.problems] == [
        (9, "Puzzle 3 hides exactly the words of puzzle 1."),
        (9, "Puzzles 1 and 3 share the title “Puzzle 1”."),
    ]


def test_words_repeated_across_the_book_are_a_warning():
    def mutate(data):
        first, second, _, last = data["word_search"]["puzzles"]
        last["target_ids"] = [first["target_ids"][0], *second["target_ids"][1:]]

    check = judged(changed(small_book(), mutate), "word_reuse")
    assert check.outcome is Outcome.WARNING
    assert [(p.page, p.message) for p in check.problems] == [
        (
            None,
            "2 words are used more often than the 2 times this book allows: CRAB (4), TIDE (3).",
        ),
        (10, "Every word of puzzle 4 appears in earlier puzzles."),
    ]


def test_words_that_run_fewer_ways_than_chance_would_give_are_noticed():
    assert too_few_directions(used=1, allowed=8, words=8)
    assert too_few_directions(used=2, allowed=8, words=12)
    assert not too_few_directions(used=3, allowed=8, words=16)
    assert not too_few_directions(used=1, allowed=2, words=4)  # That happens by chance.
    assert not too_few_directions(used=1, allowed=1, words=16)


def one_way_book(count):
    """The small book with a first puzzle of `count` words, on the level with eight directions."""

    def mutate(data):
        bank = data["word_search"]["banks"][0]["entries"]
        ids = []
        for number, display in enumerate(LONG_WORDS[:count]):
            bank.append({"id": f"long-{number}", "display": display})
            ids.append(f"long-{number}")
        first = data["word_search"]["puzzles"][0]
        first["target_ids"], first["difficulty"] = ids, "varied"

    return changed(small_book(), mutate)


LONG_WORDS = ("LIGHTHOUSE", "SHIPWRIGHT", "BREAKWATER", "FISHERMANS", "SEASHELLED", "TIDEWATERS")


def test_words_that_all_run_one_way_are_a_warning():
    """Ten letters fill a row of ten, so each long word here runs along a full row."""
    project = one_way_book(6)
    rows = (*LONG_WORDS, *("QZXVKQZXVK" for _ in range(4)))
    starts = {word: row for row, word in enumerate(rows[:6])}

    def edit(page, element):
        if not isinstance(element, LetterGrid) or page.number not in (6, 11):
            return element
        if page.number == 11 and element.origin_x > 300:
            return element  # The answer to puzzle 2.
        return replace(element, rows=rows) if len(element.rows) == 10 and starts else element

    check = quality(redrawn(project, edit), project).check("difficulty")
    assert (6, "All 6 words of puzzle 1 run right. Its level allows 8 directions.") in [
        (p.page, p.message) for p in check.problems
    ]
    assert check.outcome is Outcome.WARNING
    assert GRID_RULES in check.problems[0].remedy


def test_a_level_whose_puzzles_differ_widely_is_a_warning():
    check = judged(
        with_words("SAND", "WAVE", "CRAB", "TIDE", "KELP", "GULL", "SHELL"), "difficulty"
    )
    assert [(p.page, p.message) for p in check.problems] == [
        (None, "Puzzles of the level “gentle” hold between 3 and 7 words.")
    ]


def test_a_word_and_its_reversal_are_both_answered():
    """STOP can be read where POTS is marked; two words need two marks, not one each way."""

    def mutate(data):
        bank = data["word_search"]["banks"][0]
        first, second = data["word_search"]["puzzles"][0]["target_ids"][:2]
        for entry in bank["entries"]:
            entry["display"] = {first: "STOP", second: "POTS"}.get(entry["id"], entry["display"])

    book = changed(small_book(), mutate)
    assert problems(quality(interior(book), book), "answers") == []

    pair = book.word_search.puzzles[0].target_ids[:2]
    one, _ = pair
    one_less = grids(
        lambda grid: replace(grid, marks=tuple(m for m in grid.marks if m.target_id != one)),
        page=11,
    )
    twice = grids(
        lambda grid: replace(
            grid, marks=(*grid.marks, *(m for m in grid.marks if m.target_id == one))
        ),
        page=11,
    )
    first = {"STOP", "POTS"}
    for edit, said in ((one_less, "marks only one of"), (twice, "more than once")):
        page, message = found(edit, "answers", book)[0]
        assert page == 11 and said in message and all(word in message for word in first)


def test_letters_that_give_an_answer_away_are_named():
    bold = grids(lambda grid: replace(grid, emphasized=frozenset({(0, 0), (1, 0)})), page=6)
    assert found(bold, "letter_grids") == [
        (
            6,
            "2 letters in the grid of puzzle 1 are darker or bolder than the others, which "
            "gives something away.",
        )
    ]
