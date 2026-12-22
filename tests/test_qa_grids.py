"""Strings, letter grids, answer marks and words found on the printed page alone."""

import io

import pytest
from reportlab.pdfgen.canvas import Canvas

from puzzlepress.interior.fonts import font_name
from puzzlepress.interior.model import Face
from puzzlepress.qa.grids import Mark, read_page
from puzzlepress.qa.reader import open_book
from puzzlepress.qa.text import holds
from puzzlepress.qa.words import occurrences, spelled

GRID = ("CATS", "XOWL", "RUTZ", "QEPN")


def printed(draw):
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(400, 400), invariant=1)
    draw(canvas)
    canvas.showPage()
    canvas.save()
    with open_book(buffer.getvalue()) as book:
        return read_page(book.page(1))


def text(canvas, x, y, value, size=12.0, face=Face.REGULAR):
    canvas.setFont(font_name(face), size)
    canvas.drawString(x, y, value)


def letters(canvas, rows, left=100.0, top=300.0, cell=24.0, size=14.0, skip=(), style=None):
    """One letter centred in each square cell, as a word search prints them."""
    for r, row in enumerate(rows):
        for c, letter in enumerate(row):
            if (c, r) in skip:
                continue
            face, gray = style(c, r) if style else (Face.REGULAR, 0.0)
            canvas.setFont(font_name(face), size)
            canvas.setFillGray(gray)
            canvas.drawCentredString(
                left + (c + 0.5) * cell, top - (r + 0.5) * cell - 0.36 * size, letter
            )
    canvas.setFillGray(0)


def capsule(canvas, start, end, left=100.0, top=300.0, cell=24.0):
    """An answer outline from one cell's centre to another's."""
    import math

    (c1, r1), (c2, r2) = start, end
    x1, y1 = left + (c1 + 0.5) * cell, top - (r1 + 0.5) * cell
    x2, y2 = left + (c2 + 0.5) * cell, top - (r2 + 0.5) * cell
    radius, length = 0.4 * cell, math.hypot(x2 - x1, y2 - y1)
    canvas.saveState()
    canvas.translate(x1, y1)
    canvas.rotate(math.degrees(math.atan2(y2 - y1, x2 - x1)))
    canvas.roundRect(-radius, -radius, length + 2 * radius, 2 * radius, radius, stroke=1, fill=0)
    canvas.restoreState()


# ------------------------------------------------------------------ strings


def test_strings_are_separated_by_column_face_and_line():
    def draw(canvas):
        text(canvas, 40, 300, "Allen Key")
        text(canvas, 140, 300, "Wrench")
        text(canvas, 40, 280, "Coastal", face=Face.BOLD)
        text(canvas, 40 + canvas.stringWidth("Coastal ", font_name(Face.BOLD), 12), 280, "12")

    cells = printed(draw).cells
    assert [c.text for c in cells] == ["Allen Key", "Wrench", "Coastal", "12"]
    assert cells[0].baseline == pytest.approx(300) and cells[0].size == pytest.approx(12)


def test_overprinted_strings_stay_whole():
    """Two strings on top of each other are two strings, never shuffled letters."""

    def draw(canvas):
        text(canvas, 40, 300, "ENGINE")
        text(canvas, 43, 300, "PISTON")

    assert sorted(c.text for c in printed(draw).cells) == ["ENGINE", "PISTON"]


def test_wrapped_text_is_found_across_lines_of_one_style():
    def draw(canvas):
        text(canvas, 40, 300, "A long title that", size=20, face=Face.BOLD)
        text(canvas, 340, 300, "12", size=16, face=Face.BOLD)  # A number beside it.
        text(canvas, 40, 276, "wraps", size=20, face=Face.BOLD)

    cells = printed(draw).cells
    assert holds(cells, "A long title that wraps")
    assert holds(cells, "A long  title\nthat wraps")  # Only spacing differs.
    assert not holds(cells, "A long title that wrap")
    assert not holds(cells, "that 12 wraps")


def test_a_digit_among_the_letters_belongs_to_their_grid():
    def draw(canvas):
        for row, letters in enumerate(("CATS", "AB3D", "TOPS", "SEAS")):
            for column, letter in enumerate(letters):
                text(canvas, 40 + 20 * column, 300 - 20 * row, letter)
        text(canvas, 140, 280, "4")  # A number beside the grid, not in it.

    page = printed(draw)
    assert [grid.rows for grid in page.grids] == [("CATS", "AB3D", "TOPS", "SEAS")]
    assert [cell.text for cell in page.cells] == ["4"]


def test_a_text_is_not_found_inside_a_longer_line():
    """“Shore” is not what a page prints when it prints “The Shore”."""

    def draw(canvas):
        text(canvas, 40, 300, "The Shore")
        text(canvas, 40, 276, "Find every word on")
        text(canvas, 40, 260, "the way.")

    cells = printed(draw).cells
    assert holds(cells, "The Shore") and holds(cells, "Find every word on the way.")
    assert not holds(cells, "Shore") and not holds(cells, "The")
    assert not holds(cells, "every word on the way.") and not holds(cells, "word on the")


# ------------------------------------------------------------------ grids


def test_a_letter_grid_is_read_from_its_lattice():
    def draw(canvas):
        text(canvas, 100, 340, "Animals", size=18)
        letters(canvas, GRID)
        text(canvas, 100, 150, "CAT")
        text(canvas, 160, 150, "OWL")

    page = printed(draw)
    (grid,) = page.grids
    assert grid.rows == GRID and grid.missing == () and grid.marks == ()
    assert (grid.columns, grid.height) == (4, 4)
    assert grid.pitch == pytest.approx(24, abs=0.01) and grid.letter_size == pytest.approx(14)
    assert tuple(grid.box) == pytest.approx((100, 204, 196, 300), abs=0.5)
    assert [c.text for c in page.cells] == ["Animals", "CAT", "OWL"]


