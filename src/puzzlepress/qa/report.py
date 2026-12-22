"""A quality report as data for programs and as a page for people.

Both are deterministic: no times, no folders. The data names the exact file it judged,
so a report beside a newer PDF can be told apart from a current one.
"""

import json
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .model import Area, Check, Outcome, Problem, Severity, counted

KIND = "puzzlepress-quality-report"
VERSION = 1
MOST_IN_DATA = 100  # Problems listed for one check; the rest are counted.
MOST_ON_PAGE = 20

AREAS = {
    Area.FILE: "File",
    Area.PAGES: "Pages",
    Area.PUZZLES: "Puzzles",
    Area.PRINT: "Print",
}
RESULTS = {
    Outcome.PASSED: "passed",
    Outcome.WARNING: "take a look",
    Outcome.FAILED: "**failed**",
    Outcome.NOT_EVALUATED: "not run",
    Outcome.NOT_APPLICABLE: "does not apply",
}


class Verdict(StrEnum):
    PASSED = "passed"
    WARNINGS = "passed_with_warnings"
    FAILED = "failed"


@dataclass(frozen=True)
class PageEntry:
    """One page of the PDF and what was recognised on it."""

    number: int  # In the PDF, from 1.
    side: str
    label: str  # The page number it prints; empty when it prints none.
    holds: str


@dataclass(frozen=True)
class PuzzleEntry:
    """One puzzle as printed. Pages are None where the book lacks them."""

    ordinal: int
    id: str
    title: str
    theme: str
    level: str
    grid: str
    words: int
    page: int | None
    page_label: str
    answer_page: int | None
    answer_label: str
    directions: tuple[str, ...]  # Those its words run in.


@dataclass(frozen=True)
class QualityReport:
    title: str
    book_id: str
    build_identity: str
    profile: str
    trim: str
    sha256: str
    page_count: int
    checks: tuple[Check, ...]
    pages: tuple[PageEntry, ...] = ()
    puzzles: tuple[PuzzleEntry, ...] = ()

    def check(self, id_: str) -> Check:
        return next(check for check in self.checks if check.id == id_)

    @property
    def verdict(self) -> Verdict:
        outcomes = {check.outcome for check in self.checks}
        if Outcome.FAILED in outcomes:
            return Verdict.FAILED
        return Verdict.WARNINGS if Outcome.WARNING in outcomes else Verdict.PASSED

    @property
    def complete(self) -> bool:
        """Whether every check that applies to this book was carried out."""
        return all(check.outcome is not Outcome.NOT_EVALUATED for check in self.checks)

    @property
    def errors(self) -> int:
        return self._count(Severity.ERROR)

    @property
    def warnings(self) -> int:
        return self._count(Severity.WARNING)

    def _count(self, severity: Severity) -> int:
        return sum(p.severity is severity for check in self.checks for p in check.problems)


def report_data(report: QualityReport) -> dict[str, object]:
    outcomes = Counter(check.outcome for check in report.checks)
    return {
        "kind": KIND,
        "version": VERSION,
        "verdict": report.verdict.value,
        "complete": report.complete,
        "errors": report.errors,
        "warnings": report.warnings,
        "counts": {outcome.value: outcomes[outcome] for outcome in Outcome},
        "source": {
            "book_id": report.book_id,
            "build_identity": report.build_identity,
            "profile": report.profile,
        },
        "pdf": {"sha256": report.sha256, "pages": report.page_count, "trim": report.trim},
        "checks": [_check_data(check) for check in report.checks],
        "pages": [
            {"page": p.number, "side": p.side, "label": p.label, "holds": p.holds}
            for p in report.pages
        ],
        "puzzles": [
            {
                "ordinal": p.ordinal,
                "id": p.id,
                "title": p.title,
                "theme": p.theme,
                "level": p.level,
                "grid": p.grid,
                "words": p.words,
                "directions": list(p.directions),
                "page": p.page,
                "page_label": p.page_label,
                "answer_page": p.answer_page,
                "answer_label": p.answer_label,
            }
            for p in report.puzzles
        ],
    }


def _check_data(check: Check) -> dict[str, object]:
    return {
        "id": check.id,
        "area": check.area.value,
        "title": check.title,
        "outcome": check.outcome.value,
        "summary": check.summary,
        "problems": [
            {
                "severity": problem.severity.value,
                "message": problem.message,
                "remedy": problem.remedy,
                "page": problem.page,
                "puzzle": problem.puzzle,
            }
            for problem in check.problems[:MOST_IN_DATA]
        ],
        "omitted": max(0, len(check.problems) - MOST_IN_DATA),
    }


