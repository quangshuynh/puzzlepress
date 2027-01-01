"""Checks of the pages: which are there, in what order, and what they say."""

from collections.abc import Iterator
from itertools import groupby

from ..interior.spec import KDP
from .evidence import Evidence
from .expected import Kind
from .file_checks import REBUILD
from .model import Finding, Problem, Severity, counted
from .pages import PageReading
from .text import Cell

SHOWN = 60  # Longest quotation in a message.


def quoted(text: str) -> str:
    line = " ".join(text.split())
    return f"“{line}”" if len(line) <= SHOWN else f"“{line[: SHOWN - 1].rstrip()}…”"


def page_order(e: Evidence) -> Finding:
    reading = e.reading
    problems = [
        Problem(
            f"The page for {page.name} is missing. It belongs on PDF page {page.number}.", REBUILD
        )
        for page in reading.missing
        if page.kind is not Kind.BLANK
    ]
    for page in reading.displaced:
        assert page.expected is not None
        message = (
            f"This page holds {page.expected.name}, which belongs on PDF page "
            f"{page.expected.number}."
        )
        problems.append(Problem(message, REBUILD, page=page.printed.number))
    for page in reading.repeated:
        assert page.expected is not None
        first = next(
            other
            for other in reading.pages
            if other.expected is page.expected and other is not page
        )
        message = f"This page repeats {page.expected.name} from PDF page {first.printed.number}."
        problems.append(Problem(message, REBUILD, page=page.printed.number))
    for page in reading.unknown:
        if _blank(page):
            continue
        message = "Nothing in the book's source calls for this page."
        if page.printed.cells:
            message += f" It starts {quoted(page.printed.cells[0].text)}."
        problems.append(Problem(message, REBUILD, page=page.printed.number))
    summary = f"All {counted(len(e.book.pages), 'page')} are there, in the order the source gives."
    if any(page.kind is Kind.DRAWING for page in e.book.pages):
        summary += " Which drawing prints on which page is compared by the interior preflight."
    return Finding(summary, sorted(problems, key=lambda problem: problem.page or 0))


def _blank(page: PageReading) -> bool:
    printed = page.printed
    return not (printed.cells or printed.grids or printed.shapes or printed.page.pictures)


def blank_pages(e: Evidence) -> Finding:
    problems = [
        Problem(
            f"The blank page that belongs on PDF page {page.number} is missing. "
            f"It is there {page.reason}.",
            REBUILD,
        )
        for page in e.reading.missing
        if page.kind is Kind.BLANK
    ]
    problems += [
        Problem("This page is blank, and nothing calls for it.", REBUILD, page=page.printed.number)
        for page in e.reading.unknown
        if _blank(page)
    ]
    for start, length in _blank_runs(e):
        closes_book = start + length > len(e.pages)
        most = KDP.max_trailing_blank_run if closes_book else KDP.max_blank_run
        if length > most:
            message = f"{length} blank pages in a row. KDP accepts at most {most} here."
            problems.append(Problem(message, "Remove some of the blank pages.", page=start))
    expected = [page for page in e.book.pages if page.kind is Kind.BLANK]
    if not expected:
        summary = "No page is blank."
    else:
        reasons = {page.reason for page in expected}
        why = next(iter(reasons)) if len(reasons) == 1 else "for a stated reason"
        each = "is" if len(expected) == 1 else "are"
        summary = f"{counted(len(expected), 'blank page')} {each} there {why}."
    return Finding(summary, problems)


def _blank_runs(e: Evidence) -> Iterator[tuple[int, int]]:
    for blank, group in groupby(e.pages, key=_blank):
        run = list(group)
        if blank:
            yield run[0].printed.number, len(run)


def page_numbers(e: Evidence) -> Finding:
    problems: list[Problem] = []
    shown = 0
    for page in e.pages:
        if page.expected is None:
            continue
        label, number = page.expected.label, page.printed.number
        if page.number is None:
            if page.expected.numbered:
                message = f"This page prints no page number. It should print {label}."
                problems.append(Problem(message, REBUILD, page=number))
            continue
        shown += 1
        if not page.expected.numbered:
            message = f"This page prints its number, {label}. The source turns numbers off here."
            problems.append(Problem(message, REBUILD, page=number))
        elif page.number.text != label:
            message = f"This page prints the number {page.number.text}. It should print {label}."
            problems.append(Problem(message, REBUILD, page=number))
    crossed = next(
        (
            page
            for page in e.pages
            if page.number is not None
            and page.number.text.isdigit()
            and int(page.number.text) % 2 != page.printed.number % 2
        ),
        None,
    )
    if crossed is not None and not problems:
        problems.append(
            Problem(
                "Even page numbers fall on right-hand pages from here on. Readers and printers "
                "expect odd numbers on the right.",
                "Start the puzzles on a right-hand page (Book page, or "
                "composition.puzzles.start: recto).",
                Severity.WARNING,
                page=crossed.printed.number,
            )
        )
    if not shown and not problems:
        return Finding.not_applicable("The source prints no page numbers.")
    return Finding(f"{counted(shown, 'printed page number')} match the page order.", problems)


