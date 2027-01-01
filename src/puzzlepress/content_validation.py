"""Schema-v1 optional word_search section, including reference and fit checks."""

import re
from dataclasses import replace
from typing import cast

from .content import (
    MAX_BANK_ENTRIES,
    MAX_BANKS,
    MAX_BATCH_ATTEMPTS,
    MAX_PROFILES,
    MAX_PUZZLE_TARGETS,
    MAX_PUZZLES,
    MAX_VARIANT,
    DifficultyProfile,
    PuzzleDefinition,
    QualityConfig,
    WordBank,
    WordSearchContent,
)
from .errors import NOT_TEXT, ValidationIssue
from .numeric import finite
from .wordsearch.models import (
    GENERATION_VERSION,
    GENERATION_VERSIONS,
    Direction,
    GenerationConfig,
    GridSize,
    TargetEntry,
    WordSearchError,
)
from .wordsearch.validation import (
    normalize_config,
    normalize_targets,
    validate_fit,
    validate_separate,
)

MAX_TEXT = 200  # Characters in an ID, title, theme or level name.


class _Reader:
    def __init__(self) -> None:
        self.issues: list[ValidationIssue] = []

    def issue(self, path: str, code: str, message: str) -> None:
        self.issues.append(ValidationIssue(path, code, message))

    def mapping(self, value: object, path: str, fields: set[str]) -> dict[str, object]:
        if not isinstance(value, dict):
            self.issue(path, "type", "Expected a mapping.")
            return {}
        for key in sorted(value, key=str):
            if not isinstance(key, str) or key not in fields:
                self.issue(f"{path}.{key}", "unknown_field", "Unknown field.")
        return cast(dict[str, object], value)

    def sequence(
        self, value: object, path: str, maximum: int, minimum: int = 1, noun: str = "entries"
    ) -> list[object]:
        if not isinstance(value, list):
            self.issue(path, "count", "Expected a list.")
            return []
        if not minimum <= len(value) <= maximum:
            allowed = f"{minimum} to {maximum}" if minimum else f"at most {maximum}"
            self.issue(path, "count", f"List {allowed} {noun}; there are {len(value)}.")
            return []
        return cast(list[object], value)

    def text(self, value: object, path: str, identifier: bool = False) -> str:
        problem = ""
        if value is None or isinstance(value, str) and not value.strip():
            problem = "This cannot be empty."
        elif not isinstance(value, str):
            problem = NOT_TEXT
        elif len(value) > MAX_TEXT:
            problem = f"Use at most {MAX_TEXT} characters; this has {len(value)}."
        elif any(0xD800 <= ord(c) <= 0xDFFF for c in value):
            problem = "This contains characters that are not valid text."
        if problem:
            self.issue(path, "text", problem)
            return ""
        value = cast(str, value).strip()
        if identifier and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            self.issue(path, "id", "Use 1 to 64 letters, digits, hyphens or underscores (A-Z).")
        return value

    def unique(self, ids: list[str], path: str, field: str = "") -> None:
        """Report a repeated ID where it is written: the entry, or `field` inside it."""
        seen: set[str] = set()
        for index, identifier in enumerate(ids):
            if identifier in seen:
                self.issue(
                    f"{path}.{index}{field}",
                    "duplicate_id",
                    f"{identifier} is already used. Every ID in this list must be different.",
                )
            if identifier:
                seen.add(identifier)

    def engine_issues(
        self,
        error: WordSearchError,
        path: str,
        target_field: str = "target_ids",
        scalar_targets: bool = False,
    ) -> None:
        for issue in error.issues:
            parts = issue.path.split(".")
            if parts[0] == "config":
                parts = parts[1:]
            elif parts[0] == "targets":
                parts[0] = target_field
                if scalar_targets:
                    parts = parts[:2]
            self.issue(f"{path}.{'.'.join(parts)}", issue.code, issue.message)


