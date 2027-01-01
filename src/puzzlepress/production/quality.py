"""The quality report as part of a build: judge the finished PDF, save the report beside it.

The checks live in `qa`, which reads nothing but the PDF and the source. This module
connects them to the builds: it compares with a second build, writes the report through the
interior's writer, sorts what it found for a production run and holds back the package of a
book with an error on its pages.
"""

import hashlib
from pathlib import Path
from typing import Any

from ..identity import build_identity
from ..interior.build import QUALITY_DATA_NAME, QUALITY_PAGE_NAME, write_quality_report
from ..interior.spec import PrintSpecification, book_spec
from ..models import Project
from ..preflight.context import built_profile
from ..publishing import (
    PackageError,
    PublishingPackage,
    PublishingReadinessReport,
    assemble_package,
)
from ..qa.book import inspect_book
from ..qa.model import Finding, Outcome, Severity, counted
from ..qa.report import QualityReport, report_json, report_markdown, saved_report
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


def saved_quality(
    project: Project, pdf: bytes | None, directory: Path
) -> tuple[str, dict[str, Any] | None]:
    """The report saved in `directory` and whether it is about `pdf` built from this source.

    "missing", "stale" or "current". It tells what an earlier check found, never a verdict to
    act on: whatever writes a release or a package judges the pages again.
    """
    path = directory / QUALITY_DATA_NAME
    try:
        data = path.read_bytes() if path.is_file() and not path.is_symlink() else None
    except OSError:
        data = None
    report = saved_report(data) if data is not None else None
    if report is None:
        return "missing", None
    current = (
        pdf is not None
        and report["pdf"]["sha256"] == hashlib.sha256(pdf).hexdigest()
        and report["source"]["build_identity"] == build_identity(project)
    )
    return ("current" if current else "stale"), report


def checked_package(report: PublishingReadinessReport, source_path: Path) -> PublishingPackage:
    """The package of a ready book whose printed pages hold no error. Raises PackageError.

    Readiness covers the book's details and the KDP rules; this covers what a reader sees,
    measured now on the very bytes being packaged. It does not build the book a second time.
    """
    package = assemble_package(report)
    interior = report.interior_bytes()
    assert interior is not None  # assemble_package refuses a report without them.
    pdf, manifest = interior
    spec = book_spec(report.project.printing, built_profile(manifest))
    judged = check_interior(report.project, source_path, pdf, spec, None, reproduce=False)
    problems = tuple(m for _, m in findings(judged, Severity.ERROR, without=("reproducible",)))
    if problems:
        message = (
            f"The page check found {counted(judged.errors, 'error')} in the printed pages."
            if judged.errors
            else "The page check could not be completed."
        )
        raise PackageError("page_errors", message, problems)
    return package


def findings(
    report: QualityReport, severity: Severity, without: tuple[str, ...] = ()
) -> list[tuple[str, str]]:
    """(check, message) for each problem; `without` names checks to leave out.

    Long lists end with a count."""
    found: list[tuple[str, str]] = []
    for check in report.checks:
        if check.id in without:
            continue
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
