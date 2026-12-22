"""Finished books and deliberate defects for the independent quality checks."""

import io
from functools import lru_cache

from helpers import demo_variant
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from puzzlepress import validate_project
from puzzlepress.interior import build_interior, print_profile
from puzzlepress.interior.fonts import font_name
from puzzlepress.interior.model import Face
from puzzlepress.qa.grids import read_page
from puzzlepress.qa.reader import open_book

LETTER = (612.0, 792.0)


def small_book(**changes):
    """Four puzzles in two themes with dividers, front and back matter and answers."""

    def mutate(data):
        for number, puzzle in enumerate(data["word_search"]["puzzles"]):
            puzzle["theme"] = "Shore" if number < 2 else "Harbour"
        data["composition"] = {
            "front_matter": [
                {"kind": "title_page"},
                {"kind": "copyright_page", "text": "Copyright 2026 by the author."},
                {"kind": "instructions", "title": "How to Play", "text": "Find every word."},
            ],
            "puzzles": {
                "start": "recto",
                "dividers": {
                    "start": "any",
                    "themes": [{"theme": "Shore", "title": "The Shore", "text": "Start here."}],
                },
            },
            "solutions": {"placement": "end", "title": "Solutions", "per_page": 2, "start": "any"},
            "back_matter": [{"kind": "about", "title": "Thanks", "text": "Thank you for playing."}],
        }
        data["interior"] = {
            "version": 2,
            "theme": "classic",
            "puzzle_pages": {"puzzle_number": True, "answer_reference": "Answer on page {page}"},
            "solution_pages": {"page_label": "(page {page})"},
        }
        for path, value in changes.items():
            node = data
            *parents, leaf = path.split("__")
            for key in parents:
                node = node[int(key) if key.isdigit() else key]
            node[int(leaf) if leaf.isdigit() else leaf] = value

    return demo_variant(mutate, puzzles=4)


def interior(project, profile="paperback-8.5x11", source_directory=None):
    """The finished interior PDF of a project, exactly as a build writes it."""
    spec = print_profile(profile)
    return build_interior(project, spec, source_directory).pdf


@lru_cache(maxsize=1)
def small_interior():
    return interior(small_book())


def printed(pdf):
    with open_book(pdf) as book:
        return tuple(read_page(book.page(n)) for n in range(1, book.page_count + 1))


def rearranged(pdf, order):
    """The same PDF with its pages in another order; None inserts an empty page."""
    reader, writer = PdfReader(io.BytesIO(pdf)), PdfWriter()
    for number in order:
        if number is None:
            box = reader.pages[0].mediabox
            writer.add_blank_page(float(box.width), float(box.height))
        else:
            writer.add_page(reader.pages[number - 1])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def overprinted(pdf, number, draw):
    """The same PDF with more drawn over one page; `draw` gets a ReportLab canvas."""
    reader, writer = PdfReader(io.BytesIO(pdf)), PdfWriter()
    box = reader.pages[number - 1].mediabox
    layer = io.BytesIO()
    canvas = Canvas(layer, pagesize=(float(box.width), float(box.height)), invariant=1)
    draw(canvas)
    canvas.showPage()
    canvas.save()
    for index, page in enumerate(reader.pages, start=1):
        added = writer.add_page(page)
        if index == number:
            added.merge_page(PdfReader(io.BytesIO(layer.getvalue())).pages[0])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def text(canvas, x, y, value, size=12.0, face=Face.REGULAR, gray=0.0):
    canvas.setFillGray(gray)
    canvas.setFont(font_name(face), size)
    canvas.drawString(x, y, value)


def changed(project, mutate):
    """A validated copy of a project after an edit to its source."""
    data = project.to_dict()
    mutate(data)
    return validate_project(data).require_project()
