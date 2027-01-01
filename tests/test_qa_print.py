"""Quality checks of how a page prints, each against one deliberate defect."""

import math
from dataclasses import replace

import pytest
from PIL import Image
from qa_helpers import (
    changed,
    interior,
    overprinted,
    printed,
    problems,
    quality,
    redrawn,
    small_book,
    small_interior,
    text,
)
from reportlab.lib.utils import ImageReader

from puzzlepress.cover.assets import import_photo
from puzzlepress.interior.model import LetterGrid
from puzzlepress.qa.model import Area, Outcome, Severity
from tests.cover_helpers import photo_bytes

INCH = 72
WIDTH, HEIGHT = 612, 792


def over(number, draw, check):
    """What `check` finds after drawing over one page of the finished book."""
    return problems(quality(overprinted(small_interior(), number, draw)), check)


def print_area(report):
    return {c.id: c.outcome for c in report.checks if c.area is Area.PRINT}


# ---------------------------------------------------------------- margins


def test_content_too_close_to_an_edge_is_named_with_both_distances():
    def corner(canvas):  # Page 6 is a left-hand page: its outside edge is on the left.
        canvas.rect(0.1 * INCH, 400, 20, 20, stroke=0, fill=1)

    assert over(6, corner, "margins") == [
        (6, "Something prints 0.1 in from the outside edge. KDP asks for at least 0.25 in.")
    ]
    low = over(6, lambda c: c.rect(300, 0.2 * INCH, 20, 5, stroke=0, fill=1), "margins")
    assert low == [
        (6, "Something prints 0.2 in from the bottom edge. KDP asks for at least 0.25 in.")
    ]


def test_the_binding_side_changes_with_the_page_and_needs_more_room():
    def right(canvas):
        canvas.rect(WIDTH - 0.3 * INCH - 20, 400, 20, 20, stroke=0, fill=1)

    assert over(6, right, "margins") == [
        (
            6,
            "Something prints 0.3 in from the binding edge. KDP asks for at least 0.375 in in a "
            "book of 13 pages.",
        )
    ]
    ((page, message),) = over(7, right, "margins")  # On a right-hand page that is outside.
    assert page == 7 and message.startswith("Something prints 0.3 in from the outside edge")


def test_content_inside_the_books_own_margin_is_only_a_warning():
    report = quality(
        overprinted(small_interior(), 7, lambda c: c.rect(570, 400, 20, 20, stroke=0, fill=1))
    )
    (problem,) = report.check("margins").problems
    assert problem.severity is Severity.WARNING
    assert problem.message == (
        "Something prints 0.31 in from the outside edge, inside this book's margin of 0.5 in."
    )


def test_a_letter_that_leans_out_of_its_line_is_no_margin_problem():
    # The foot of a bold J reaches left of where its line begins.
    def mutate(data):
        data["word_search"]["puzzles"][0]["title"] = "Jobs for the Jobbing Printer"
        data["interior"]["puzzle_pages"].update(header_align="left", title_size=30)

    project = changed(small_book(), mutate)
    assert problems(quality(interior(project), project), "margins") == []


# ---------------------------------------------------------------- what shows


def recoloured(word, gray):
    def edit(page, element):
        return replace(element, gray=gray) if getattr(element, "text", "") == word else element

    return problems(quality(redrawn(small_book(), edit)), "everything_shows")


def test_text_nobody_can_see_is_named():
    assert recoloured("Start here.", 1.0) == [
        (5, "“Start here.” is on this page but does not show.")
    ]


def test_pale_text_is_a_warning():
    assert recoloured("Start here.", 0.85) == [
        (5, "“Start here.” prints so pale that it is hard to read.")
    ]


def test_text_cut_in_half_is_named():
    def cover(canvas):
        canvas.setFillGray(1)
        canvas.rect(60, 725, 300, 9, stroke=0, fill=1)  # Over the top half of the title.

    ((page, message), *_) = over(3, cover, "everything_shows")
    assert (page, message) == (3, "“How to Play” is cut off.")


def test_grid_letters_that_do_not_show_are_counted():
    def cover(canvas):
        canvas.setFillGray(1)
        canvas.rect(100, 300, 400, 30, stroke=0, fill=1)

    found = over(6, cover, "everything_shows")
    assert len(found) >= 1 and found[0][0] == 6
    assert "letters of the grid" in found[0][1]


# ---------------------------------------------------------------- overlaps


def body_line():
    """“Find every word.” on page 3, as printed."""
    page = printed(small_interior())[2]
    return next(cell for cell in page.cells if cell.text == "Find every word.")


