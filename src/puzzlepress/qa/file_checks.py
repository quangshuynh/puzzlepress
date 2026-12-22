"""Checks of the file itself: size, page count, fonts, ink and anything not printable."""

from collections.abc import Iterable

from ..interior.spec import KDP, to_inches
from .evidence import Evidence
from .model import Finding, Problem, Severity, counted
from .reader import Font

REBUILD = "Build the interior again from the book's source."
SAME_SIZE = 0.5  # Points; a printer cannot cut finer.


def inches(points: float) -> str:
    return f"{to_inches(points):.2f}".rstrip("0").rstrip(".")


def size(width: float, height: float) -> str:
    return f"{inches(width)} x {inches(height)} in"


def page_size(e: Evidence) -> Finding:
    problems: list[Problem] = []
    trim = size(e.spec.trim.width, e.spec.trim.height)
    wrong: dict[str, list[int]] = {}
    for reading in e.pages:
        page = reading.printed.page
        width, height, area = e.page_area(page.number)
        if page.rotation:
            problems.append(
                Problem(
                    f"This page is turned by {page.rotation} degrees.", REBUILD, page=page.number
                )
            )
        if abs(page.width - width) > SAME_SIZE or abs(page.height - height) > SAME_SIZE:
            wrong.setdefault(size(page.width, page.height), []).append(page.number)
        elif max(abs(a - b) for a, b in zip(page.trim, area, strict=True)) > SAME_SIZE:
            problems.append(
                Problem(
                    "The cut line (TrimBox) of this page is not where the page is trimmed.",
                    REBUILD,
                    page=page.number,
                )
            )
    expected = f"{trim} plus bleed" if e.spec.bleed else trim
    choose = (
        "Build the interior again. If you want this size, choose it for the book first "
        "(Settings page, or print.profile in book.yaml)."
    )
    for found, numbers in wrong.items():
        if len(numbers) == len(e.pages):
            message = f"Every page is {found}, but this book is set to print at {expected}."
            problems.append(Problem(message, choose))
        else:
            problems += [
                Problem(f"This page is {found} instead of {expected}.", choose, page=number)
                for number in numbers
            ]
    return Finding(f"All {counted(len(e.pages), 'page')} are {expected}.", problems)


def page_count(e: Evidence) -> Finding:
    count = len(e.pages)
    printed = f"{counted(count, 'page')}."
    if count % 2:
        printed += f" An odd count prints as {count + 1}: the printer adds a blank last page."
    problems: list[Problem] = []
    most = KDP.max_pages_for(e.spec.trim.name, e.spec.paper)
    if count < KDP.min_pages:
        more = "puzzles" if e.puzzles else "drawings"
        problems.append(
            Problem(
                f"{counted(count, 'page')}: KDP prints paperbacks from {KDP.min_pages} pages.",
                f"Add {more} or pages, or treat this build as a sample.",
                Severity.WARNING,
            )
        )
    if most is not None and count > most:
        problems.append(
            Problem(
                f"{counted(count, 'page')}: KDP prints at most {most} pages at this trim size "
                f"on {e.spec.paper.value} paper.",
                "Split the book into volumes, or choose another trim size or paper.",
            )
        )
    return Finding(printed, problems)


def fonts(e: Evidence) -> Finding:
    found = {font.name: font for page in e.pages for font in page.printed.page.fonts}
    names = ", ".join(sorted(found))
    if not found:
        return Finding.not_applicable("The file prints no text.")
    return Finding(
        f"{counted(len(found), 'font')} embedded, with licence flags that allow it: {names}.",
        font_problems(found.values()),
    )


def font_problems(fonts: Iterable[Font]) -> list[Problem]:
    """Fonts a printer would replace, or whose licence flag forbids embedding.

    The flag is the font's own statement (OS/2 fsType). The licence text decides; this
    catches a font that says no.
    """
    choose = "Use another font, or one whose licence allows embedding in a printed book."
    problems: list[Problem] = []
    for font in sorted(fonts, key=lambda font: font.name):
        if not font.embedded:
            message, severity = f"{font.name} is not embedded in the file.", Severity.ERROR
        elif font.permission is None:
            message = f"{font.name} carries no licence flag, so its licence was not checked."
            severity = Severity.WARNING
        elif font.permission & 0x000F == 0x0002:
            message = f"{font.name} may not be embedded: its licence flag forbids it."
            severity = Severity.ERROR
        elif font.permission & 0x0200:
            message = f"{font.name} may only be embedded as bitmaps, which do not print cleanly."
            severity = Severity.ERROR
        elif font.permission & 0x0100:
            message = (
                f"{font.name} may not be embedded in part, and this file holds only some letters."
            )
            severity = Severity.ERROR
        else:
            continue
        problems.append(Problem(message, choose, severity))
    return problems


def black_ink(e: Evidence) -> Finding:
    problems = []
    for reading in e.pages:
        page = reading.printed.page
        coloured = (
            any(glyph.color for glyph in page.glyphs)
            or any(shape.color for shape in page.shapes)
            or any(picture.color for picture in page.pictures)
        )
        if coloured:
            problems.append(
                Problem(
                    "Something on this page is in colour. The book prints in black ink only.",
                    REBUILD,
                    page=page.number,
                )
            )
    return Finding("Every page prints in black and shades of gray.", problems)


def print_file(e: Evidence) -> Finding:
    """KDP refuses or drops anything a press cannot print."""
    problems: list[Problem] = []
    if e.encrypted:
        problems.append(Problem("The file is locked with a password.", REBUILD))
    if e.bookmarks:
        problems.append(Problem("The file has bookmarks.", REBUILD))
    for reading in e.pages:
        page = reading.printed.page
        if page.annotations:
            message = "This page has a link or comment that cannot print."
            problems.append(Problem(message, REBUILD, page=page.number))
        if page.transparency:
            message = "This page uses transparency, which presses can print differently."
            problems.append(Problem(message, REBUILD, page=page.number))
    return Finding(
        "A second PDF reader opens the file. It has no lock, bookmarks, links, comments or "
        "transparency.",
        problems,
    )