def test_two_grids_side_by_side_stay_apart():
    def draw(canvas):
        letters(canvas, GRID, left=40)
        letters(canvas, tuple(reversed(GRID)), left=200)

    grids = printed(draw).grids
    assert [g.rows for g in grids] == [GRID, tuple(reversed(GRID))]


def test_grids_of_different_sizes_share_a_page():
    small = ("AB", "CD")

    def draw(canvas):
        letters(canvas, GRID, left=40)
        letters(canvas, small, left=200, cell=18, size=10)

    assert {g.rows for g in printed(draw).grids} == {GRID, small}


def test_a_missing_letter_is_reported_where_it_belongs():
    page = printed(lambda canvas: letters(canvas, GRID, skip={(2, 1)}))
    (grid,) = page.grids
    assert grid.missing == ((2, 1),)
    assert grid.rows[1] == "XO L"


def test_word_list_columns_are_not_mistaken_for_a_grid():
    def draw(canvas):
        for n, word in enumerate(("GEAR", "GASKET", "GRILLE", "G")):
            text(canvas, 60, 300 - 18 * n, word)
            text(canvas, 160, 300 - 18 * n, word)

    page = printed(draw)
    assert page.grids == ()
    assert len(page.cells) == 8


def test_page_numbers_at_equal_steps_are_not_a_grid():
    """The numbers of a contents page, and those beside four answers, sit on a lattice."""

    def draw(canvas):
        for n, title in enumerate(("Alpha", "Beta", "Gamma", "Delta")):
            canvas.drawRightString(60, 300 - 30 * n, str(2 * n + 1))
            text(canvas, 80, 300 - 30 * n, title)
        for n, place in enumerate(((200, 300), (260, 300), (200, 240), (260, 240))):
            text(canvas, *place, str(n + 3), size=9)

    page = printed(draw)
    assert page.grids == ()
    assert [c.text for c in page.cells][:3] == ["1", "Alpha", "3"]
    assert len(page.cells) == 12


def test_a_list_of_single_letter_titles_is_not_a_grid():
    """An alphabet book's contents page: A, B, C ... beside their page numbers."""

    def draw(canvas):
        for n, title in enumerate("ABCDEF"):
            text(canvas, 40, 300 - 30 * n, str(10 + n))
            text(canvas, 80, 300 - 30 * n, title)

    page = printed(draw)
    assert page.grids == ()
    assert [c.text for c in page.cells][1::2] == list("ABCDEF")


@pytest.mark.parametrize("rows", [("CATSXO",), tuple("CATSXO")])
def test_a_grid_of_one_line_is_still_a_grid(rows):
    def draw(canvas):
        letters(canvas, rows)
        text(canvas, 100, 60, "CATS")

    (grid,) = printed(draw).grids
    assert grid.rows == rows


def test_answer_marks_and_strong_letters_are_read():
    marked = {(0, 0), (1, 0), (2, 0), (1, 1), (2, 2), (3, 3)}

    def style(c, r):
        return (Face.BOLD, 0.0) if (c, r) in marked else (Face.REGULAR, 0.55)

    def draw(canvas):
        canvas.rect(99, 203, 98, 98, stroke=1, fill=0)  # The grid's frame is no answer.
        letters(canvas, GRID, style=style)
        capsule(canvas, (0, 0), (2, 0))
        capsule(canvas, (3, 3), (0, 0))

    (grid,) = printed(draw).grids
    assert grid.marks == (Mark((0, 0), (2, 0)), Mark((0, 0), (3, 3)))
    assert grid.strong == marked


# ------------------------------------------------------------------ words


def test_words_are_found_in_every_direction_once():
    rows = ("CATX", "XAXX", "XXTX", "TACX")
    assert occurrences(rows, "CAT") == (((0, 0), (2, 0)), ((0, 0), (2, 2)), ((0, 3), (2, 3)))
    assert occurrences(rows, "TAC") == occurrences(rows, "CAT")  # The same lines, read back.
    assert occurrences(rows, "DOG") == ()


def test_a_palindrome_is_one_occurrence():
    assert occurrences(("LEVEL",), "LEVEL") == (((0, 0), (4, 0)),)
    assert occurrences(("AAA",), "AA") == (((0, 0), (1, 0)), ((1, 0), (2, 0)))


def test_letters_along_a_line_are_spelled_out():
    assert spelled(GRID, (0, 0), (3, 3)) == "COTN"
    assert spelled(GRID, (3, 3), (0, 0)) == "NTOC"
    assert spelled(GRID, (0, 0), (2, 1)) is None  # Not a straight line.
    assert spelled(GRID, (0, 0), (4, 0)) is None  # Outside the grid.


@pytest.mark.parametrize("seed", range(12))
def test_the_finder_agrees_with_a_brute_force_walk(seed):
    """Every start, direction and length, compared letter by letter."""
    import random

    rng = random.Random(seed)
    width, height = rng.randint(2, 9), rng.randint(2, 9)
    rows = tuple("".join(rng.choice("AB") for _ in range(width)) for _ in range(height))
    word = "".join(rng.choice("AB") for _ in range(rng.randint(2, 4)))
    walked = set()
    for r in range(height):
        for c in range(width):
            for dc in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    if (dc, dr) == (0, 0):
                        continue
                    end = (c + dc * (len(word) - 1), r + dr * (len(word) - 1))
                    if not (0 <= end[0] < width and 0 <= end[1] < height):
                        continue
                    if all(rows[r + dr * i][c + dc * i] == word[i] for i in range(len(word))):
                        walked.add(tuple(sorted(((c, r), end))))
    assert set(occurrences(rows, word)) == walked
