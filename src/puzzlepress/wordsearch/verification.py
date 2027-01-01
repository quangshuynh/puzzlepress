"""Check authoritative solutions independently of the placement implementation."""

from collections.abc import Iterator

from ..errors import ValidationIssue
from .models import (
    ALPHABET,
    Direction,
    Target,
    TargetEntry,
    VerificationResult,
    WordSearch,
    WordSearchError,
)
from .validation import (
    normalize_config,
    normalize_seed,
    normalize_targets,
    validate_fit,
    validate_separate,
)

Cell = tuple[int, int]


def verify_word_search(puzzle: WordSearch) -> VerificationResult:
    """Check typed values, including deliberately corrupted result metadata.

    Targets embedded in the result are the requested manifest. This checks
    internal consistency, not authenticity against an external source or seed
    replay. Generation 2 promises one place per word and none for a screened word,
    so its grids are also searched; generation 1 makes no such promise.
    """
    issues: list[ValidationIssue] = []
    try:
        config = normalize_config(puzzle.config)
        targets = normalize_targets(tuple(TargetEntry(t.id, t.display) for t in puzzle.targets))
        normalize_seed(puzzle.seed)
        validate_fit(targets, config)
        validate_separate(targets, config)
    except WordSearchError as error:
        return VerificationResult(error.issues)
    if targets != puzzle.targets:
        issues.append(ValidationIssue("targets", "metadata", "Target normalization disagrees."))
    if puzzle.generation_version != config.version:
        issues.append(ValidationIssue("generation_version", "version", "Unsupported generation."))
    width, height = config.size.width, config.size.height
    rows = puzzle.grid.rows
    if len(rows) != height or any(len(row) != width for row in rows):
        issues.append(
            ValidationIssue("grid", "dimensions", "Grid dimensions disagree with config.")
        )
    if any(letter not in ALPHABET for row in rows for letter in row):
        issues.append(ValidationIssue("grid", "alphabet", "Grid must contain only A-Z."))
    expected = {target.id: target for target in targets}
    seen: set[str] = set()
    occupied: dict[Cell, str] = {}
    placed: dict[str, frozenset[Cell]] = {}
    for index, placement in enumerate(puzzle.solution.placements):
        path = f"solution.placements.{index}"
        target = expected.get(placement.target_id)
        if target is None:
            issues.append(ValidationIssue(path, "unknown_target", "Unknown target ID."))
        if placement.target_id in seen:
            issues.append(
                ValidationIssue(path, "duplicate_placement", "Target placed more than once.")
            )
        seen.add(placement.target_id)
        if target is None or target.search != placement.search:
            issues.append(ValidationIssue(path, "metadata", "Placement search form disagrees."))
        if (
            not isinstance(placement.direction, Direction)
            or placement.direction not in config.directions
        ):
            issues.append(ValidationIssue(path, "direction", "Direction is not enabled."))
            continue
        if type(placement.start.x) is not int or type(placement.start.y) is not int:
            issues.append(ValidationIssue(path, "coordinate", "Coordinates must be integers."))
            continue
        # Deliberately do not call Placement.coordinates, .end, or _can_place.
        dx, dy = placement.direction.value
        placed[placement.target_id] = frozenset(
            (placement.start.x + offset * dx, placement.start.y + offset * dy)
            for offset in range(len(placement.search))
        )
        for offset, letter in enumerate(placement.search):
            x = placement.start.x + offset * dx
            y = placement.start.y + offset * dy
            if not (0 <= x < width and 0 <= y < height):
                issues.append(ValidationIssue(path, "bounds", "Placement leaves the grid."))
                break
            if y >= len(rows) or x >= len(rows[y]) or rows[y][x] != letter:
                issues.append(ValidationIssue(path, "spelling", "Grid disagrees with placement."))
                break
            if (x, y) in occupied and occupied[x, y] != letter:
                issues.append(ValidationIssue(path, "overlap", "Overlapping letters conflict."))
            occupied[x, y] = letter
    for target in targets:
        if target.id not in seen:
            issues.append(
                ValidationIssue("solution", "missing_target", f"Missing target {target.id}.")
            )
    if not issues and config.version >= 2:
        issues += _search(rows, targets, placed, config.avoid)
    return VerificationResult(tuple(issues))


def _search(
    rows: tuple[str, ...],
    targets: tuple[Target, ...],
    placed: dict[str, frozenset[Cell]],
    avoid: tuple[str, ...],
) -> list[ValidationIssue]:
    """Look for every word along every line, whatever the solution says."""
    issues: list[ValidationIssue] = []
    lines = list(_lines(rows))
    for index, target in enumerate(targets):
        places = _places(lines, target.search)
        if places != {placed[target.id]}:
            message = f"{target.display} can be found in {len(places)} places."
            issues.append(ValidationIssue(f"targets.{index}", "solution_count", message))
    for word in avoid:
        loose = [
            place
            for place in _places(lines, word)
            if not any(place <= cells for cells in placed.values())
        ]
        if loose:
            message = f"The grid spells {word}, a word to keep out."
            issues.append(ValidationIssue("grid", "avoided", message))
    return issues


def _lines(rows: tuple[str, ...]) -> Iterator[tuple[str, list[Cell]]]:
    """Every row, column and diagonal, as its letters and their cells."""
    height, width = len(rows), len(rows[0])
    left = [(0, y) for y in range(height)]
    top = [(x, 0) for x in range(width)]
    bottom = [(x, height - 1) for x in range(width)]
    for (dx, dy), starts in (
        ((1, 0), left),
        ((0, 1), top),
        ((1, 1), [*top, *left[1:]]),
        ((1, -1), [*bottom, *left[:-1]]),
    ):
        for x, y in starts:
            cells: list[Cell] = []
            while 0 <= x < width and 0 <= y < height:
                cells.append((x, y))
                x, y = x + dx, y + dy
            yield "".join(rows[cy][cx] for cx, cy in cells), cells


def _places(lines: list[tuple[str, list[Cell]]], word: str) -> set[frozenset[Cell]]:
    places: set[frozenset[Cell]] = set()
    for text, cells in lines:
        for form in (word, word[::-1]):
            start = text.find(form)
            while start >= 0:
                places.add(frozenset(cells[start : start + len(word)]))
                start = text.find(form, start + 1)
    return places
