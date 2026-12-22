"""Check a finished interior against its source, page by page."""

import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from ..identity import build_identity
from ..interior.spec import PrintSpecification
from ..models import Project
from . import file_checks, page_checks, print_checks, promise_checks, puzzle_checks, unfinished
from .evidence import Evidence, PuzzlePages, gather
from .model import Area, Check, Finding, Problem
from .pages import PageReading
from .reader import UnreadablePdf
from .report import PageEntry, PuzzleEntry, QualityReport


@dataclass(frozen=True)
class Rule:
    id: str
    area: Area
    title: str
    judge: Callable[[Evidence], Finding]


RULES = (
    Rule("print_file", Area.FILE, "Printable file", file_checks.print_file),
    Rule("page_size", Area.FILE, "Page size", file_checks.page_size),
    Rule("page_count", Area.FILE, "Page count", file_checks.page_count),
    Rule("fonts", Area.FILE, "Fonts", file_checks.fonts),
    Rule("black_ink", Area.FILE, "Black ink only", file_checks.black_ink),
    Rule("page_order", Area.PAGES, "Page order", page_checks.page_order),
    Rule("blank_pages", Area.PAGES, "Blank pages", page_checks.blank_pages),
    Rule("page_numbers", Area.PAGES, "Page numbers", page_checks.page_numbers),
    Rule("references", Area.PAGES, "Page references", page_checks.references),
    Rule("printed_text", Area.PAGES, "Printed text", page_checks.printed_text),
    Rule("unfinished_text", Area.PAGES, "Finished text", unfinished.unfinished_text),
    Rule("promises", Area.PAGES, "Promises in the text", promise_checks.promises),
    Rule("puzzle_count", Area.PUZZLES, "Puzzles and answers", puzzle_checks.puzzle_count),
    Rule("word_lists", Area.PUZZLES, "Word lists", puzzle_checks.word_lists),
    Rule("letter_grids", Area.PUZZLES, "Letter grids", puzzle_checks.letter_grids),
    Rule("solvable", Area.PUZZLES, "Every word can be found", puzzle_checks.solvable),
    Rule("one_solution", Area.PUZZLES, "One place for each word", puzzle_checks.one_solution),
    Rule("answers", Area.PUZZLES, "Answers", puzzle_checks.answers),
    Rule("word_choice", Area.PUZZLES, "Clear word lists", puzzle_checks.word_choice),
    Rule("kept_out_words", Area.PUZZLES, "Unwanted words", puzzle_checks.kept_out_words),
    Rule("duplicate_puzzles", Area.PUZZLES, "Repeated puzzles", puzzle_checks.duplicate_puzzles),
    Rule("word_reuse", Area.PUZZLES, "Repeated words", puzzle_checks.word_reuse),
    Rule("difficulty", Area.PUZZLES, "Difficulty", puzzle_checks.difficulty),
    Rule("margins", Area.PRINT, "Margins", print_checks.margins),
    Rule("everything_shows", Area.PRINT, "Everything shows", print_checks.everything_shows),
    Rule("overlaps", Area.PRINT, "Overlaps", print_checks.overlaps),
    Rule("text_size", Area.PRINT, "Type size", print_checks.text_size),
    Rule("line_weight", Area.PRINT, "Line weight", print_checks.line_weight),
    Rule("shading", Area.PRINT, "Shading", print_checks.shading),
    Rule("pictures", Area.PRINT, "Picture resolution", print_checks.pictures),
)


NOT_REBUILT = Finding.not_evaluated(
    "Not checked here. `puzzlepress book produce` always builds the book twice and compares "
    "the files; `book build` and `book quality` do it with --reproduce."
)


def inspect_book(
    project: Project,
    pdf: bytes,
    spec: PrintSpecification,
    rebuild: Callable[[], Finding] | None = None,
) -> QualityReport:
    """Judge a finished PDF. It is read with PDFium and rendered; nothing is written.

    `rebuild` builds the source again and compares the files (`qa.reproduce`). It runs
    while the pages are inspected.
    """
    with ThreadPoolExecutor(max_workers=1) as pool:
        again = pool.submit(rebuild) if rebuild is not None else None
        report = _inspect(project, pdf, spec)
        finding = again.result() if again is not None else NOT_REBUILT
    twice = Check.of("reproducible", Area.FILE, "Same source, same file", finding)
    files = sum(check.area is Area.FILE for check in report.checks)
    return replace(report, checks=(*report.checks[:files], twice, *report.checks[files:]))


def _inspect(project: Project, pdf: bytes, spec: PrintSpecification) -> QualityReport:
    report = QualityReport(
        project.book.title,
        project.book.id,
        build_identity(project),
        spec.profile_id,
        spec.trim.name,
        hashlib.sha256(pdf).hexdigest(),
        0,
        (),
    )
    try:
        evidence = gather(project, pdf, spec)
    except UnreadablePdf as error:
        broken = Problem(f"A second PDF reader cannot open the file: {error}", file_checks.REBUILD)
        unread = Finding.not_evaluated("The file could not be read.")
        failed = Finding("The file could not be read.", [broken])
        return replace(
            report,
            checks=tuple(
                Check.of(
                    rule.id, rule.area, rule.title, failed if rule.id == "print_file" else unread
                )
                for rule in _rules(project)
            ),
        )
    return replace(
        report,
        page_count=len(evidence.pages),
        checks=tuple(
            Check.of(rule.id, rule.area, rule.title, rule.judge(evidence))
            for rule in _rules(project)
        ),
        pages=tuple(_page_entry(evidence, page) for page in evidence.pages),
        puzzles=tuple(_puzzle_entry(evidence, item) for item in evidence.puzzles),
    )


def _rules(project: Project) -> list[Rule]:
    """The checks of this kind of book. A coloring book's report never speaks of puzzles."""
    return [rule for rule in RULES if rule.area is not Area.PUZZLES or project.word_search]


def _page_entry(e: Evidence, page: PageReading) -> PageEntry:
    number = page.printed.number
    holds = "not recognised"
    if page.expected is not None:
        reason = f", {page.expected.reason}" if page.expected.reason else ""
        holds = page.expected.name + reason
    return PageEntry(
        number,
        "right" if e.is_right_hand(number) else "left",
        page.number.text if page.number is not None else "",
        holds[:1].upper() + holds[1:],
    )


def _puzzle_entry(e: Evidence, item: PuzzlePages) -> PuzzleEntry:
    puzzle, page, answer = item.puzzle, item.page, item.answer_page
    return PuzzleEntry(
        puzzle.ordinal,
        puzzle.id,
        puzzle.title,
        puzzle.theme,
        puzzle.level,
        f"{puzzle.columns} x {puzzle.rows}",
        len(puzzle.words),
        page.printed.number if page else None,
        e.number_on(page) if page else "",
        answer.printed.number if answer else None,
        e.number_on(answer) if answer else "",
        tuple(
            puzzle_checks.DIRECTIONS[step]
            for step in puzzle_checks.ordered(set(puzzle_checks.answer_steps(item)))
        ),
    )
