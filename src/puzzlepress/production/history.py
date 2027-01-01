"""What was built, and what changed from one build to the next.

A build's files are a function of the source alone, so they cannot say when they were
made or how they differ from the ones before. A record can: one small file per build in
`.<output>.builds/` beside the output folder, written by whoever started the build
(Studio and its production worker). Nothing is decided from the records, and deleting
them loses nothing else.

A record keeps digests of what the book was made from, never its text, so two builds can
be compared in words: which puzzles have another grid, which part of the book changed.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..interior.coloring import zlib_implementation
from ..interior.spec import PrintSpecification
from ..models import Project
from .jobs import new_job_id, now

if TYPE_CHECKING:
    from ..interior import InteriorBuild
    from ..qa.report import QualityReport

VERSION = 1
KEPT = 50  # Records of one book; older ones are removed.

# The parts of a book beside its puzzles or drawings, in the order Studio asks for them.
PARTS = {
    "details": "The book details changed.",
    "print": "The page size, paper or margins changed.",
    "pages": "The texts, sections, answer pages or page numbers changed.",
    "design": "The interior design changed.",
    "cover": "The cover changed.",
    "publishing": "The publishing details changed.",
    "tools": "PuzzlePress or a library it uses changed.",
}
INTERIOR = tuple(part for part in PARTS if part not in ("cover", "publishing"))
TOOLS = ("renderer_version", "engine_version", "pdf_library", "fonts", "environment")


@dataclass(frozen=True)
class Piece:
    """One puzzle or drawing: a digest of each thing about it that can change."""

    id: str
    label: str  # Its title, and a puzzle's theme.
    content: str  # A puzzle's words; a drawing's file and adjustments.
    setting: str  # A puzzle's level; a drawing's place on the page.
    draw: str  # What else decides a puzzle's grid.
    printed: str = ""  # The grid or drawing a finished build prints.


@dataclass(frozen=True)
class Source:
    """What a book is made from, as digests. `tools` is known for a finished build only."""

    noun: str  # "puzzle" or "drawing"
    parts: Mapping[str, str]
    pieces: tuple[Piece, ...]


@dataclass(frozen=True)
class Build:
    """One record."""

    id: str
    at: str
    kind: str  # "interior", or "release" for a whole production run
    outcome: str | None  # A release: "ready" or "blocked".
    revision: str
    identity: str
    pdf: str
    pages: int
    profile: str
    trim: str
    errors: int
    warnings: int
    source: Source


def _digest(value: object) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- what a book is made from


def describe(
    project: Project, spec: PrintSpecification, build: InteriorBuild | None = None
) -> Source:
    """The digests of a finished `build`, or of a source that is not built."""
    data: dict[str, Any] = project.to_dict()
    composition = data.get("composition")
    if project.coloring is not None:
        noun, pieces = "drawing", _drawings(data["coloring"])
        dividers = [page for page in data["coloring"]["pages"] if "divider" in page]
        composition = [composition, data["coloring"]["layout"], dividers]
    else:
        noun, pieces = "puzzle", _puzzles(data)
    parts = {
        "details": _digest(data["book"]),
        "print": _digest(
            [spec.trim.name, asdict(spec.margins), spec.paper.value, spec.ink.value, spec.bleed]
        ),
        "pages": _digest(composition),
        "design": _digest(data.get("interior")),
        "cover": _digest(data.get("cover")),
        "publishing": _digest(data.get("publishing")),
    }
    if build is not None:
        # How a PDF is compressed comes with Python and is not part of every identity.
        tools = [*(build.manifest.get(name) for name in TOOLS), zlib_implementation()]
        parts["tools"] = _digest(tools)
        printed = _printed(build)
        pieces = [Piece(**{**asdict(p), "printed": printed.get(p.id, "")}) for p in pieces]
    return Source(noun, parts, tuple(pieces))


def _puzzles(data: dict[str, Any]) -> list[Piece]:
    content = data["word_search"]
    words = {
        bank["id"]: {entry["id"]: entry["display"] for entry in bank["entries"]}
        for bank in content["banks"]
    }
    levels = {level["id"]: level for level in content["profiles"]}
    version = content.get("generation_version")
    kept_out = content["quality"]["prohibited_words"] if version else None
    return [
        Piece(
            puzzle["id"],
            _digest([puzzle["title"], puzzle["theme"]]),
            _digest([words[puzzle["bank"]].get(id_) for id_ in puzzle["target_ids"]]),
            _digest(levels[puzzle["difficulty"]]),
            _digest([data["build"], version, kept_out, puzzle.get("variant")]),
        )
        for puzzle in content["puzzles"]
    ]


def _drawings(content: dict[str, Any]) -> list[Piece]:
    artwork = {art["id"]: art for art in content["artwork"]}
    return [
        Piece(
            page["artwork"],
            _digest(artwork[page["artwork"]].get("title")),
            _digest(
                [artwork[page["artwork"]]["sha256"], artwork[page["artwork"]].get("adjustments")]
            ),
            _digest(page.get("placement")),
            "",
        )
        for page in content["pages"]
        if "artwork" in page
    ]


def _printed(build: InteriorBuild) -> dict[str, str]:
    found = {}
    for page in build.plan.pages:
        if page.puzzle is not None and page.puzzle.digest is not None:
            found[page.puzzle.id] = _digest(page.puzzle.digest)
        elif page.artwork is not None:
            found[page.artwork.id] = _digest(page.artwork.prepared)
    return found


# ---------------------------------------------------------------- what changed


def changes(before: Source, after: Source, within: Sequence[str] = tuple(PARTS)) -> tuple[str, ...]:
    """What is different in `after`, one sentence for each kind of change."""
    noun, total = after.noun, len(after.pieces)
    old = {piece.id: piece for piece in before.pieces}
    new = {piece.id for piece in after.pieces}
    added, content, setting, drawn, label = [], [], [], [], []
    for number, piece in enumerate(after.pieces, start=1):
        was = old.get(piece.id)
        if was is None:
            added.append(number)
            continue
        if was.content != piece.content:
            content.append(number)
        elif was.setting != piece.setting:
            setting.append(number)
        elif _drawn_again(was, piece):
            drawn.append(number)
        if was.label != piece.label:
            label.append(number)
    removed = len(old.keys() - new)
    puzzles = noun == "puzzle"
    said = [
        numbered(noun, added, total, "is", "are", "new"),
        f"{removed} {noun} was removed." if removed == 1 else "",
        f"{removed} {noun}s were removed." if removed > 1 else "",
        numbered(
            noun, content, total, "has", "have", "other words" if puzzles else "another picture"
        ),
        numbered(noun, setting, total, "has", "have", "another level")
        if puzzles
        else numbered(noun, setting, total, "is", "are", "placed differently"),
        numbered(
            noun, drawn, total, "has", "have", "another grid" if puzzles else "another picture"
        ),
        numbered(
            noun,
            label,
            total,
            "has",
            "have",
            "another title or theme" if puzzles else "another title",
        ),
    ]
    if [p.id for p in before.pieces if p.id in new] != [p.id for p in after.pieces if p.id in old]:
        said.append(f"The {noun}s stand in another order.")
    said += [
        sentence
        for part, sentence in PARTS.items()
        if part in within
        and part in before.parts
        and part in after.parts
        and before.parts[part] != after.parts[part]
    ]
    return tuple(sentence for sentence in said if sentence)


def _drawn_again(was: Piece, now: Piece) -> bool:
    if was.printed and now.printed:
        return was.printed != now.printed
    return was.draw != now.draw


def numbered(noun: str, numbers: Sequence[int], total: int, one: str, many: str, rest: str) -> str:
    """ "Puzzles 1 to 3 and 7 are new.", or "" for no numbers."""
    if not numbers:
        return ""
    if len(numbers) == total and total > 1:
        return f"Every {noun} {one} {rest}."
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    names: list[str] = []
    for run in runs:
        names += [f"{run[0]} to {run[-1]}"] if len(run) > 2 else [str(number) for number in run]
    if len(names) > 6:
        return f"{len(numbers)} {noun}s {many} {rest}."
    if len(numbers) == 1:
        return f"{noun.capitalize()} {names[0]} {one} {rest}."
    named = " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)
    return f"{noun.capitalize()}s {named} {many} {rest}."


# ---------------------------------------------------------------- the records


def folder(output: Path) -> Path:
    """Where the records of a book's builds are kept: beside its output folder."""
    return output.parent / f".{output.name}.builds"