def validate_word_search_content(
    value: object,
) -> tuple[WordSearchContent | None, tuple[ValidationIssue, ...]]:
    reader = _Reader()
    root = reader.mapping(
        value, "word_search", {"generation_version", "banks", "profiles", "puzzles", "quality"}
    )
    generation = root.get("generation_version", GENERATION_VERSION)
    if type(generation) is not int or generation not in GENERATION_VERSIONS:
        reader.issue("word_search.generation_version", "version", "Use generation 1 or 2.")
        generation = GENERATION_VERSION
    # `broken` holds the IDs of banks and profiles already reported, so that one mistake in
    # a shared bank is not repeated for every puzzle that uses it.
    broken: set[tuple[str, str]] = set()
    banks = _banks(reader, root.get("banks"), broken)
    profiles = _profiles(reader, root.get("profiles"), broken)
    puzzles: list[PuzzleDefinition] = []
    for i, raw in enumerate(
        reader.sequence(root.get("puzzles"), "word_search.puzzles", MAX_PUZZLES, noun="puzzles")
    ):
        path = f"word_search.puzzles.{i}"
        data = reader.mapping(
            raw, path, {"id", "title", "theme", "bank", "target_ids", "difficulty", "variant"}
        )
        values = {
            key: reader.text(data.get(key), f"{path}.{key}", key not in ("title", "theme"))
            for key in ("id", "title", "theme", "bank", "difficulty")
        }
        target_ids = tuple(
            reader.text(item, f"{path}.target_ids.{j}", True)
            for j, item in enumerate(
                reader.sequence(
                    data.get("target_ids"), f"{path}.target_ids", MAX_PUZZLE_TARGETS, noun="words"
                )
            )
        )
        reader.unique(list(target_ids), f"{path}.target_ids")
        variant = data.get("variant", 0)
        if type(variant) is not int or not 0 <= variant <= MAX_VARIANT:
            message = f"Use a whole number from 0 to {MAX_VARIANT}."
            reader.issue(f"{path}.variant", "range", message)
            variant = 0
        definition = PuzzleDefinition(
            values["id"],
            values["title"],
            values["theme"],
            values["bank"],
            target_ids,
            values["difficulty"],
            variant,
        )
        puzzles.append(definition)
        bank = next((b for b in banks if b.id == definition.bank), None)
        profile = next((p for p in profiles if p.id == definition.difficulty), None)
        for kind, name, found in (
            ("bank", definition.bank, bank),
            ("difficulty", definition.difficulty, profile),
        ):
            if found is None and name and (kind, name) not in broken:
                noun = "word bank" if kind == "bank" else "difficulty profile"
                message = f"The book has no {noun} with the ID {name}."
                reader.issue(f"{path}.{kind}", "reference", message)
        if bank is not None:
            entries = {entry.id: entry for entry in bank.entries}
            for j, target_id in enumerate(target_ids):
                if target_id and target_id not in entries:
                    message = f"The word bank {bank.id} has no word with the ID {target_id}."
                    reader.issue(f"{path}.target_ids.{j}", "reference", message)
            known = bool(target_ids) and all(t in entries for t in target_ids)
            if profile is not None and known and len(set(target_ids)) == len(target_ids):
                try:
                    targets = normalize_targets(tuple(entries[t] for t in target_ids))
                    validate_fit(targets, profile.config)
                    validate_separate(targets, replace(profile.config, version=generation))
                except WordSearchError as error:
                    reader.engine_issues(error, path, scalar_targets=True)
    reader.unique([p.id for p in puzzles], "word_search.puzzles", ".id")
    budgets = {profile.id: profile.config.max_attempts for profile in profiles}
    work = sum(budgets.get(p.difficulty, 0) for p in puzzles)
    if work > MAX_BATCH_ATTEMPTS:
        reader.issue(
            "word_search.puzzles",
            "work_budget",
            f"The puzzles' profiles allow {work:,} candidate checks in total; a batch may "
            f"use at most {MAX_BATCH_ATTEMPTS:,}. Lower max_attempts or use fewer puzzles.",
        )
    quality = _quality(reader, root.get("quality", {}))
    if reader.issues:
        return None, tuple(reader.issues)
    return WordSearchContent(tuple(banks), tuple(profiles), tuple(puzzles), quality, generation), ()


