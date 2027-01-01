"""Puzzles read from an interior PDF without its source, whatever its texts look like."""

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from puzzlepress.batch import generate_batch
from puzzlepress.duplicates import compare_inventories, report_markdown
from puzzlepress.interior import build_interior
from puzzlepress.interior.spec import PAPERBACK_LETTER
from puzzlepress.inventory import inventory_from_pdf, inventory_from_report
from tests.helpers import SPELLINGS, demo_variant


@pytest.mark.parametrize("change", SPELLINGS.values(), ids=SPELLINGS)
def test_puzzles_are_read_however_the_book_is_written(change, tmp_path) -> None:
    project = demo_variant(change)
    pdf = tmp_path / "interior.pdf"
    pdf.write_bytes(build_interior(project, PAPERBACK_LETTER).pdf)
    read = inventory_from_pdf(pdf, expected_puzzles=4)
    source = inventory_from_report(project, generate_batch(project), "book.yaml")
    assert read.coverage.status == "complete", read.coverage.notes
    assert [(p.words, p.grid) for p in read.puzzles] == [(p.words, p.grid) for p in source.puzzles]
    assert [set(p.display_words) for p in read.puzzles] == [
        set(p.display_words) for p in source.puzzles
    ]


GRID = (
    "MERRYGOROUND",
    "DONTQQQQQQQQ",
    "OAKQQQQQLEAF",
    "ACORNQQQQQQQ",
    "TWIGQQQQQQQQ",
    "CAFEQQQQQQQQ",
)


def draw(path, *pages):
    """A PDF by another program: each page lists (text, x, y, size) and maybe a grid."""
    canvas = Canvas(str(path), pagesize=(612, 792))
    for texts, grid in pages:
        for text, x, y, size in texts:
            canvas.setFont("Helvetica", size)
            canvas.drawString(x, y, text)
        if grid == "picture":
            canvas.drawImage(ImageReader(Image.new("RGB", (40, 40), (200, 200, 200))), 72, 400)
        else:
            canvas.setFont("Helvetica", 14)
            for r, row in enumerate(grid or ()):
                for c, letter in enumerate(row):
                    canvas.drawString(90 + 24 * c, 600 - 24 * r, letter)
        canvas.showPage()
    canvas.save()
    return path


def listed(*words, top=380.0, size=12):
    """Words in three columns, in rows 18 points apart."""
    return [(w, 90 + 150 * (n % 3), top - 18 * (n // 3), size) for n, w in enumerate(words)]


TITLE = ("Acorn", 90, 700, 24)


def test_a_mixed_word_list_is_read_whole(tmp_path) -> None:
    words = ("OAK", "Leaf", "acorn", "Merry-go-round", "Don't", "Café")
    pdf = draw(tmp_path / "other.pdf", ([TITLE, *listed(*words)], GRID))
    (puzzle,) = inventory_from_pdf(pdf, expected_puzzles=1).puzzles
    assert puzzle.verified and puzzle.title == "Acorn"
    assert puzzle.words == ("ACORN", "CAFE", "DONT", "LEAF", "MERRYGOROUND", "OAK")
    assert puzzle.display_words == words


@pytest.mark.parametrize(
    ("words", "problem"),
    [
        (("Oak", "Leaf", "Willow", "Twig"), "Willow"),
        (("Oak", "Leaf", "V8", "Twig"), "V8"),
        (("OAK", "LEAF", "TWIG", "WILLOW"), "WILLOW"),  # Alone in the last row.
    ],
)
def test_a_listed_text_that_the_grid_does_not_hold_is_never_dropped(
    words, problem, tmp_path
) -> None:
    pdf = draw(tmp_path / "other.pdf", ([TITLE, *listed(*words)], GRID))
    result = inventory_from_pdf(pdf, expected_puzzles=1)
    (puzzle,) = result.puzzles
    assert not puzzle.verified and result.coverage.status == "incomplete"
    assert puzzle.issues == (f"in its word list but not in its grid: {problem}",)


def test_a_list_beside_a_picture_of_a_grid_is_unverified(tmp_path) -> None:
    words = ("OAK", "LEAF", "ACORN", "TWIG", "BARK")
    pdf = draw(tmp_path / "scan.pdf", ([TITLE, *listed(*words)], "picture"))
    result = inventory_from_pdf(pdf)
    assert [p.issues for p in result.puzzles] == [("no letter grid found",)]
    assert result.coverage.status == "incomplete"


def test_other_pages_in_capitals_are_no_puzzles(tmp_path) -> None:
    title_page = [
        ("THE GREAT", 90, 700, 40),
        ("BIG BOOK", 90, 650, 40),
        ("OF TREES", 90, 600, 40),
        ("BY NOBODY", 90, 500, 14),
    ]
    names = ("OAKS", "ELMS", "ASHES", "PINES", "FIRS", "YEWS")
    contents = [("CONTENTS", 90, 700, 24)]
    for n, name in enumerate(names):
        contents += [(name, 90, 650 - 20 * n, 12), (str(5 + n), 480, 650 - 20 * n, 12)]
    # A solution page names its puzzle, whose title is one of the words.
    solution = [("SOLUTIONS", 90, 740, 24), ("ACORN", 90, 640, 12)]
    puzzle = [TITLE, *listed("OAK", "LEAF", "ACORN", "TWIG")]
    pdf = draw(
        tmp_path / "other.pdf", (title_page, None), (contents, None), (puzzle, GRID),
        (solution, GRID),
    )  # fmt: skip
    result = inventory_from_pdf(pdf, expected_puzzles=1)
    assert [p.page for p in result.puzzles] == [3]
    assert result.coverage.status == "complete"
    assert [(s.page, s.reason) for s in result.skipped_pages] == [
        (1, "no_puzzle_content"),
        (2, "no_puzzle_content"),
        (4, "grid_without_words"),
    ]


def test_no_repeated_words_is_not_claimed_for_a_book_that_was_not_read(tmp_path) -> None:
    project = demo_variant()
    new = inventory_from_report(project, generate_batch(project), "book.yaml")
    unread = inventory_from_pdf(draw(tmp_path / "scan.pdf", ([TITLE], "picture")))
    text = report_markdown(compare_inventories(new, [unread]))
    assert (
        "None among the puzzles that could be read; an earlier book was not read completely."
        in text
    )
    assert "\nNone.\n" not in text.partition("## Words used before")[2]
