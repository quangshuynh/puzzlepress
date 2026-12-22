"""The quality report as part of a build: judge the finished PDF, save the report beside it.

The checks live in `qa`, which reads nothing but the PDF and the source. This module
connects them to the builds: it compares with a second build, writes the report through the
interior's writer and sorts what it found for a production run.
"""

from pathlib import Path

from ..interior.build import QUALITY_PAGE_NAME, write_quality_report
from ..interior.spec import PrintSpecification
from ..models import Project
from ..qa.book import inspect_book
from ..qa.model import Finding, Outcome, Severity
from ..qa.report import QualityReport, report_json, report_markdown
from ..qa.reproduce import built_again

MOST_LISTED = 5  # Problems of one check repeated in the production findings.


def check_interior(
    project: Project,
    source_path: Path,
    pdf: bytes,
    spec: PrintSpecification,
    identity: str | None,
    reproduce: bool,
) -> QualityReport:
    """Judge `pdf`. `reproduce` also builds the saved source again and compares the files.

    `identity` is the interior identity recorded with the PDF.
    """

    def again() -> Finding:
        return built_again(source_path, spec.profile_id, pdf, identity)

    return inspect_book(project, pdf, spec, again if reproduce else None)


def write_report(report: QualityReport, directory: Path, source_directory: Path) -> Path:
    """Save the report beside the interior it judged; returns the page to read."""
    return write_quality_report(
        report_json(report), report_markdown(report), report.book_id, directory, source_directory
    )


def findings(report: QualityReport, severity: Severity) -> list[tuple[str, str]]:
    """(check, message) for each problem; long lists end with a count."""
    found: list[tuple[str, str]] = []
    for check in report.checks:
        if check.outcome is Outcome.NOT_EVALUATED and severity is Severity.ERROR:
            found.append((check.id, f"Not evaluated: {check.summary}"))
        messages = [
            problem.message + (f" (PDF page {problem.page})" if problem.page is not None else "")
            for problem in check.problems
            if problem.severity is severity
        ]
        found += [(check.id, message) for message in messages[:MOST_LISTED]]
        if len(messages) > MOST_LISTED:
            more = len(messages) - MOST_LISTED
            found.append(
                (check.id, f"{check.title}: {more} more, all listed in {QUALITY_PAGE_NAME}.")
            )
    return found


def verified(report: QualityReport) -> str:
    """What a report without errors has established."""
    puzzles = (
        "every puzzle solved from its printed letters, every answer matching its puzzle, "
        if report.puzzles
        else ""
    )
    return (
        "Printed pages, read and rendered by a second PDF reader: every page of the source in "
        f"its place, {puzzles}page references, text inside the margins and nothing covered or "
        "cut off. The book was built twice with the same result."
    )