def facts(
    project: Project, spec: PrintSpecification, build: InteriorBuild, report: QualityReport
) -> dict[str, object]:
    """What a finished build says of itself: the part of a record without time or origin."""
    source = describe(project, spec, build)
    return {
        "identity": str(build.manifest["interior_identity"]),
        "pdf": hashlib.sha256(build.pdf).hexdigest(),
        "pages": report.page_count,
        "profile": spec.profile_id,
        "trim": spec.trim.name,
        "errors": report.errors,
        "warnings": report.warnings,
        "source": {
            "noun": source.noun,
            "parts": dict(source.parts),
            "pieces": [list(asdict(piece).values()) for piece in source.pieces],
        },
    }


def keep(
    directory: Path,
    kind: str,
    revision: str,
    built: Mapping[str, object],
    outcome: str | None = None,
) -> None:
    """Write one record and remove the oldest beyond KEPT. Raises OSError."""
    if directory.is_symlink():
        raise OSError(f"{directory} is a link; no build is recorded there.")
    directory.mkdir(parents=True, exist_ok=True)
    data = {
        **built,
        "version": VERSION,
        "at": now(),
        "kind": kind,
        "outcome": outcome,
        "revision": revision,
    }
    id_ = new_job_id()
    staged = directory / f".{id_}.tmp"
    try:
        with open(staged, "x", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, sort_keys=True, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, directory / f"{id_}.json")
    finally:
        staged.unlink(missing_ok=True)
    earlier = [path for path in _records(directory) if path.stem != id_]
    for path in earlier[: len(earlier) + 1 - KEPT]:  # Never the one just written.
        with suppress(OSError):  # Someone is reading it; a later build removes it.
            path.unlink(missing_ok=True)


