"""Generation 2: every word once, screened words kept out, directions spread evenly."""

import os
import subprocess
import sys
from collections import Counter
from dataclasses import replace

import pytest

from puzzlepress.wordsearch import (
    ALPHABET,
    Coordinate,
    Direction,
    GenerationConfig,
    GenerationStats,
    Grid,
    GridSize,
    TargetEntry,
    WordSearchError,
    generate_word_search,
    verify_word_search,
)

SHORT = ("OAR", "SAIL", "TIDE", "ROPE", "KELP", "GULL")
FORWARD = (Direction.RIGHT, Direction.DOWN, Direction.DOWN_RIGHT)


def config(width=9, height=9, directions=tuple(Direction), version=2, **limits):
    return GenerationConfig(GridSize(width, height), directions, version=version, **limits)


def generate(words=SHORT, settings=None, seed=1):
    entries = tuple(TargetEntry(f"w{i}", word) for i, word in enumerate(words))
    return generate_word_search(entries, settings or config(), seed)


def places(rows, word):
    """Every set of cells that spells a word in some direction. Written for the test only."""
    height, width = len(rows), len(rows[0])
    found = set()
    for y in range(height):
        for x in range(width):
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                cells = [(x + i * dx, y + i * dy) for i in range(len(word))]
                if all(
                    0 <= cx < width and 0 <= cy < height and rows[cy][cx] == letter
                    for (cx, cy), letter in zip(cells, word, strict=True)
                ):
                    found.add(frozenset(cells))
    return found


def solution_cells(puzzle):
    return [frozenset((c.x, c.y) for c in p.coordinates) for p in puzzle.solution.placements]


@pytest.mark.parametrize("words", [SHORT, ("OX", "ANT", "BEE"), ("LEVEL", "NOON", "OAR")])
def test_every_word_can_be_found_in_one_place_only(words):
    repeated = 0
    for seed in range(120):
        puzzle = generate(words, seed=seed)
        for placement, own in zip(puzzle.solution.placements, solution_cells(puzzle), strict=True):
            assert places(puzzle.grid.rows, placement.search) == {own}
        older = generate(words, config(version=1), seed=seed)
        repeated += any(len(places(older.grid.rows, word)) > 1 for word in words)
    assert repeated  # Generation 1 leaves it to chance, so this test can fail.


def test_screened_words_are_kept_out_of_the_grid():
    unwanted = ("CAT", "DOG", "PIG")
    spelled = 0
    for seed in range(120):
        puzzle = generate(settings=config(avoid=unwanted), seed=seed)
        assert not any(places(puzzle.grid.rows, word) for word in unwanted)
        older = generate(settings=config(version=1), seed=seed)
        spelled += any(places(older.grid.rows, word) for word in unwanted)
    assert spelled


def test_a_screened_word_inside_a_listed_word_stays_where_the_author_put_it():
    for seed in range(40):
        puzzle = generate(("CATTLE", "FARM"), config(avoid=("CAT",)), seed)
        (listed, _) = solution_cells(puzzle)
        (cat,) = places(puzzle.grid.rows, "CAT")
        assert cat <= listed


@pytest.mark.parametrize("directions", [tuple(Direction), FORWARD, (Direction.UP,)])
def test_words_are_spread_evenly_over_the_directions_of_the_level(directions):
    words = ("ANCHOR", "HARBOR", "LAGOON", *SHORT)
    for seed in range(60):
        puzzle = generate(words, config(11, 11, directions), seed)
        used = Counter(p.direction for p in puzzle.solution.placements)
        most, least = divmod(len(words), len(directions))[0] + 1, len(words) // len(directions)
        assert {used[d] for d in directions} <= {least, most}


def test_a_long_word_takes_a_direction_in_which_it_fits():
    words = ("LIGHTHOUSE", "BREAKWATER", *SHORT)
    for seed in range(40):
        puzzle = generate(words, config(12, 6), seed)
        long = {placement.direction for placement in puzzle.solution.placements[:2]}
        assert long == {Direction.RIGHT, Direction.LEFT}


@pytest.mark.parametrize(
    ("words", "at", "message"),
    [
        (("CARPET", "OAR", "CAR"), 2, "CAR is part of CARPET"),
        (("OAR", "OARSMAN"), 0, "OAR is part of OARSMAN"),
        (("LAGER", "REGAL"), 0, "LAGER is REGAL read backwards"),
        (("SAIL", "ALIAS"), 0, "SAIL is part of ALIAS read backwards"),
        (("TIDE POOL", "LOOP"), 1, "LOOP is part of TIDE POOL read backwards"),
    ],
)
def test_words_hidden_inside_each_other_are_refused_by_name(words, at, message):
    with pytest.raises(WordSearchError) as caught:
        generate(words)
    (issue,) = caught.value.issues
    assert (issue.path, issue.code) == (f"targets.{at}", "nested_target")
    assert issue.message.startswith(message)
    assert verify_word_search(generate(words, config(version=1))).valid  # As before.


