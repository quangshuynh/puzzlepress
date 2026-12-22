"""The independent PDF reader, against pages drawn here by hand at known positions."""

import io

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from puzzlepress.interior.fonts import font_name
from puzzlepress.interior.model import Face
from puzzlepress.qa.reader import UnreadablePdf, open_book


def drawn(*pages, size=(200, 300)) -> bytes:
    """One PDF page per drawing function, origin at the bottom left."""
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=size, invariant=1)
    for draw in pages:
        draw(canvas)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def page_of(pdf: bytes, number: int = 1):
    with open_book(pdf) as book:
        return book.page(number)


def test_text_is_read_with_its_position_size_and_tone():
    def draw(canvas):
        canvas.setFont(font_name(Face.BOLD), 12)
        canvas.setFillGray(0.4)
        canvas.drawString(50, 100, "Cab")

    page = page_of(drawn(draw))
    assert "".join(g.char for g in page.glyphs) == "Cab"
    first = page.glyphs[0]
    assert (first.baseline, first.cell.left) == pytest.approx((100, 50), abs=0.01)
    assert first.size == pytest.approx(12)
    assert first.gray == 102  # 0.4 of 255.
    assert first.font == "BitstreamVeraSans-Bold"
    # The ink box is the letter's outline: inside its advance cell, on the baseline.
    assert first.cell.left < first.ink.left and first.ink.right < first.cell.right
    assert first.ink.bottom == pytest.approx(100, abs=0.3)


def test_spaces_are_kept_and_invented_separators_are_not():
    def draw(canvas):
        canvas.setFont(font_name(Face.REGULAR), 10)
        canvas.drawString(20, 200, "a b")
        canvas.drawString(20, 180, "c")  # PDFium invents a line break between the two.

    assert [g.char for g in page_of(drawn(draw)).glyphs] == ["a", " ", "b", "c"]


def test_shapes_are_read_in_page_space():
    def draw(canvas):
        canvas.setLineWidth(1.5)
        canvas.setStrokeGray(0.2)
        canvas.saveState()
        canvas.translate(100, 150)
        canvas.rotate(90)
        canvas.roundRect(-30, -5, 60, 10, 5, stroke=1, fill=0)
        canvas.restoreState()
        canvas.setFillGray(0.9)
        canvas.rect(10, 20, 40, 30, stroke=0, fill=1)

    capsule, block = page_of(drawn(draw)).shapes
    assert capsule.fill is None and capsule.stroke == 51
    assert capsule.width == pytest.approx(1.5)
    left, bottom, right, top = capsule.outline
    # Rotated a quarter turn: 60 pt tall, 10 pt wide, centred on (100, 150).
    assert (left, bottom, right, top) == pytest.approx((95, 120, 105, 180), abs=0.05)
    low, high = sorted(capsule.axis, key=lambda point: point[1])
    assert low == pytest.approx((100, 125), abs=0.05)
    assert high == pytest.approx((100, 175), abs=0.05)
    assert block.stroke is None and block.fill == 230
    assert tuple(block.outline) == pytest.approx((10, 20, 50, 50), abs=0.01)


def test_pictures_report_pixels_and_printed_size():
    def draw(canvas):
        image = Image.new("L", (300, 150), 128)
        canvas.drawImage(ImageReader(image), 20, 40, width=72, height=36)

    (picture,) = page_of(drawn(draw)).pictures
    assert picture.pixels == (300, 150)
    assert tuple(picture.box) == pytest.approx((20, 40, 92, 76), abs=0.01)
    assert picture.dpi == pytest.approx(300, abs=0.5)
    assert picture.color is False


def test_a_colored_picture_and_colored_ink_are_reported():
    def draw(canvas):
        canvas.setFillColorRGB(1, 0, 0)
        canvas.rect(0, 0, 10, 10, stroke=0, fill=1)
        canvas.setFont(font_name(Face.REGULAR), 10)
        canvas.drawString(20, 200, "x")
        canvas.drawImage(ImageReader(Image.new("RGB", (30, 30), (0, 0, 255))), 20, 40, 30, 30)

    page = page_of(drawn(draw))
    assert page.shapes[0].color and page.glyphs[0].color and page.pictures[0].color


def test_page_boxes_rotation_and_interactive_content():
    def plain(canvas):
        canvas.setTrimBox((10, 10, 190, 290))

    def linked(canvas):
        canvas.linkURL("https://example.invalid", (10, 10, 50, 50))

    pdf = drawn(plain, linked)
    with open_book(pdf) as book:
        assert book.page_count == 2
        first, second = book.page(1), book.page(2)
    assert (first.width, first.height) == (200, 300)
    assert tuple(first.trim) == pytest.approx((10, 10, 190, 290))
    assert first.rotation == 0 and first.annotations == 0
    assert second.annotations == 1


def test_fonts_report_embedding_and_permission():
    def draw(canvas):
        canvas.setFont(font_name(Face.REGULAR), 10)
        canvas.drawString(20, 200, "embedded")
        canvas.setFont("Helvetica", 10)
        canvas.drawString(20, 180, "not embedded")

    fonts = {font.name: font for font in page_of(drawn(draw)).fonts}
    assert fonts["BitstreamVeraSans-Roman"].embedded
    # The bundled face's own OS/2 flag: "preview and print" embedding is permitted.
    assert fonts["BitstreamVeraSans-Roman"].permission == 4
    assert not fonts["Helvetica"].embedded and fonts["Helvetica"].permission is None


def test_rendering_gives_the_printed_tones():
    def draw(canvas):
        canvas.setFillGray(0)
        canvas.rect(0, 0, 100, 300, stroke=0, fill=1)

    with open_book(drawn(draw)) as book:
        image = book.render(1, dpi=72)
    assert image.mode == "L" and image.size == (200, 300)
    assert image.getpixel((50, 150)) == 0 and image.getpixel((150, 150)) == 255


@pytest.mark.parametrize("data", [b"", b"not a pdf", b"%PDF-1.4\ntruncated"])
def test_an_unreadable_file_is_an_expected_failure(data):
    with pytest.raises(UnreadablePdf), open_book(data):
        pass


def test_a_page_outside_the_book_is_a_programming_error():
    with open_book(drawn(lambda c: None)) as book, pytest.raises(IndexError):
        book.page(2)


def test_page_previews_and_quality_checks_take_turns():
    """PDFium is not thread-safe: one lock covers both, whichever starts first."""
    from concurrent.futures import ThreadPoolExecutor
    from concurrent.futures import TimeoutError as Waiting

    from puzzlepress import pdfium
    from puzzlepress.studio.preview import PageRasterizer

    pdf = drawn(lambda canvas: canvas.drawString(20, 20, "Page"))
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pdfium.LOCK:
            preview = pool.submit(PageRasterizer().png, pdf, "digest", 1, "thumb")
            with pytest.raises(Waiting):
                preview.result(timeout=0.3)
        assert preview.result(timeout=30).startswith(b"\x89PNG")
