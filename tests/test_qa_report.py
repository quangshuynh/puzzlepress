"""The quality report: what each outcome says, how the whole is judged, what it prints."""

import json
from dataclasses import replace

import pytest
from qa_helpers import PAGES, quality, small_book, small_interior

from puzzlepress.identity import build_identity
from puzzlepress.qa.model import Area, Check, Finding, Outcome, Problem, Severity
from puzzlepress.qa.report import Verdict, report_json, report_markdown


def check(*problems, outcome=None, summary="All is well."):
    return Check.of("id", Area.FILE, "Title", Finding(summary, problems, outcome))


ERROR = Problem("Broken.", "Mend it.")
WARNING = Problem("Odd.", "Look at it.", Severity.WARNING)


@pytest.fixture(scope="module")
def report():
    return quality(small_interior())


def test_a_check_is_as_bad_as_its_worst_problem():
    assert check().outcome is Outcome.PASSED
    assert check(WARNING).outcome is Outcome.WARNING
    assert check(WARNING, ERROR).outcome is Outcome.FAILED


def test_a_check_with_problems_never_says_that_all_is_well():
    assert check().summary == "All is well."
    assert check(WARNING).summary == "1 warning."
    assert check(WARNING, ERROR, ERROR).summary == "2 errors and 1 warning."


def test_a_check_that_judged_nothing_never_passes():
    finding = Finding.not_evaluated("No page could be read.")
    judged = Check.of("id", Area.FILE, "Title", finding)
    assert judged.outcome is Outcome.NOT_EVALUATED
    assert judged.summary == "No page could be read."


def judged(report, *checks):
    return replace(report, checks=checks)


def test_the_verdict_is_that_of_the_worst_check(report):
    assert judged(report, check()).verdict is Verdict.PASSED
    assert judged(report, check(), check(WARNING)).verdict is Verdict.WARNINGS
    assert judged(report, check(WARNING), check(ERROR)).verdict is Verdict.FAILED


def test_a_check_that_did_not_run_leaves_the_report_incomplete(report):
    skipped = Check.of("id", Area.FILE, "Title", Finding.not_evaluated("Not run."))
    elsewhere = Check.of("id", Area.FILE, "Title", Finding.not_applicable("No puzzles."))
    assert judged(report, check(), elsewhere).complete
    assert not judged(report, check(), skipped).complete


def test_the_page_map_names_what_every_page_holds(report):
    assert len(report.pages) == PAGES
    assert [(p.number, p.side, p.label, p.holds) for p in report.pages[:6]] == [
        (1, "right", "", "The title page"),
        (2, "left", "", "The copyright page"),
        (3, "right", "", "“How to Play”"),
        (4, "left", "", "A blank page, so that the puzzles start on a right-hand page"),
        (5, "right", "", "The “The Shore” divider"),
        (6, "left", "6", "Puzzle 1, “Puzzle 1”"),
    ]


def test_the_puzzle_table_shows_what_each_puzzle_prints(report):
    first = report.puzzles[0]
    assert (first.ordinal, first.level, first.grid, first.words) == (1, "gentle", "10 x 8", 3)
    assert (first.page, first.page_label) == (6, "6")
    assert (first.answer_page, first.answer_label) == (11, "11")
    assert set(first.directions) <= {"right", "down"}


def test_the_data_is_canonical_and_says_which_file_it_judged(report):
    data = report_json(report)
    parsed = json.loads(data)
    assert data == report_json(quality(small_interior()))
    assert data.endswith(b"}\n") and data.isascii()
    assert parsed["kind"] == "puzzlepress-quality-report" and parsed["version"] == 1
    assert parsed["pdf"]["pages"] == PAGES and len(parsed["pdf"]["sha256"]) == 64
    assert parsed["source"] == {
        "book_id": small_book().book.id,
        "build_identity": build_identity(small_book()),
        "profile": "paperback-8.5x11",
    }
    assert parsed["verdict"] == "passed_with_warnings"
    assert parsed["counts"]["failed"] == 0
    assert sum(parsed["counts"].values()) == len(parsed["checks"])


def test_a_long_list_of_problems_is_cut_and_counted(report):
    many = check(*(replace(WARNING, page=n) for n in range(1, 151)))
    entry = json.loads(report_json(judged(report, many)))["checks"][0]
    assert len(entry["problems"]) == 100 and entry["omitted"] == 50
    assert "130 more" in report_markdown(judged(report, many)).decode()


def test_the_page_to_read_leads_with_what_needs_attention(report):
    bad = judged(
        report,
        check(),
        check(
            replace(ERROR, page=7, puzzle="tidal-2"),
            replace(WARNING, message="A | bar."),
        ),
        Check.of("again", Area.FILE, "Same file twice", Finding.not_evaluated("Not run.")),
    )
    text = report_markdown(bad).decode()
    lines = text.splitlines()
    assert lines[0] == f"# Quality report: {small_book().book.title}"
    assert lines[2] == "**Not ready to print: 1 error and 1 warning.** 1 check was not run."
    assert "- **Error, PDF page 7:** Broken. *Mend it.*" in lines
    assert "- Warning: A | bar. *Look at it.*" in lines
    assert "| Same file twice | not run | Not run. |" in lines
    assert text.index("Broken.") < text.index("## Every check") < text.index("## Pages")


def test_the_page_to_read_says_when_all_is_well(report):
    text = report_markdown(judged(report, check())).decode()
    assert "**No problems found.**" in text
    assert "## Needs attention" not in text


def test_an_unreadable_file_gets_a_failed_report():
    report = quality(b"not a PDF")
    assert report.verdict is Verdict.FAILED and not report.complete
    assert report.pages == report.puzzles == ()
    assert "cannot open the file" in report_markdown(report).decode()
