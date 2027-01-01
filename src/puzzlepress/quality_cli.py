"""Terminal adapter for the quality report of a built interior."""

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .project import load_project

if TYPE_CHECKING:
    from .qa.report import QualityReport

MOST_SHOWN = 10


def add_quality_action(actions: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    quality = actions.add_parser(
        "quality",
        help="Check a built interior page by page with a second PDF reader",
        description="Reads interior.pdf with a second PDF reader, renders every page, solves "
        "every puzzle from the printed letters and compares the book with its source. Writes "
        "quality-report.json and quality-report.md beside the interior. The exit code is 1 when "
        "the report has errors.",
    )
    quality.add_argument("project", help="YAML file or directory containing book.yaml")
    quality.add_argument(
        "--output",
        metavar="DIR",
        help="Interior directory (default: the project's output.directory)",
    )
    add_reproduce_option(quality)
    quality.add_argument("--json", action="store_true", help="Print the report data as JSON")
    quality.add_argument(
        "--no-write", action="store_true", help="Do not write the report beside the interior"
    )


def add_reproduce_option(parser: "argparse._ActionsContainer") -> None:
    parser.add_argument(
        "--reproduce",
        action="store_true",
        help="Also build the book again in a new process and compare the files",
    )


def print_problems(report: "QualityReport") -> None:
    """The errors, for a person at a terminal; the report lists everything."""
    from .qa.model import Severity

    errors = [
        (check.title, problem)
        for check in report.checks
        for problem in check.problems
        if problem.severity is Severity.ERROR
    ]
    for title, problem in errors[:MOST_SHOWN]:
        where = f"PDF page {problem.page}: " if problem.page is not None else ""
        print(f"  {title}: {where}{problem.message}", file=sys.stderr)
    if len(errors) > MOST_SHOWN:
        print(f"  … and {len(errors) - MOST_SHOWN} more errors", file=sys.stderr)


def run_quality(args: argparse.Namespace) -> int:
    """Exit 0 when the report has no errors and, with --reproduce, no check is open."""
    from .interior import InteriorError
    from .interior.build import check_output_directory
    from .interior.spec import book_spec
    from .preflight import read_interior_artifacts
    from .preflight.context import built_profile, parse_manifest
    from .production.quality import check_interior, write_report
    from .qa.model import Outcome
    from .qa.report import headline, report_json

    loaded = load_project(args.project)
    source = loaded.source_path.parent
    if loaded.project.composition is None:
        print(
            "The book has no pages yet: add a composition to book.yaml, or plan them on "
            "Studio's Pages page.",
            file=sys.stderr,
        )
        return 1
    try:
        directory = check_output_directory(
            Path(args.output) if args.output else loaded.output_directory, source
        )
    except InteriorError as error:
        for issue in error.issues:
            print(f"Quality check failed: {issue.message}", file=sys.stderr)
        return 1
    artifacts = read_interior_artifacts(directory)
    if artifacts.pdf is None:
        print(
            f"interior.pdf is missing or unreadable in {directory}. "
            "Build it first with puzzlepress book build.",
            file=sys.stderr,
        )
        return 1
    manifest = parse_manifest(artifacts.manifest)[0] if artifacts.manifest else None
    spec = book_spec(loaded.project.printing, built_profile(artifacts.manifest))
    identity = manifest["interior_identity"] if manifest else None
    report = check_interior(
        loaded.project,
        loaded.source_path,
        artifacts.pdf,
        spec,
        identity if isinstance(identity, str) else None,
        args.reproduce,
    )
    written: Path | None = None
    write_failed = False
    if not args.no_write:
        try:
            written = write_report(report, directory, source)
        except InteriorError as error:
            write_failed = True
            print(f"Quality report not written: {error.issues[0].message}", file=sys.stderr)
    if args.json:
        sys.stdout.flush()
        binary = getattr(sys.stdout, "buffer", None)
        if binary is None:
            sys.stdout.write(report_json(report).decode("ascii"))
        else:
            binary.write(report_json(report))
            binary.flush()
    else:
        print(f"Quality: {headline(report.errors, report.warnings)}")
        for check in report.checks:
            if check.outcome in (Outcome.PASSED, Outcome.NOT_APPLICABLE):
                continue
            print(f"  {check.title}: {check.summary}")
            for problem in check.problems[:MOST_SHOWN]:
                where = f"PDF page {problem.page}: " if problem.page is not None else ""
                print(f"    {where}{problem.message}")
            if len(check.problems) > MOST_SHOWN:
                print(f"    … and {len(check.problems) - MOST_SHOWN} more")
        if written:
            print(f"Report: {written}")
    unfinished = args.reproduce and not report.complete
    return 1 if report.errors or write_failed or unfinished else 0