def _contents(e: Evidence) -> Iterator[Problem | None]:
    """Each line of a contents page, followed: a problem, or None when it leads right."""
    found = {page.expected.number: page for page in reversed(e.pages) if page.expected}
    for page in e.pages:
        if page.expected is None:
            continue
        for (title, number), printed in zip(page.expected.lists, page.listed, strict=False):
            if number not in found or title in page.absent:
                continue  # Reported as a missing page or a missing line.
            target = e.number_on(found[number])
            if printed == target:
                yield None
                continue
            message = f"The contents page sends the reader to page {printed}"
            if printed is None:
                message = "The contents page gives no page number"
            message += f" for {quoted(title)}, which starts on page {target}."
            yield Problem(message, REBUILD, page=page.printed.number)


def references(e: Evidence) -> Finding:
    """Page references, followed as a reader would: between puzzles and answers, and
    from the contents page to the parts of the book."""
    lines = list(_contents(e))
    problems = [problem for problem in lines if problem is not None]
    followed = len(lines) - len(problems)
    unnumbered = False
    for item in e.puzzles:
        page, answer_page, answer = item.page, item.answer_page, item.answer
        name = f"puzzle {item.puzzle.ordinal}"
        if page is not None and e.book.answer_reference is not None and answer_page is not None:
            target = e.number_on(answer_page)
            unnumbered = unnumbered or answer_page.number is None
            if page.reference is None:
                message = "This puzzle does not say where its answer is."
            elif page.reference != target:
                message = (
                    f"This puzzle sends the reader to page {page.reference} for its answer, "
                    f"which is on page {target}."
                )
            else:
                message = ""
                followed += 1
            if message:
                problems.append(
                    Problem(message, REBUILD, page=page.printed.number, puzzle=item.puzzle.id)
                )
        if page is not None and answer is not None and answer_page is not None:
            target = e.number_on(page)
            if answer.reference is None:
                message = f"The answer to {name} does not say which page its puzzle is on."
            elif answer.reference != target:
                message = (
                    f"The answer to {name} names page {answer.reference}, but the puzzle is "
                    f"on page {target}."
                )
            else:
                followed += 1
                continue
            problems.append(
                Problem(message, REBUILD, page=answer_page.printed.number, puzzle=item.puzzle.id)
            )
    if unnumbered:
        problems.append(
            Problem(
                "Puzzles send the reader to answer pages that print no page number.",
                "Show page numbers on the answer pages, or remove the reference from the "
                "puzzle pages (Book and Interior pages).",
                Severity.WARNING,
            )
        )
    if not followed and not problems:
        return Finding.not_applicable("The book prints no references between pages.")
    problems.sort(key=lambda problem: problem.page or 0)
    return Finding(f"{counted(followed, 'page reference')} lead to the right page.", problems)


def printed_text(e: Evidence) -> Finding:
    """Every authored line is printed, and nothing is printed that nobody wrote."""
    problems: list[Problem] = []
    texts = 0
    for page in e.pages:
        if page.expected is None:
            continue
        number = page.printed.number
        texts += len(page.expected.texts) + len(page.answers) + bool(page.expected.head)
        problems += [
            Problem(f"{quoted(text)} is not printed here.", REBUILD, page=number)
            for text in page.absent
        ]
        problems += [
            Problem(
                f"{quoted(text)} is printed here, but the book's source does not contain it.",
                REBUILD,
                page=number,
            )
            for text in _passages(page.stray)
        ]
    return Finding(
        f"{counted(texts, 'authored text')} (titles, lines and paragraphs) are printed, and "
        "no other text is.",
        problems,
    )


def _passages(cells: tuple[Cell, ...]) -> list[str]:
    """Stray lines of one style, joined as a reader would read them."""
    styles: dict[tuple[str, float], list[str]] = {}
    for cell in cells:
        styles.setdefault((cell.font, round(cell.size, 1)), []).append(cell.text)
    return [" ".join(lines) for lines in styles.values()]
