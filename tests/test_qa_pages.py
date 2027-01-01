"""Printed pages recognised by what they hold, not by where they are."""

from dataclasses import replace

import pytest
from qa_helpers import (
    changed,
    interior,
    overprinted,
    printed,
    quality,
    rearranged,
    redrawn,
    small_book,
    small_interior,
    text,
)

from puzzlepress.interior.model import LetterGrid
from puzzlepress.qa.expected import Kind, expected_book
from puzzlepress.qa.pages import read_book


def reading_of(pdf, project=None):
    return read_book(printed(pdf), expected_book(project or small_book()))


def count():
    return len(expected_book(small_book()).pages)


def test_a_finished_book_holds_every_page_in_order():
    reading = reading_of(small_interior())
    assert [p.expected.number for p in reading.pages] == list(range(1, count() + 1))
    assert not (reading.missing or reading.displaced or reading.repeated or reading.unknown)
    for page in reading.pages:
        assert page.absent == () and page.stray == ()
        assert (page.number is not None) == page.expected.numbered
        assert page.number is None or page.number.text == page.expected.label


@pytest.mark.parametrize("lost", [1, 2, 4, 6, 9, 10, 12, 13])
def test_a_lost_page_is_named(lost):
    order = [n for n in range(1, count() + 1) if n != lost]
    reading = reading_of(rearranged(small_interior(), order))
    assert [page.number for page in reading.missing] == [lost]
    assert not (reading.displaced or reading.repeated or reading.unknown)


def test_a_page_in_the_wrong_place_is_named_once():
    order = list(range(1, count() + 1))
    order[5], order[6] = order[6], order[5]
    reading = reading_of(rearranged(small_interior(), order))
    assert len(reading.displaced) == 1
    moved = reading.displaced[0]
    assert {moved.printed.number, moved.expected.number} == {6, 7}
    assert not (reading.missing or reading.repeated or reading.unknown)


def test_a_page_printed_twice_is_named():
    order = [*range(1, 8), 6, *range(8, count() + 1)]
    reading = reading_of(rearranged(small_interior(), order))
    assert [(p.printed.number, p.expected.number) for p in reading.repeated] == [(8, 6)]
    assert not (reading.missing or reading.displaced or reading.unknown)


def test_an_accidental_blank_page_is_unknown_not_a_shift():
    order = [*range(1, 8), None, *range(8, count() + 1)]
    reading = reading_of(rearranged(small_interior(), order))
    assert [page.printed.number for page in reading.unknown] == [8]
    assert not (reading.missing or reading.displaced or reading.repeated)


def test_a_page_from_another_book_is_unknown():
    foreign = overprinted(
        rearranged(small_interior(), [None]), 1, lambda c: text(c, 100, 400, "Chapter Nine")
    )
    import io

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    ours, theirs = PdfReader(io.BytesIO(small_interior())), PdfReader(io.BytesIO(foreign))
    for page in [*ours.pages[:3], theirs.pages[0], *ours.pages[3:]]:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    reading = reading_of(buffer.getvalue())
    assert [page.printed.number for page in reading.unknown] == [4]
    assert not (reading.missing or reading.displaced or reading.repeated)


def test_text_the_page_lacks_and_text_the_source_lacks_are_told_apart():
    project = changed(
        small_book(),
        lambda data: data["composition"]["front_matter"][2].update(text="Find every hidden word."),
    )
    page = reading_of(small_interior(), project).pages[2]
    assert page.expected.name == "“How to Play”"
    assert page.absent == ("Find every hidden word.",)
    assert [cell.text for cell in page.stray] == ["Find every word."]


def test_a_puzzle_page_gives_up_its_words_number_and_reference():
    reading = reading_of(small_interior())
    page = next(p for p in reading.pages if p.expected.kind is Kind.PUZZLE)
    puzzle = expected_book(small_book()).puzzles[0]
    assert sorted(cell.text for cell in page.words) == sorted(puzzle.words)
    answers = expected_book(small_book()).page_of(Kind.SOLUTIONS, 1)
    assert page.reference == answers.label
    assert len(page.printed.grids) == 1


def test_answers_are_read_with_the_puzzle_their_caption_names():
    book = expected_book(small_book())
    reading = reading_of(small_interior())
    answers = [answer for page in reading.pages for answer in page.answers]
    assert [answer.puzzle for answer in answers] == [1, 2, 3, 4]
    for answer in answers:
        assert answer.reference == book.page_of(Kind.PUZZLE, answer.puzzle).label
        assert len(answer.grid.marks) == len(book.puzzles[answer.puzzle - 1].words)


def test_a_missing_word_does_not_hide_which_puzzle_the_page_holds():
    project = changed(
        small_book(),
        lambda data: data["word_search"]["puzzles"][1]["target_ids"].append("reef"),
    )
    reading = reading_of(small_interior(), project)
    page = next(p for p in reading.pages if p.expected.puzzles == (2,))
    assert page.absent_words == ("REEF",)
    assert not (reading.missing or reading.unknown)


def test_a_damaged_puzzle_page_is_not_taken_for_its_divider():
    """The divider asks only for the theme, which every puzzle of the theme prints too."""

    def blank_rows(page, element):
        if page.number != 9 or not isinstance(element, LetterGrid):
            return element
        return replace(element, rows=tuple("Q" * len(row) for row in element.rows))

    project = small_book()
    reading = read_book(printed(redrawn(project, blank_rows)), expected_book(project))
    assert [page.name for page in reading.missing] == []
    assert reading.pages[8].expected.name == "puzzle 3, “Puzzle 3”"


def title_of_the_second_puzzle(title):
    return changed(
        small_book(),
        lambda data: data["word_search"]["puzzles"][1].update(title=title),
    )


def test_a_title_with_joined_letters_is_read_as_its_letters():
    """“ﬁ” and “ﬂ” are one character in the source and two letters on the page."""
    book = title_of_the_second_puzzle("The ﬂag and the ﬁnd")
    report = quality(interior(book), book)
    assert report.errors == 0, [p for check in report.checks for p in check.problems]


def test_a_title_that_is_the_number_of_its_own_page_is_not_a_page_number():
    def mutate(data):
        data["composition"]["puzzles"]["dividers"] = {
            "themes": [{"theme": "Shore", "title": "5"}, {"theme": "Harbour", "title": "8"}]
        }

    book = changed(small_book(), mutate)
    report = quality(interior(book), book)
    assert report.errors == 0, [p for check in report.checks for p in check.problems]