def test_text_printed_over_text_is_named():
    line = body_line()
    found = over(3, lambda c: text(c, line.ink.left + 5, line.baseline + 3, "Again"), "overlaps")
    assert found == [(3, "“Again” and “Find every word.” print over each other.")]


def test_a_line_through_text_is_named_but_a_frame_around_it_is_not():
    line = body_line()
    y = line.baseline + 4

    def strike(canvas):
        canvas.line(line.ink.left - 10, y, line.ink.right + 10, y)

    assert over(3, strike, "overlaps") == [(3, "A line runs through “Find every word.”.")]

    def frame(canvas):
        box = line.ink.grown(6)
        canvas.roundRect(box.left, box.bottom, box.width, box.height, 4)

    assert over(3, frame, "overlaps") == []


def test_text_half_on_a_shaded_area_is_named():
    line = body_line()

    def shade(canvas):
        canvas.setFillGray(0.8)
        canvas.rect(line.ink.left - 10, line.ink.bottom - 5, 40, 30, stroke=0, fill=1)

    assert (3, "“Find every word.” runs over the edge of a shaded area.") in over(
        3, shade, "overlaps"
    )


def test_text_over_a_letter_grid_is_named():
    found = over(6, lambda c: text(c, 250, 420, "HELLO", size=8), "overlaps")
    assert (6, "“HELLO” prints over the letter grid.") in found


def test_a_picture_over_text_is_named():
    picture = Image.new("L", (400, 400), 128)
    line = body_line()

    def place(canvas):
        canvas.drawImage(ImageReader(picture), line.ink.left, line.ink.bottom - 10, 80, 80)

    assert (3, "A picture prints over “Find every word.”.") in over(3, place, "overlaps")


# ---------------------------------------------------------------- sizes and tones


def test_text_too_small_to_print_is_named():
    assert over(3, lambda c: text(c, 100, 300, "Fine print", size=5), "text_size") == [
        (3, "“Fine print” is 5 pt. KDP asks for at least 7 pt.")
    ]


def test_small_grid_letters_are_a_warning_for_the_book():
    def shrink(page, element):
        if isinstance(element, LetterGrid) and page.number in (6, 7, 9, 10):
            return replace(element, letter_size=9.5)
        return element

    check = quality(redrawn(small_book(), shrink)).check("text_size")
    assert check.outcome is Outcome.WARNING
    assert [(p.page, p.message) for p in check.problems] == [
        (6, "Grid letters are only 9.5 pt in puzzles 1, 2, 3 and 4.")
    ]


def test_hairlines_are_named():
    def draw(canvas):
        canvas.setLineWidth(0.3)
        canvas.line(100, 300, 300, 300)

    assert over(3, draw, "line_weight") == [
        (3, "A line is 0.3 pt thick. KDP asks for at least 0.75 pt.")
    ]


def test_very_light_shading_is_a_warning():
    def draw(canvas):
        canvas.setFillGray(0.95)
        canvas.rect(100, 200, 200, 50, stroke=0, fill=1)

    report = quality(overprinted(small_interior(), 3, draw))
    (problem,) = report.check("shading").problems
    assert problem.severity is Severity.WARNING and problem.page == 3
    assert problem.message == (
        "A shaded area prints with 5% ink. KDP suggests at least 10%, or it may not show."
    )


def test_a_coarse_picture_is_a_warning_because_the_author_chose_it():
    picture = Image.new("L", (100, 100), 128)

    def place(canvas):
        canvas.drawImage(ImageReader(picture), 200, 200, 144, 144)

    report = quality(overprinted(small_interior(), 4, place))
    _, problem = report.check("pictures").problems  # The first: nobody asked for it.
    assert problem.severity is Severity.WARNING
    assert [(problem.page, problem.message)] == [
        (4, "A picture prints at 50 dots per inch. KDP asks for at least 300.")
    ]


@pytest.mark.parametrize("profile", ["paperback-5x8", "paperback-8.5x11"])
def test_photographs_where_the_style_puts_them_are_no_problem(tmp_path, profile):
    imported = import_photo(tmp_path, photo_bytes(3000, 2400), "lake.jpg")
    image = {"image": {"path": imported.path, "sha256": imported.info.sha256}}

    def with_photographs(data):
        data["interior"] = {
            "version": 2,
            "title_page": {"layout": "photo_feature", "photo": image},
            "dividers": {"photos": [{"theme": theme, **image} for theme in ("Shore", "Harbour")]},
        }

    book = changed(small_book(), with_photographs)
    pdf = interior(book, profile, tmp_path)
    pages = printed(pdf)
    assert [page.number for page in pages if page.page.pictures] == [1, 5, 8]
    report = quality(pdf, book, profile)
    assert report.errors == 0
    # Without a gray area on any page there is no shading to judge.
    assert print_area(report).pop("shading") is Outcome.NOT_APPLICABLE
    others = {outcome for id_, outcome in print_area(report).items() if id_ != "shading"}
    assert others == {Outcome.PASSED}


