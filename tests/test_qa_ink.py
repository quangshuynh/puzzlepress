"""What actually shows on the rendered page, whatever the PDF says was drawn."""

import io

import pytest
from qa_helpers import interior, small_book, small_interior, text
from reportlab.pdfgen.canvas import Canvas

from puzzlepress.qa.grids import read_page
from puzzlepress.qa.ink import DPI, inspect_ink
from puzzlepress.qa.reader import open_book


def ink_of(pdf):
    with open_book(pdf) as book:
        return [
            inspect_ink(read_page(book.page(n)), book.render(n, DPI))
            for n in range(1, book.page_count + 1)
        ]


def drawn(draw, size=(400, 300)):
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=size, invariant=1)
    draw(canvas)
    canvas.showPage()
    canvas.save()
    return ink_of(buffer.getvalue())[0]


def words(cells):
    return [cell.text for cell in cells]


def test_plain_text_shows_and_its_bounds_are_measured():
    ink = drawn(lambda c: text(c, 100, 150, "HELLO", size=20))
    assert not (ink.hidden or ink.cut or ink.faint or ink.lost)
    assert ink.bounds.left == pytest.approx(102, abs=1.5)
    assert ink.bounds.bottom == pytest.approx(150, abs=1)


def test_an_empty_page_has_no_ink():
    assert drawn(lambda c: None).bounds is None


@pytest.mark.parametrize("gray", [1.0, 0.0])
def test_covered_text_is_hidden(gray):
    def draw(c):
        text(c, 100, 150, "HELLO", size=20)
        c.setFillGray(gray)
        c.rect(90, 140, 120, 40, stroke=0, fill=1)

    assert words(drawn(draw).hidden) == ["HELLO"]


def test_half_covered_text_is_cut():
    def draw(c):
        text(c, 100, 150, "HELLO", size=20)
        c.setFillGray(1)
        c.rect(90, 157, 120, 40, stroke=0, fill=1)  # Only the feet of the letters remain.

    ink = drawn(draw)
    assert words(ink.cut) == ["HELLO"] and not ink.hidden


def test_text_outside_its_clipping_area_is_cut():
    def draw(c):
        path = c.beginPath()
        path.rect(0, 0, 131, 300)
        c.clipPath(path, stroke=0, fill=0)
        text(c, 100, 150, "HELLO", size=20)

    ink = drawn(draw)
    assert words([*ink.cut, *ink.hidden]) == ["HELLO"]


def test_text_running_off_the_page_is_cut():
    assert words(drawn(lambda c: text(c, 372, 150, "HELLO", size=20)).cut) == ["HELLO"]


def test_text_close_to_its_background_is_faint():
    def draw(c):
        text(c, 100, 200, "PALE", size=20, gray=0.9)
        text(c, 100, 150, "MUTED", size=20, gray=0.62)
        c.setFillGray(0.2)
        c.rect(90, 90, 120, 40, stroke=0, fill=1)
        text(c, 100, 100, "LIGHT", size=20, gray=1.0)
        text(c, 100, 50, "WHITE", size=20, gray=1.0)

    ink = drawn(draw)
    assert words(ink.faint) == ["PALE"]
    assert words(ink.hidden) == ["WHITE"]  # Nothing of it can be seen.


def test_a_line_that_does_not_show_is_lost():
    def draw(c):
        c.line(50, 100, 350, 100)
        c.line(50, 200, 350, 200)
        c.setFillGray(1)
        c.rect(40, 190, 320, 20, stroke=0, fill=1)

    (lost,) = drawn(draw).lost
    assert lost.axis[0][1] == pytest.approx(200)


THEMES = ("racing_orange", "classic_garage", "editorial_minimal", "high_contrast", "ink_saver")


def test_everything_in_a_real_book_shows():
    for ink in ink_of(small_interior()):
        assert not (ink.hidden or ink.cut or ink.faint or ink.lost)


@pytest.mark.parametrize("theme", THEMES)
def test_every_theme_prints_all_it_draws(theme):
    book = small_book(interior__theme=theme, interior__layout="bold_header")
    for ink in ink_of(interior(book)):
        assert not (ink.hidden or ink.cut or ink.faint or ink.lost)


def outline(gray=0.0, cover=None):
    def draw(c):
        c.setStrokeGray(gray)
        c.setLineWidth(1)
        c.roundRect(50, 100, 200, 20, 10)
        if cover:
            c.setFillGray(1)
            c.rect(*cover, stroke=0, fill=1)

    return drawn(draw)


@pytest.mark.parametrize(
    ("gray", "cover"),
    [
        (1.0, None),  # White on white paper.
        (0.55, (40, 90, 220, 40)),
        (0.75, (40, 90, 220, 40)),
        (0.0, (150, 90, 110, 40)),  # Only one half is left.
    ],
)
def test_an_outline_that_cannot_be_seen_is_lost(gray, cover):
    assert len(outline(gray, cover).lost) == 1


def test_an_outline_nearly_as_pale_as_paper_is_told_apart():
    pale = outline(0.97)
    assert not pale.lost and len(pale.pale) == 1
    strong = outline(0.5)
    assert not (strong.lost or strong.pale)


def test_slanted_and_curved_lines_show():
    def draw(c):
        c.setLineWidth(3)
        c.line(50, 50, 350, 250)
        c.circle(200, 150, 60)
        path = c.beginPath()
        path.moveTo(20, 20)
        path.curveTo(100, 280, 300, 280, 380, 20)
        c.drawPath(path)

    ink = drawn(draw)
    assert not (ink.lost or ink.pale)
