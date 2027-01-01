"""Quality checks of the file and its pages, each against one deliberate defect."""

import io
from dataclasses import replace
from types import SimpleNamespace

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import RectangleObject
from qa_helpers import (
    PAGES,
    changed,
    interior,
    overprinted,
    problems,
    quality,
    rearranged,
    redrawn,
    small_book,
    small_interior,
    text,
)

from puzzlepress.interior import print_profile
from puzzlepress.qa.file_checks import font_problems, page_count
from puzzlepress.qa.model import Outcome, Severity
from puzzlepress.qa.reader import Font


def outcomes(report):
    return {check.id: check.outcome for check in report.checks}


def failed(report):
    return {id_ for id_, outcome in outcomes(report).items() if outcome is Outcome.FAILED}


def edited(pdf, edit):
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    edit(writer)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_a_finished_book_fails_nothing():
    report = quality(small_interior())
    warned = {id_ for id_, outcome in outcomes(report).items() if outcome is Outcome.WARNING}
    assert failed(report) == set()
    # Thirteen pages are fewer than a paperback needs, four puzzles share a bank of six
    # words, and the book screens for nothing. Nothing else is worth a word.
    assert warned == {"page_count", "word_reuse", "kept_out_words"}


def test_a_file_that_is_no_pdf_fails_and_nothing_else_is_judged():
    report = quality(b"%PDF-1.7 truncated")
    assert outcomes(report).pop("print_file") is Outcome.FAILED
    others = {o for id_, o in outcomes(report).items() if id_ != "print_file"}
    assert others == {Outcome.NOT_EVALUATED}


# ---------------------------------------------------------------- the file


def test_the_wrong_trim_size_is_said_once_with_both_sizes():
    report = quality(small_interior(), profile="paperback-6x9")
    ((page, message),) = problems(report, "page_size")
    assert page is None
    assert message == "Every page is 8.5 x 11 in, but this book is set to print at 6 x 9 in."
    assert "Settings page, or print.profile in book.yaml" in (
        report.check("page_size").problems[0].remedy
    )


def test_the_wrong_page_size_is_the_only_error():
    report = quality(small_interior(), profile="paperback-6x9")
    assert failed(report) == {"page_size"}
    margins = report.check("margins")
    assert margins.outcome is Outcome.NOT_EVALUATED
    assert margins.summary == (
        "Every page has another size than this book, so nobody can say where it will be cut."
    )


def test_one_odd_page_is_named():
    def shrink(writer):
        page = writer.pages[4]
        page.mediabox.upper_right = (500, 792)
        page.trimbox = page.cropbox = page.mediabox

    report = quality(edited(small_interior(), shrink))
    ((page, message),) = problems(report, "page_size")
    assert page == 5 and message == "This page is 6.94 x 11 in instead of 8.5 x 11 in."
    # The other pages are still measured, and the check says that this one was not.
    margins = report.check("margins")
    assert margins.outcome is Outcome.PASSED
    assert margins.summary.endswith("Not measured: PDF page 5, which has another size.")


def test_a_turned_page_is_named():
    report = quality(edited(small_interior(), lambda writer: writer.pages[5].rotate(90)))
    assert (6, "This page is turned by 90 degrees.") in problems(report, "page_size")


def test_a_short_book_is_a_warning_not_a_failure():
    check = quality(small_interior()).check("page_count")
    assert check.outcome is Outcome.WARNING
    assert "24" in check.problems[0].message


def test_an_odd_page_count_says_what_the_printer_adds():
    book = {"spec": print_profile("paperback-8.5x11"), "puzzles": (None,) * 20}
    even, odd = (page_count(SimpleNamespace(pages=(None,) * n, **book)).summary for n in (36, 35))
    assert even == "36 pages."
    assert odd == "35 pages. An odd count prints as 36: the printer adds a blank last page."


def test_a_font_that_is_not_embedded_is_named():
    def standard(canvas):
        canvas.setFont("Helvetica", 12)
        canvas.drawString(200, 60, "stray")

    report = quality(overprinted(small_interior(), 3, standard))
    ((_, message),) = problems(report, "fonts")
    assert message == "Helvetica is not embedded in the file."


