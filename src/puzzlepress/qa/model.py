"""The vocabulary of a quality report: what was checked, what was found, what to do."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class Area(StrEnum):
    FILE = "file"
    PAGES = "pages"
    PUZZLES = "puzzles"
    PRINT = "print"


class Severity(StrEnum):
    ERROR = "error"  # The book is wrong or cannot be printed as it is.
    WARNING = "warning"  # The book prints as written; the author should take a look.


class Outcome(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    NOT_EVALUATED = "not_evaluated"  # It could not be judged; it never counts as passed.
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class Problem:
    message: str
    remedy: str
    severity: Severity = Severity.ERROR
    page: int | None = None  # A page of the PDF, from 1; None for the whole book.
    puzzle: str | None = None  # A puzzle ID.


@dataclass(frozen=True)
class Finding:
    """What one check found out. `summary` says what is right when there are no problems."""

    summary: str
    problems: Sequence[Problem] = ()
    outcome: Outcome | None = None  # Set only when nothing was judged.

    @staticmethod
    def not_applicable(reason: str) -> "Finding":
        return Finding(reason, outcome=Outcome.NOT_APPLICABLE)

    @staticmethod
    def not_evaluated(reason: str) -> "Finding":
        return Finding(reason, outcome=Outcome.NOT_EVALUATED)


@dataclass(frozen=True)
class Check:
    id: str
    area: Area
    title: str
    outcome: Outcome
    summary: str
    problems: tuple[Problem, ...] = ()

    @staticmethod
    def of(id_: str, area: Area, title: str, finding: Finding) -> "Check":
        problems = tuple(finding.problems)
        if finding.outcome is not None or not problems:
            outcome = finding.outcome or Outcome.PASSED
            return Check(id_, area, title, outcome, finding.summary, problems)
        errors = sum(problem.severity is Severity.ERROR for problem in problems)
        warnings = len(problems) - errors
        found = [counted(errors, "error")] if errors else []
        found += [counted(warnings, "warning")] if warnings else []
        outcome = Outcome.FAILED if errors else Outcome.WARNING
        return Check(id_, area, title, outcome, f"{' and '.join(found)}.", problems)


def counted(number: int, noun: str, plural: str = "") -> str:
    """ "1 page", "2 pages"."""
    return f"{number:,} {noun if number == 1 else plural or noun + 's'}"