def report_json(report: QualityReport) -> bytes:
    text = json.dumps(
        report_data(report), sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False
    )
    return f"{text}\n".encode("ascii")


def saved_report(data: bytes) -> dict[str, Any] | None:
    """The data of a saved report, or None when it is not one this version writes."""
    try:
        report = json.loads(data)
        known = report["kind"] == KIND and report["version"] == VERSION
        named = report["pdf"]["sha256"] and report["source"]["build_identity"]
    except (ValueError, KeyError, TypeError):
        return None
    return report if known and named else None


# ---------------------------------------------------------------- the page for people


def headline(report: QualityReport) -> str:
    """The verdict in one sentence."""
    found = [counted(report.errors, "error")] if report.errors else []
    found += [counted(report.warnings, "warning")] if report.warnings else []
    if report.verdict is Verdict.FAILED:
        return f"Not ready to print: {' and '.join(found)}."
    if report.verdict is Verdict.WARNINGS:
        return f"No errors; {found[0]} to look at."
    return "No problems found."


def report_markdown(report: QualityReport) -> bytes:
    return ("\n".join(_lines(report)) + "\n").encode("utf-8")


def _lines(report: QualityReport) -> Iterator[str]:
    yield f"# Quality report: {report.title}"
    yield ""
    skipped = [check for check in report.checks if check.outcome is Outcome.NOT_EVALUATED]
    were = "check was" if len(skipped) == 1 else "checks were"
    yield f"**{headline(report)}**" + (f" {len(skipped)} {were} not run." if skipped else "")
    yield ""
    yield (
        "The finished PDF was opened with a second PDF reader, rendered page by page and "
        "held against the book's source. PuzzlePress checks what it can measure; it does "
        "not proofread, and Amazon KDP decides acceptance."
    )
    yield ""
    if report.page_count:
        trim = report.trim.replace("x", " x ")
        yield f"- File: {counted(report.page_count, 'page')}, {trim} in"
    yield f"- SHA-256: `{report.sha256}`"
    yield f"- Print profile: `{report.profile}`"
    yield f"- Source: `{report.build_identity}`"
    found = [check for check in report.checks if check.problems]
    if found:
        yield from ("", "## Needs attention")
        for check in sorted(found, key=lambda check: check.outcome is not Outcome.FAILED):
            yield from ("", f"### {check.title}: {check.summary.rstrip('.')}", "")
            yield from (_problem(problem) for problem in check.problems[:MOST_ON_PAGE])
            if len(check.problems) > MOST_ON_PAGE:
                yield f"- … and {len(check.problems) - MOST_ON_PAGE} more."
    yield from ("", "## Every check", "")
    yield from _table(
        ("Check", "Result", "Found"),
        [(check.title, RESULTS[check.outcome], check.summary) for check in report.checks],
    )
    if report.puzzles:
        yield from ("", "## Puzzles", "")
        yield from _table(
            ("No.", "Title", "Theme", "Level", "Grid", "Words", "Directions", "Page", "Answer"),
            [
                (
                    str(p.ordinal),
                    p.title,
                    p.theme,
                    p.level,
                    p.grid,
                    str(p.words),
                    str(len(p.directions)),
                    p.page_label or "missing",
                    p.answer_label or "none",
                )
                for p in report.puzzles
            ],
        )
    if report.pages:
        yield from ("", "## Pages", "")
        yield from _table(
            ("PDF page", "Side", "Printed number", "Holds"),
            [(str(p.number), p.side, p.label, p.holds) for p in report.pages],
        )


def _problem(problem: Problem) -> str:
    where = f", PDF page {problem.page}" if problem.page is not None else ""
    if problem.severity is Severity.ERROR:
        return f"- **Error{where}:** {problem.message} *{problem.remedy}*"
    return f"- Warning{where}: {problem.message} *{problem.remedy}*"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> Iterator[str]:
    yield f"| {' | '.join(head)} |"
    yield f"|{'---|' * len(head)}"
    for row in rows:
        yield f"| {' | '.join(cell.replace('|', chr(92) + '|') for cell in row)} |"