@pytest.mark.parametrize(
    ("permission", "expected"),
    [
        (0x0000, []),
        (0x0004, []),
        (0x0008, []),
        (0x0002, ["Locked may not be embedded: its licence flag forbids it."]),
        (0x0200, ["Locked may only be embedded as bitmaps, which do not print cleanly."]),
        (0x0100, ["Locked may not be embedded in part, and this file holds only some letters."]),
    ],
)
def test_a_font_licence_flag_that_forbids_printing_is_reported(permission, expected):
    found = font_problems((Font("Locked", True, permission),))
    assert [problem.message for problem in found] == expected


def test_a_font_without_a_licence_flag_is_a_warning():
    (problem,) = font_problems((Font("Quiet", True, None),))
    assert problem.severity is Severity.WARNING


def test_colour_in_a_black_ink_book_is_named():
    def red(canvas):
        canvas.setFillColorRGB(0.8, 0, 0)
        canvas.rect(200, 60, 40, 40, stroke=0, fill=1)

    assert problems(quality(overprinted(small_interior(), 6, red)), "black_ink") == [
        (6, "Something on this page is in colour. The book prints in black ink only.")
    ]


def test_links_bookmarks_and_locks_are_named():
    def linked(writer):
        writer.add_annotation(3, Link(rect=(50, 50, 100, 100), url="https://example.com"))
        writer.add_outline_item("Start", 0)

    found = problems(quality(edited(small_interior(), linked)), "print_file")
    assert (4, "This page has a link or comment that cannot print.") in found
    assert (None, "The file has bookmarks.") in found

    locked = quality(edited(small_interior(), lambda writer: writer.encrypt("", "owner")))
    assert (None, "The file is locked with a password.") in problems(locked, "print_file")


# ---------------------------------------------------------------- the pages


@pytest.mark.parametrize(("back", "pages"), [([], 12), ([{"kind": "notes", "title": "Notes"}], 13)])
def test_books_of_even_and_odd_length_are_followed_to_the_last_page(back, pages):
    book = small_book(composition__back_matter=back)
    pdf = interior(book)
    report = quality(pdf, book)
    assert report.page_count == pages and failed(report) == set()
    # One page less or one more at the end is noticed in either.
    short = quality(rearranged(pdf, range(1, pages)), book)
    assert "page_order" in failed(short)
    long = quality(rearranged(pdf, [*range(1, pages + 1), None]), book)
    assert problems(long, "blank_pages") == [
        (pages + 1, "This page is blank, and nothing calls for it.")
    ]


def test_a_lost_page_is_one_problem():
    report = quality(rearranged(small_interior(), [n for n in range(1, PAGES + 1) if n != 7]))
    assert problems(report, "page_order") == [
        (None, "The page for puzzle 2, “Puzzle 2” is missing. It belongs on PDF page 7.")
    ]
    assert "puzzle_count" in failed(report)


def test_misplaced_repeated_and_foreign_pages_are_named():
    order = list(range(1, PAGES + 1))
    order[5], order[6] = order[6], order[5]
    ((page, message),) = problems(quality(rearranged(small_interior(), order)), "page_order")
    assert (page, message) in {
        (6, "This page holds puzzle 2, “Puzzle 2”, which belongs on PDF page 7."),
        (7, "This page holds puzzle 1, “Puzzle 1”, which belongs on PDF page 6."),
    }
    again = quality(rearranged(small_interior(), [*range(1, 7), 6, *range(7, PAGES + 1)]))
    assert problems(again, "page_order") == [
        (7, "This page repeats puzzle 1, “Puzzle 1” from PDF page 6.")
    ]
    foreign = quality(
        overprinted(
            rearranged(small_interior(), [*range(1, 4), None, *range(4, PAGES + 1)]),
            4,
            lambda canvas: text(canvas, 100, 400, "Chapter Nine"),
        )
    )
    assert problems(foreign, "page_order") == [
        (4, "Nothing in the book's source calls for this page. It starts “Chapter Nine”.")
    ]