def _records(directory: Path) -> list[Path]:
    """The record files, oldest first: their names start with the time."""
    if directory.is_symlink() or not directory.is_dir():
        return []
    return sorted(p for p in directory.glob("2*Z-*.json") if p.is_file() and not p.is_symlink())


# What json and the fields of a damaged record can raise, however it was damaged.
UNREADABLE = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    ArithmeticError,
    RecursionError,
)


def read(directory: Path) -> tuple[Build, ...]:
    """Every record that can be read, oldest first."""
    found = []
    for path in _records(directory):
        try:
            found.append(_build(path.stem, json.loads(path.read_bytes())))
        except UNREADABLE:
            continue  # Left for a person to look at.
    return tuple(found)


def _build(id_: str, data: dict[str, Any]) -> Build:
    if data["version"] != VERSION:
        raise ValueError("not a record of this version")
    source = data["source"]
    outcome = data["outcome"]
    return Build(
        id_,
        str(data["at"]),
        str(data["kind"]),
        None if outcome is None else str(outcome),
        str(data["revision"]),
        str(data["identity"]),
        str(data["pdf"]),
        int(data["pages"]),
        str(data["profile"]),
        str(data["trim"]),
        int(data["errors"]),
        int(data["warnings"]),
        Source(
            str(source["noun"]),
            {str(part): str(digest) for part, digest in source["parts"].items()},
            tuple(Piece(*map(str, piece)) for piece in source["pieces"]),
        ),
    )