def test_words_that_only_look_alike_are_accepted():
    assert verify_word_search(generate(("OAR", "ROAD", "ARK"))).valid


def test_running_out_of_letters_ends_within_the_limits():
    settings = config(4, 4, FORWARD, avoid=tuple(ALPHABET), max_restarts=3)
    with pytest.raises(WordSearchError) as caught:
        generate(("OAR",), settings)
    assert caught.value.issues[0].code == "search_exhausted"
    assert caught.value.stats.restarts == 3
    assert caught.value.stats.attempts <= settings.max_attempts


@pytest.mark.parametrize("most", [1, 5, 60])
def test_the_attempt_limit_holds_while_placing_and_while_filling(most):
    with pytest.raises(WordSearchError) as caught:
        generate(settings=config(max_attempts=most))
    assert caught.value.stats.attempts == most


def test_every_letter_of_the_alphabet_still_fills_the_grid():
    letters = Counter()
    for seed in range(40):
        puzzle = generate(("OAR",), config(15, 15), seed)
        letters.update("".join(puzzle.grid.rows))
    assert set(letters) == set(ALPHABET)
    assert max(letters.values()) < 1.4 * min(letters.values())


def test_a_known_result_stays_the_same():
    puzzle = generate(("FUEL PUMP", "AXLE", "GEAR"), config(8, 6, avoid=("OIL",)), seed=2026)
    assert puzzle.generation_version == 2
    assert puzzle.grid.rows == (
        "NGSPQQEZ",
        "ASEHYLEB",
        "WQVAXDWT",
        "NPEARPHD",
        "UWOVPWRI",
        "FUELPUMP",
    )
    assert puzzle.stats == GenerationStats(attempts=56, restarts=0)


def test_other_processes_and_hash_seeds_give_the_same_puzzle():
    code = (
        "from puzzlepress.wordsearch import *; print(generate_word_search("
        "tuple(TargetEntry(w, w) for w in ('ENGINE','PISTON','VALVE')), "
        "GenerationConfig(GridSize(9, 9), version=2, avoid=('OIL', 'GAS')), 7))"
    )
    results = {
        subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("0", "1", "4242")
    }
    assert len(results) == 1


@pytest.mark.parametrize(
    ("changes", "path", "code"),
    [
        ({"version": 3}, "config.version", "version"),
        ({"version": True}, "config.version", "version"),
        ({"version": 1, "avoid": ("CAT",)}, "config.avoid", "version"),
        ({"avoid": ("C4T",)}, "config.avoid.0", "characters"),
        ({"avoid": ("CAT", "C AT")}, "config.avoid.1", "duplicate_search"),
        ({"avoid": tuple(f"{a}{b}" for a in "ABCDE" for b in ALPHABET)}, "config.avoid", "count"),
    ],
)
def test_impossible_settings_are_refused(changes, path, code):
    with pytest.raises(WordSearchError) as caught:
        generate(settings=replace(config(), **changes))
    assert [(i.path, i.code) for i in caught.value.issues] == [(path, code)]


def test_the_verifier_counts_the_places_itself():
    puzzle = generate(("OAR", "TIDE"), config(6, 6, FORWARD, avoid=("CAT",)))
    assert verify_word_search(puzzle).valid
    taken = frozenset().union(*solution_cells(puzzle))
    free = next(
        (x, y) for y in range(6) for x in range(4) if not {(x + i, y) for i in range(3)} & taken
    )
    for word, code in (("OAR", "solution_count"), ("RAO", "solution_count"), ("CAT", "avoided")):
        x, y = free
        rows = [list(row) for row in puzzle.grid.rows]
        rows[y][x : x + 3] = word
        changed = replace(puzzle, grid=Grid(tuple("".join(row) for row in rows)))
        assert [issue.code for issue in verify_word_search(changed).issues] == [code]
        older = replace(
            changed, generation_version=1, config=replace(puzzle.config, version=1, avoid=())
        )
        assert verify_word_search(older).valid  # Generation 1 never promised it.


def test_a_result_must_name_the_generation_that_made_it():
    puzzle = generate()
    issues = verify_word_search(replace(puzzle, generation_version=1)).issues
    assert [issue.code for issue in issues] == ["version"]


def test_placements_keep_the_requested_order():
    puzzle = generate(("KELP", "ANCHOR", "OAR"))
    assert [p.search for p in puzzle.solution.placements] == ["KELP", "ANCHOR", "OAR"]
    assert isinstance(puzzle.solution.placements[0].start, Coordinate)
