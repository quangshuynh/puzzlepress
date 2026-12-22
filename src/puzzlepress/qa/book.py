"""Check a finished interior against its source, page by page."""

from collections.abc import Callable
from dataclasses import dataclass

from ..interior.spec import PrintSpecification
from ..models import Project
from . import file_checks, page_checks, print_checks, promise_checks, puzzle_checks
from .evidence import Evidence, gather
from .model import Area, Check, Finding, Outcome, Problem
from .reader import UnreadablePdf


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


@dataclass(frozen=True)
class QualityReport:
    checks: tuple[Check, ...]

    def check(self, id_: str) -> Check:
        return next(check for check in self.checks if check.id == id_)


def inspect_book(project: Project, pdf: bytes, spec: PrintSpecification) -> QualityReport:
    """Judge a finished PDF. The PDF is read with PDFium and rendered; nothing is written."""
    try:
        evidence = gather(project, pdf, spec)
    except UnreadablePdf as error:
        broken = Problem(f"A second PDF reader cannot open the file: {error}", file_checks.REBUILD)
        unread = Finding.not_evaluated("The file could not be read.")
        return QualityReport(
            tuple(
                Check.of(
                    rule.id,
                    rule.area,
                    rule.title,
                    Finding("The file could not be read.", [broken])
                    if rule.id == "print_file"
                    else unread,
                )
                for rule in RULES
            )
        )
    return QualityReport(
        tuple(Check.of(rule.id, rule.area, rule.title, rule.judge(evidence)) for rule in RULES)
    )


__all__ = ["Outcome", "QualityReport", "inspect_book"]