def _banks(reader: _Reader, raw: object, broken: set[tuple[str, str]]) -> list[WordBank]:
    banks: list[WordBank] = []
    ids: list[str] = []
    for i, item in enumerate(reader.sequence(raw, "word_search.banks", MAX_BANKS, noun="banks")):
        path = f"word_search.banks.{i}"
        data = reader.mapping(item, path, {"id", "entries"})
        identifier = reader.text(data.get("id"), f"{path}.id", True)
        ids.append(identifier)
        entries: list[TargetEntry] = []
        for j, raw_entry in enumerate(
            reader.sequence(data.get("entries"), f"{path}.entries", MAX_BANK_ENTRIES, noun="words")
        ):
            entry_path = f"{path}.entries.{j}"
            entry = reader.mapping(raw_entry, entry_path, {"id", "display"})
            entry_id = reader.text(entry.get("id"), f"{entry_path}.id", True)
            # Pass untrimmed display through the engine's exact ASCII policy.
            display = entry.get("display")
            entries.append(TargetEntry(entry_id, cast(str, display)))
        try:
            normalized = normalize_targets(entries) if entries else ()
        except WordSearchError as error:
            reader.engine_issues(error, path, "entries")
            normalized = ()
        if normalized:
            words = tuple(TargetEntry(t.id, t.display) for t in normalized)
            banks.append(WordBank(identifier, words))
        else:
            broken.add(("bank", identifier))
    reader.unique(ids, "word_search.banks", ".id")
    return banks


def _profiles(
    reader: _Reader, raw: object, broken: set[tuple[str, str]]
) -> list[DifficultyProfile]:
    profiles: list[DifficultyProfile] = []
    ids: list[str] = []
    for i, item in enumerate(
        reader.sequence(raw, "word_search.profiles", MAX_PROFILES, noun="difficulty profiles")
    ):
        path = f"word_search.profiles.{i}"
        data = reader.mapping(
            item, path, {"id", "width", "height", "directions", "max_restarts", "max_attempts"}
        )
        identifier = reader.text(data.get("id"), f"{path}.id", True)
        ids.append(identifier)
        directions: list[Direction] = []
        names = {d.name.lower().replace("_", "-"): d for d in Direction}
        for j, name in enumerate(
            reader.sequence(data.get("directions"), f"{path}.directions", 8, noun="directions")
        ):
            if not isinstance(name, str) or name not in names:
                message = f"Use one of: {', '.join(names)}."
                reader.issue(f"{path}.directions.{j}", "direction", message)
            else:
                directions.append(names[name])
        config = GenerationConfig(
            GridSize(cast(int, data.get("width")), cast(int, data.get("height"))),
            tuple(directions),
            cast(int, data.get("max_restarts", 20)),
            cast(int, data.get("max_attempts", 100_000)),
        )
        try:
            profiles.append(DifficultyProfile(identifier, normalize_config(config)))
        except WordSearchError as error:
            if directions:
                reader.engine_issues(error, path)
            else:  # The missing directions are reported above.
                sizes = tuple(i for i in error.issues if i.path != "config.directions")
                reader.engine_issues(WordSearchError(sizes), path)
            broken.add(("difficulty", identifier))
    reader.unique(ids, "word_search.profiles", ".id")
    return profiles


def _quality(reader: _Reader, raw: object) -> QualityConfig:
    path = "word_search.quality"
    data = reader.mapping(
        raw,
        path,
        {
            "max_word_reuse",
            "target_similarity_threshold",
            "grid_similarity_threshold",
            "prohibited_words",
        },
    )
    reuse = data.get("max_word_reuse", 2)
    if type(reuse) is not int or not 1 <= reuse <= 20:
        reader.issue(f"{path}.max_word_reuse", "range", "Use a whole number from 1 to 20.")
        reuse = 2
    thresholds: list[float] = []
    for key, default in (("target_similarity_threshold", 0.8), ("grid_similarity_threshold", 0.9)):
        value = data.get(key, default)
        if (
            type(value) not in (int, float)
            or not 0 < cast(float, value) <= 1
            or not finite(cast(float, value))
        ):
            reader.issue(f"{path}.{key}", "range", "Use a number above 0 and up to 1.")
            value = default
        thresholds.append(float(cast(float, value)))
    words = reader.sequence(data.get("prohibited_words", []), f"{path}.prohibited_words", 100, 0)
    prohibited: tuple[str, ...] = ()
    if words:
        try:
            prohibited = tuple(
                sorted(
                    t.search
                    for t in normalize_targets(
                        tuple(TargetEntry(str(i), cast(str, word)) for i, word in enumerate(words))
                    )
                )
            )
        except WordSearchError as error:
            reader.engine_issues(error, path, "prohibited_words", scalar_targets=True)
    return QualityConfig(reuse, thresholds[0], thresholds[1], prohibited)