def test_books_without_pictures_say_so():
    assert quality(small_interior()).check("pictures").outcome is Outcome.NOT_APPLICABLE


# ---------------------------------------------------------------- no false alarms

STYLES = [
    {"theme": "classic", "layout": "classic"},
    {"theme": "racing_orange", "layout": "bold_header"},
    {"theme": "classic_garage", "layout": "bold_header"},
    {"theme": "editorial_minimal", "layout": "clean_minimal"},
    {"theme": "high_contrast", "layout": "large_readability"},
    {"theme": "ink_saver", "layout": "bold_header"},
]


@pytest.mark.parametrize("style", STYLES, ids=lambda style: "-".join(style.values()))
def test_no_style_raises_a_false_alarm(style):
    project = changed(small_book(), lambda data: data["interior"].update(style))
    outcomes = print_area(quality(interior(project), project))
    assert len(outcomes) == 7
    assert set(outcomes.values()) <= {Outcome.PASSED, Outcome.NOT_APPLICABLE}, outcomes


# ---------------------------------------------------------------- what nobody asked for


def marks_in(gray):
    """The small book with the answer outlines of page 11 drawn in another shade."""
    marks = []

    def edit(page, element):
        if page.number == 11 and isinstance(element, LetterGrid):
            marks.extend(element.marks)
            return replace(element, marks=())
        return element

    def outlines(canvas):
        canvas.setStrokeGray(gray)
        for mark in marks:
            (x1, y1), (x2, y2), r = mark.start, mark.end, mark.radius
            canvas.saveState()
            canvas.setLineWidth(mark.line_width)
            canvas.translate(x1, y1)
            canvas.rotate(math.degrees(math.atan2(y2 - y1, x2 - x1)))
            length = math.hypot(x2 - x1, y2 - y1)
            canvas.roundRect(-r, -r, length + 2 * r, 2 * r, r)
            canvas.restoreState()

    return quality(overprinted(redrawn(small_book(), edit), 11, outlines))


def test_answer_outlines_in_black_are_no_problem():
    assert marks_in(0.0).errors == 0


def test_answers_nobody_can_see_are_an_error():
    found = marks_in(1.0).check("everything_shows").problems
    assert found and {problem.severity for problem in found} == {Severity.ERROR}
    assert "answer outlines on this page do not show" in found[0].message


def test_answers_as_pale_as_paper_are_named():
    found = marks_in(0.97).check("everything_shows").problems
    assert found and "answer outlines on this page print so pale" in found[0].message


def crossing(c):
    c.line(60, 200, 540, 620)


def ring(c):
    c.circle(300, 400, 100)


def scribble(c):
    path = c.beginPath()
    path.moveTo(150, 300)
    path.curveTo(250, 700, 350, 100, 450, 600)
    c.drawPath(path)


@pytest.mark.parametrize("draw", [crossing, ring, scribble])
def test_a_slanted_or_curved_line_through_the_grid_is_named(draw):
    def thick(canvas):
        canvas.setLineWidth(3)
        draw(canvas)

    assert over(6, thick, "overlaps") == [(6, "A line runs through the letter grid.")]


def test_a_slanted_line_beside_the_text_is_no_problem():
    assert over(4, crossing, "overlaps") == []


def photographed(tmp_path):
    imported = import_photo(tmp_path, photo_bytes(3000, 2400), "lake.jpg")
    image = {"image": {"path": imported.path, "sha256": imported.info.sha256}}

    def with_photographs(data):
        data["interior"] = {
            "version": 2,
            "title_page": {"layout": "photo_feature", "photo": image},
            "dividers": {"photos": [{"theme": "Harbour", **image}]},
        }

    return changed(small_book(), with_photographs)


def test_a_photograph_that_is_not_printed_is_named(tmp_path):
    book = photographed(tmp_path)

    def without(page, element):
        return None if "photo" in getattr(element, "role", "") else element

    report = quality(redrawn(book, without, source_directory=tmp_path), book)
    found = report.check("pictures").problems
    assert [(p.page, p.message, p.severity) for p in found] == [
        (1, "The photograph of the title page is not printed.", Severity.ERROR),
        (8, "The photograph of the “Harbour” divider is not printed.", Severity.ERROR),
    ]


def test_a_picture_nobody_asked_for_is_named():
    def place(canvas):
        canvas.drawImage(ImageReader(Image.new("L", (900, 900), 128)), 200, 60, 72, 72)

    assert over(4, place, "pictures") == [
        (4, "A picture prints here that the book's source does not ask for.")
    ]