def test_an_accidental_blank_page_is_named_and_a_lost_one_explained():
    extra = quality(rearranged(small_interior(), [*range(1, 9), None, *range(9, PAGES + 1)]))
    assert problems(extra, "blank_pages") == [(9, "This page is blank, and nothing calls for it.")]
    assert problems(extra, "page_order") == []
    lost = quality(rearranged(small_interior(), [n for n in range(1, PAGES + 1) if n != 4]))
    assert problems(lost, "blank_pages") == [
        (
            None,
            "The blank page that belongs on PDF page 4 is missing. It is there so that the "
            "puzzles start on a right-hand page.",
        )
    ]


def test_a_long_run_of_blank_pages_is_reported():
    order = [*range(1, 9), *[None] * 5, *range(9, PAGES + 1)]
    found = problems(quality(rearranged(small_interior(), order)), "blank_pages")
    assert (9, "5 blank pages in a row. KDP accepts at most 4 here.") in found


def test_a_wrong_or_missing_page_number_is_named():
    def edit(page, element):
        if getattr(element, "role", "") != "folio":
            return element
        if page.number == 7:
            return None
        return replace(element, text="12") if page.number == 9 else element

    assert problems(quality(redrawn(small_book(), edit)), "page_numbers") == [
        (7, "This page prints no page number. It should print 7."),
        (9, "This page prints the number 12. It should print 9."),
    ]


def test_a_number_on_a_page_that_should_have_none_is_named():
    report = quality(overprinted(small_interior(), 2, lambda canvas: text(canvas, 300, 50, "2")))
    assert problems(report, "page_numbers") == [
        (2, "This page prints its number, 2. The source turns numbers off here.")
    ]


def test_even_numbers_on_right_hand_pages_are_a_warning():
    book = small_book(
        composition__front_matter=[{"kind": "title_page"}],
        composition__puzzles={"start": "any"},
        composition__page_numbers={"scheme": "roman_front_matter"},
    )
    check = quality(interior(book), book).check("page_numbers")
    assert check.outcome is Outcome.WARNING
    assert check.problems[0].page == 2  # Printed as page 1.
    assert check.problems[0].message.startswith("Even page numbers fall on right-hand pages")


def test_references_must_lead_to_the_right_page():
    def edit(page, element):
        role, shown = getattr(element, "role", ""), getattr(element, "text", "")
        if role == "solution_page_ref" and shown == "(page 7)":
            return replace(element, text="(page 9)")
        if role == "answer_reference" and page.number == 10:
            return replace(element, text="Answer on page 3")
        return element

    assert problems(quality(redrawn(small_book(), edit)), "references") == [
        (10, "This puzzle sends the reader to page 3 for its answer, which is on page 12."),
        (11, "The answer to puzzle 2 names page 9, but the puzzle is on page 7."),
    ]


def test_a_missing_reference_is_named():
    def edit(page, element):
        return None if getattr(element, "role", "") == "answer_reference" else element

    found = problems(quality(redrawn(small_book(), edit)), "references")
    assert found[0] == (6, "This puzzle does not say where its answer is.")
    assert len(found) == 4


def test_references_to_unnumbered_pages_are_a_warning():
    book = small_book(composition__page_numbers={"show_solutions": False})
    check = quality(interior(book), book).check("references")
    assert check.outcome is Outcome.WARNING
    assert "print no page number" in check.problems[0].message


def test_text_missing_from_a_page_and_text_nobody_wrote_are_named():
    newer = changed(
        small_book(),
        lambda data: data["composition"]["front_matter"][2].update(text="Find every hidden word."),
    )
    assert problems(quality(small_interior(), newer), "printed_text") == [
        (3, "“Find every hidden word.” is not printed here."),
        (3, "“Find every word.” is printed here, but the book's source does not contain it."),
    ]


def test_a_page_of_impossible_size_fails_the_file_instead_of_the_program():
    writer = PdfWriter(clone_from=io.BytesIO(small_interior()))
    writer.pages[2].mediabox = RectangleObject((0, 0, 1_000_000, 792))
    buffer = io.BytesIO()
    writer.write(buffer)
    report = quality(buffer.getvalue())
    assert report.errors == 1
    assert "page 3 is 13888.9 x 11 in" in problems(report, "print_file")[0][1]
