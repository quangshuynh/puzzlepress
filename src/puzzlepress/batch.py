"""Project-driven generation and quality reporting; no printing or filesystem I/O."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from itertools import combinations

from .cancellation import checkpoint
from .content import PIPELINE_VERSION, PuzzleDefinition, QualityConfig, WordSearchContent
from .content_validation import validate_word_search_content
from .errors import ProjectError, ValidationIssue
from .identity import build_identity
from .models import Project
from .quality import (
    PuzzleQuality,
    PuzzleSimilarity,
    QualityFinding,
    WordReuse,
    analyze_word_search,
    compare_target_sets,
)
from .validation import validate_project
from .wordsearch import (
    GenerationStats,
    Target,
    WordSearch,
    WordSearchError,
    generate_word_search,
    normalize_targets,
    verify_word_search,
)
from .wordsearch.validation import normalize_seed

FOUND_TWICE = (
    "A listed word can be found in a second place, so a reader may circle the wrong one. Draw "
    "another grid for this puzzle (a new variant)."
)
HELD_TWICE = (
    "{word} is part of {holder}, so every grid of this puzzle holds it twice. Replace one of them."
)
KEPT_OUT = (
    "The grid spells a word this book keeps out. Draw another grid for this puzzle (a new "
    "variant), or replace the listed word it is part of."
)


@dataclass(frozen=True)
class ContentAnalysis:
    reuse: tuple[WordReuse, ...]
    similarities: tuple[PuzzleSimilarity, ...]
    findings: tuple[QualityFinding, ...]


@dataclass(frozen=True)
class PuzzleResult:
    id: str
    title: str
    theme: str
    difficulty: str
    seed: int
    puzzle: WordSearch | None
    quality: PuzzleQuality | None
    errors: tuple[ValidationIssue, ...] = ()
    failure_stats: GenerationStats | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "theme": self.theme,
            "difficulty": self.difficulty,
            "seed": str(self.seed),
            "errors": [asdict(error) for error in self.errors],
            "failure_stats": asdict(self.failure_stats) if self.failure_stats else None,
            "quality": asdict(self.quality) if self.quality else None,
            "puzzle": _puzzle_dict(self.puzzle) if self.puzzle else None,
        }


@dataclass(frozen=True)
class BatchReport:
    identity: str
    puzzles: tuple[PuzzleResult, ...]
    content: ContentAnalysis
    findings: tuple[QualityFinding, ...]
    quality_config: QualityConfig = QualityConfig()
    pipeline_version: int = PIPELINE_VERSION

    @property
    def success(self) -> bool:
        return all(result.puzzle is not None and not result.errors for result in self.puzzles)

    @property
    def clean(self) -> bool:
        return self.success and not self.findings

    def to_dict(self) -> dict[str, object]:
        """Independent JSON-compatible presentation for terminal or web adapters."""
        return {
            "pipeline_version": self.pipeline_version,
            "identity": self.identity,
            "success": self.success,
            "clean": self.clean,
            "quality_config": asdict(self.quality_config),
            "puzzles": [result.to_dict() for result in self.puzzles],
            "reuse": [asdict(reuse) for reuse in self.content.reuse],
            "similarities": [asdict(similarity) for similarity in self.content.similarities],
            "findings": [asdict(finding) for finding in self.findings],
        }


def _puzzle_dict(puzzle: WordSearch) -> dict[str, object]:
    return {
        "generation_version": puzzle.generation_version,
        "config": {
            "width": puzzle.config.size.width,
            "height": puzzle.config.size.height,
            "directions": [d.name.lower().replace("_", "-") for d in puzzle.config.directions],
            "max_restarts": puzzle.config.max_restarts,
            "max_attempts": puzzle.config.max_attempts,
            **({"avoid": list(puzzle.config.avoid)} if puzzle.config.version > 1 else {}),
        },
        "grid": list(puzzle.grid.rows),
        "targets": [asdict(target) for target in puzzle.targets],
        "stats": asdict(puzzle.stats),
        "placements": [
            {
                "target_id": p.target_id,
                "search": p.search,
                "start": asdict(p.start),
                "end": asdict(p.end),
                "direction": p.direction.name.lower().replace("_", "-"),
            }
            for p in puzzle.solution.placements
        ],
    }


def puzzle_digest(puzzle: WordSearch) -> str:
    """Content digest of a generated puzzle's reported grid, targets and solution."""
    material = json.dumps(
        _puzzle_dict(puzzle), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return "sha256-" + hashlib.sha256(material).hexdigest()


def derive_puzzle_seed(seed: int | str, puzzle_id: str, variant: int = 0) -> int:
    """Stable SHA-256 domain-separated derivation, independent of batch order.

    Variant 0 is the grid a puzzle has always had; any other number adds itself to the
    material, so only that puzzle's grid changes.
    """
    if not isinstance(puzzle_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", puzzle_id):
        raise WordSearchError((ValidationIssue("puzzle_id", "id", "Expected a valid puzzle ID."),))
    parts = ["puzzlepress-word-search", PIPELINE_VERSION, normalize_seed(seed), puzzle_id]
    material = json.dumps(
        [*parts, variant] if variant else parts, ensure_ascii=True, separators=(",", ":")
    ).encode("ascii")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")


def analyze_content(content: WordSearchContent) -> ContentAnalysis:
    """Analyze authored reuse/duplicates even before generating any grids."""
    normalized, issues = validate_word_search_content(content.to_dict())
    if normalized is None:
        raise ProjectError(issues)
    return _analyze_content(normalized, {})


def _analyze_content(
    content: WordSearchContent, generated: dict[str, WordSearch]
) -> ContentAnalysis:
    forms = {
        definition.id: frozenset(
            t.search for t in normalize_targets(content.entries_for(definition))
        )
        for definition in content.puzzles
    }
    usage: dict[str, list[str]] = {}
    for definition in content.puzzles:
        for word in sorted(forms[definition.id]):
            usage.setdefault(word, []).append(definition.id)
    reuse = tuple(
        WordReuse(word, tuple(ids)) for word, ids in sorted(usage.items()) if len(ids) > 1
    )
    findings: list[QualityFinding] = []
    for item in reuse:
        if len(item.puzzle_ids) > content.quality.max_word_reuse:
            findings.append(
                QualityFinding(
                    "word_reuse",
                    f"This word is in {len(item.puzzle_ids)} puzzles; the book allows "
                    f"{content.quality.max_word_reuse}. Replace it in some of them, or raise "
                    "max_word_reuse.",
                    item.puzzle_ids,
                    (item.word,),
                )
            )
    similarities: list[PuzzleSimilarity] = []
    for left, right in combinations(content.puzzles, 2):
        a, b = generated.get(left.id), generated.get(right.id)
        similarity = compare_target_sets(
            left.id,
            right.id,
            forms[left.id],
            forms[right.id],
            a.grid if a else None,
            b.grid if b else None,
        )
        similarities.append(similarity)
        if similarity.identical_targets:
            findings.append(
                QualityFinding(
                    "duplicate_targets",
                    "These puzzles list the same words. Replace the words of one.",
                    (left.id, right.id),
                    similarity.shared_words,
                )
            )
        elif similarity.target_jaccard >= content.quality.target_similarity_threshold:
            findings.append(
                QualityFinding(
                    "similar_targets",
                    f"These puzzles share {len(similarity.shared_words)} of their "
                    f"{len(forms[left.id] | forms[right.id])} words. Replace some in one of them.",
                    (left.id, right.id),
                    similarity.shared_words,
                )
            )
        if (
            similarity.grid_agreement is not None
            and similarity.grid_agreement >= content.quality.grid_similarity_threshold
        ):
            findings.append(
                QualityFinding(
                    "similar_grids",
                    f"{similarity.grid_agreement:.0%} of the letters in these two grids are the "
                    "same. Draw another grid for one of them (a new variant).",
                    (left.id, right.id),
                )
            )
    return ContentAnalysis(reuse, tuple(similarities), tuple(findings))


def generate_puzzle(
    project: Project, definition: PuzzleDefinition
) -> tuple[PuzzleResult, tuple[QualityFinding, ...]]:
    """One puzzle of a valid project as its batch makes it, and what its grid check found."""
    content = project.word_search
    assert content is not None
    seed = derive_puzzle_seed(project.build.seed, definition.id, definition.variant)

    def result(
        puzzle: WordSearch | None = None,
        quality: PuzzleQuality | None = None,
        errors: tuple[ValidationIssue, ...] = (),
        stats: GenerationStats | None = None,
    ) -> PuzzleResult:
        d = definition
        return PuzzleResult(
            d.id, d.title, d.theme, d.difficulty, seed, puzzle, quality, errors, stats
        )

    try:
        puzzle = generate_word_search(
            content.entries_for(definition), content.config_for(definition), seed
        )
    except WordSearchError as error:
        return result(errors=error.issues, stats=error.stats), ()
    verification = verify_word_search(puzzle)
    if not verification.valid:
        raise RuntimeError(f"Generated puzzle failed verification: {verification.issues!r}")
    quality = analyze_word_search(puzzle, content.quality.prohibited_words)
    findings: list[QualityFinding] = []
    for code, scan, message in (
        ("accidental_target", quality.accidental_targets, FOUND_TWICE),
        ("prohibited_word", quality.prohibited, KEPT_OUT),
    ):
        if words := tuple(sorted({o.word for o in scan.occurrences})):
            findings.append(
                QualityFinding(
                    code,
                    _inside(code, words, puzzle.targets) or message,
                    (definition.id,),
                    words,
                )
            )
        if scan.truncated:
            findings.append(
                QualityFinding(
                    "scan_truncated",
                    "This grid has more of these words than a report lists "
                    f"({len(scan.occurrences)}), so some are missing here ({code}).",
                    (definition.id,),
                )
            )
    return result(puzzle, quality), tuple(findings)


def _inside(code: str, words: tuple[str, ...], targets: tuple[Target, ...]) -> str | None:
    """What to do when the word list itself is the cause: another grid would not help."""
    said: list[str] = []
    for word in words:
        itself = next((t.display for t in targets if t.search == word), None)
        holders = [
            (t.display, "" if word in t.search else " read backwards")
            for t in targets
            if t.search != word and (word in t.search or word[::-1] in t.search)
        ]
        if code == "prohibited_word" and itself is not None:
            said.append(
                f"{itself} is a word this book keeps out, and it is in this puzzle's word list. "
                f"Replace {itself}; another grid would spell it too."
            )
        elif not holders:
            return None
        elif code == "prohibited_word":
            holder, how = holders[0]
            said.append(
                f"{word} is a word this book keeps out, and it is part of {holder}{how}. Replace "
                f"{holder}; another grid would spell it too."
            )
        else:
            holder, how = holders[0]
            said.append(HELD_TWICE.format(word=itself or word, holder=f"{holder}{how}"))
    return " ".join(said)


def generate_batch(project: Project) -> BatchReport:
    """Generate every definition (see content.MAX_*); keep successes and expected failures.

    Invalid source fails validation before generation. Bounded placement failures
    are recorded per puzzle and do not prevent later definitions from running.
    Warnings never silently trigger regeneration or change authored inputs.
    """
    project = validate_project(project.to_dict()).require_project()
    content = project.word_search
    if content is None:
        raise ProjectError(
            (ValidationIssue("word_search", "required", "Project has no puzzle definitions."),)
        )
    results: list[PuzzleResult] = []
    findings: list[QualityFinding] = []
    generated: dict[str, WordSearch] = {}
    for index, definition in enumerate(content.puzzles):
        checkpoint("generate_puzzles", index, len(content.puzzles))
        result, own = generate_puzzle(project, definition)
        results.append(result)
        findings += own
        if result.puzzle is not None:
            generated[definition.id] = result.puzzle
    analysis = _analyze_content(content, generated)
    return BatchReport(
        build_identity(project),
        tuple(results),
        analysis,
        (*analysis.findings, *findings),
        quality_config=content.quality,
    )
