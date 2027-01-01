"""Input policy for the standalone engine, independent of project schema v1."""

import re
from collections.abc import Sequence
from dataclasses import replace

from ..errors import MAX_SEED, ValidationIssue
from .models import (
    GENERATION_VERSIONS,
    Direction,
    GenerationConfig,
    Target,
    TargetEntry,
    WordSearchError,
)

# Engine input limits (docs/word-search.md).
MAX_TARGETS = 100
MAX_AVOIDED = 100
MAX_SEARCH_LETTERS = 50
MAX_GRID_SIDE = 50


def normalize_targets(entries: Sequence[TargetEntry]) -> tuple[Target, ...]:
    """Preserve display casing/spacing except edge ASCII spaces; grid uses A-Z.

    Only ASCII letters and literal spaces are accepted. Spaces are removed from
    search forms. IDs and normalized search forms must both be unique.
    """
    issues: list[ValidationIssue] = []
    targets: list[Target] = []
    ids: set[str] = set()
    forms: set[str] = set()
    if not 1 <= len(entries) <= MAX_TARGETS:
        raise WordSearchError(
            (ValidationIssue("targets", "count", f"Use 1..{MAX_TARGETS} targets."),)
        )
    for index, entry in enumerate(entries):
        path = f"targets.{index}"
        if not isinstance(entry.id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", entry.id):
            issues.append(
                ValidationIssue(
                    f"{path}.id", "id", "Use 1 to 64 letters, digits, hyphens or underscores (A-Z)."
                )
            )
        elif entry.id in ids:
            issues.append(
                ValidationIssue(
                    f"{path}.id",
                    "duplicate_id",
                    f"{entry.id} is already used. Every ID in this list must be different.",
                )
            )
        else:
            ids.add(entry.id)
        if (
            not isinstance(entry.display, str)
            or not 1 <= len(entry.display) <= 200
            or not re.fullmatch(r"[A-Za-z ]+", entry.display)
        ):
            message = "Use only the letters A to Z and spaces."
            if isinstance(entry.display, str) and 1 <= len(entry.display) <= 200:
                message = f"“{entry.display}”: use only the letters A to Z and spaces."
            if entry.display is None or entry.display == "":
                message = "Write a word here, using only the letters A to Z and spaces."
            issues.append(ValidationIssue(f"{path}.display", "characters", message))
            continue
        display = entry.display.strip(" ")
        search = display.replace(" ", "").upper()
        if not search:
            message = "Write a word here; spaces alone cannot be hidden."
            issues.append(ValidationIssue(f"{path}.display", "empty", message))
        elif len(search) > MAX_SEARCH_LETTERS:
            message = f"Use at most {MAX_SEARCH_LETTERS} letters; {display} has {len(search)}."
            issues.append(ValidationIssue(f"{path}.display", "length", message))
        elif search in forms:
            message = f"{display.upper()} is already in this list."
            issues.append(ValidationIssue(f"{path}.display", "duplicate_search", message))
        else:
            forms.add(search)
            targets.append(Target(entry.id, display, search))
    if issues:
        raise WordSearchError(tuple(issues))
    return tuple(targets)


def normalize_config(config: GenerationConfig) -> GenerationConfig:
    issues: list[ValidationIssue] = []
    for name, value, low, high in (
        ("width", config.size.width, 1, MAX_GRID_SIDE),
        ("height", config.size.height, 1, MAX_GRID_SIDE),
        ("max_restarts", config.max_restarts, 0, 100),
        ("max_attempts", config.max_attempts, 1, 1_000_000),
    ):
        if type(value) is not int or not low <= value <= high:
            issues.append(
                ValidationIssue(
                    f"config.{name}", "range", f"Use a whole number from {low} to {high}."
                )
            )
    if (
        not config.directions
        or any(not isinstance(direction, Direction) for direction in config.directions)
        or len(set(config.directions)) != len(config.directions)
    ):
        issues.append(
            ValidationIssue(
                "config.directions", "directions", "Choose at least one direction, each once."
            )
        )
    avoid: tuple[str, ...] = ()
    if type(config.version) is not int or config.version not in GENERATION_VERSIONS:
        issues.append(ValidationIssue("config.version", "version", "Use generation 1 or 2."))
    elif config.avoid and config.version < 2:
        message = "Keeping words out of a grid needs generation 2."
        issues.append(ValidationIssue("config.avoid", "version", message))
    elif config.avoid:
        avoid, problems = _avoided(config.avoid)
        issues += problems
    if issues:
        raise WordSearchError(tuple(issues))
    # Caller ordering is not a semantic input. Always use declaration order.
    return replace(
        config, directions=tuple(d for d in Direction if d in config.directions), avoid=avoid
    )


def _avoided(words: Sequence[str]) -> tuple[tuple[str, ...], tuple[ValidationIssue, ...]]:
    """Search forms of the words to keep out, in alphabetical order."""
    path = "config.avoid"
    if isinstance(words, str) or len(words) > MAX_AVOIDED:
        message = f"List at most {MAX_AVOIDED} words to keep out."
        return (), (ValidationIssue(path, "count", message),)
    try:
        targets = normalize_targets(tuple(TargetEntry(str(i), w) for i, w in enumerate(words)))
    except WordSearchError as error:
        return (), tuple(
            replace(issue, path=f"{path}.{issue.path.split('.')[1]}") for issue in error.issues
        )
    return tuple(sorted(target.search for target in targets)), ()


def normalize_seed(seed: int | str) -> int:
    if isinstance(seed, str) and re.fullmatch(r"[0-9]+", seed.strip()):
        digits = seed.strip().lstrip("0") or "0"
        seed = int(digits) if len(digits) <= 20 else MAX_SEED + 1
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise WordSearchError(
            (ValidationIssue("seed", "seed", f"Use a whole number from 0 to {MAX_SEED}."),)
        )
    return seed


def validate_fit(targets: tuple[Target, ...], config: GenerationConfig) -> None:
    issues = tuple(
        ValidationIssue(
            f"targets.{i}",
            "cannot_fit",
            f"{target.display} has {len(target.search)} letters, too long for a "
            f"{config.size.width} x {config.size.height} grid in the directions this level "
            "allows. Use a larger grid or a shorter word.",
        )
        for i, target in enumerate(targets)
        if not any(
            (d.dx == 0 or len(target.search) <= config.size.width)
            and (d.dy == 0 or len(target.search) <= config.size.height)
            for d in config.directions
        )
    )
    if issues:
        raise WordSearchError(issues)


def validate_separate(targets: tuple[Target, ...], config: GenerationConfig) -> None:
    """Generation 2 hides each word in one place, so no word may be part of another."""
    if config.version < 2:
        return
    issues: list[ValidationIssue] = []
    for index, target in enumerate(targets):
        for position, other in enumerate(targets):
            backwards = target.search[::-1]
            if len(target.search) == len(other.search):
                if index >= position or backwards != other.search:
                    continue
                relation = f"is {other.display} read backwards"
            elif target.search in other.search:
                relation = f"is part of {other.display}"
            elif backwards in other.search:
                relation = f"is part of {other.display} read backwards"
            else:
                continue
            issues.append(
                ValidationIssue(
                    f"targets.{index}",
                    "nested_target",
                    f"{target.display} {relation}, so it could be found in two places. "
                    "Replace one of the two words.",
                )
            )
            break
    if issues:
        raise WordSearchError(tuple(issues))
