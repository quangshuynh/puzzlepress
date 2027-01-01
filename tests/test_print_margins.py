"""Margins an author sets in `print.margins`: limits, layout, identity and currency."""

import json
from pathlib import Path

import pytest

from puzzlepress.cli import main
from puzzlepress.cover.build import CoverError, read_interior_facts
from puzzlepress.identity import build_identity
from puzzlepress.interior import build_interior, write_interior
from puzzlepress.interior.spec import (
    KDP,
    MIN_CONTENT_EXTENT,
    PROFILES,
    book_spec,
    inches,
    to_inches,
    validate_print_spec,
)
from puzzlepress.preflight import preflight_interior, read_interior_artifacts
from puzzlepress.print_config import (
    MIN_INSIDE_MARGIN,
    MIN_LIVE_AREA,
    MIN_MARGIN,
    MIN_MARGIN_WITH_BLEED,
    PageMargins,
    PrintSettings,
)
from puzzlepress.project import load_project
from puzzlepress.qa.reader import open_book
from puzzlepress.studio.service import coloring_page_geometry
from puzzlepress.validation import validate_project
from puzzlepress.yaml_io import dump_project
from tests.coloring_helpers import composed_coloring_book
from tests.qa_helpers import small_book

LETTER = "paperback-8.5x11"
WIDE = {"inside": 1, "outside": 0.625, "top": 0.75, "bottom": 0.875}


def printing(margins, profile=LETTER):
    return {"profile": profile, "margins": margins}


def issues(margins, profile=LETTER):
    data = small_book().to_dict() | {"print": printing(margins, profile)}
    return [(i.path, i.code) for i in validate_project(data).issues]


def message(margins, profile=LETTER):
    data = small_book().to_dict() | {"print": printing(margins, profile)}
    (issue,) = validate_project(data).issues
    return issue.message


def book(margins=None, profile=LETTER):
    chosen = {"profile": profile} if margins is None else printing(margins, profile)
    return validate_project(small_book().to_dict() | {"print": chosen}).require_project()


def saved(tmp_path: Path, project) -> Path:
    folder = tmp_path / "book"
    folder.mkdir(exist_ok=True)
    (folder / "book.yaml").write_text(dump_project(project), encoding="utf-8")
    return folder


# ------------------------------------------------------------------ the setting


def test_the_smallest_margins_are_kdps():
    assert inches(MIN_MARGIN) == KDP.min_outside_margin
    assert inches(MIN_MARGIN_WITH_BLEED) == KDP.min_outside_margin_with_bleed
    assert inches(MIN_INSIDE_MARGIN) == KDP.gutter_table[0][1]
    assert inches(MIN_LIVE_AREA) == MIN_CONTENT_EXTENT


def test_margins_are_kept_as_written_and_only_when_set():
    project = book({"inside": 0.875, "top": 1})
    assert project.printing == PrintSettings(LETTER, PageMargins(inside=0.875, top=1.0))
    assert project.to_dict()["print"] == printing({"inside": 0.875, "top": 1.0})
    assert validate_project(project.to_dict()).require_project() == project
    assert "margins" not in book().to_dict()["print"]
    # An empty group is the same book as none.
    assert book({}) == book()


@pytest.mark.parametrize(
    ("margins", "expected"),
    [
        ({"gutter": 0.5}, [("print.margins.gutter", "unknown_field")]),
        ({"inside": "0.5"}, [("print.margins.inside", "number")]),
        ({"inside": True}, [("print.margins.inside", "number")]),
        ({"top": float("nan")}, [("print.margins.top", "number")]),
        ({"top": 10**400}, [("print.margins.top", "number")]),
        ({"top": 0.6251}, [("print.margins.top", "decimals")]),
        ({"outside": 0.249}, [("print.margins.outside", "margin_too_small")]),
        ({"top": 0.2, "bottom": 0}, [
            ("print.margins.top", "margin_too_small"),
            ("print.margins.bottom", "margin_too_small"),
        ]),
        ({"inside": 0.3}, [("print.margins.inside", "margin_too_small")]),
        ({"inside": 3, "outside": 2.75}, [("print.margins", "live_area_too_small")]),
        ({"top": 8.5}, [("print.margins", "live_area_too_small")]),
        ([0.5], [("print.margins", "type")]),
    ],
)  # fmt: skip
def test_margins_are_checked_when_the_source_is(margins, expected):
    assert issues(margins) == expected


def test_messages_say_what_kdp_needs_and_what_is_left():
    assert message({"outside": 0.2}) == (
        "The outside margin is 0.2 in. KDP needs at least 0.25 in."
    )
    assert message({"inside": 0.3}) == (
        "The inside margin is 0.3 in. KDP needs at least 0.375 in, and more in a book of over "
        "150 pages."
    )
    assert message({"inside": 3, "outside": 2.75}) == (
        "These margins leave 2.75 x 9.75 in of the 8.5 x 11 in page. Pages need at least 3 x 3 in."
    )


def test_a_smaller_page_reaches_the_limit_sooner():
    margins = {"inside": 1.25, "outside": 0.8}
    assert issues(margins) == []
    assert issues(margins, "paperback-5x8") == [("print.margins", "live_area_too_small")]


def test_full_bleed_needs_wider_margins(tmp_path):
    data = load_project(composed_coloring_book(tmp_path, 1)).project.to_dict()
    with_margins = printing({"outside": 0.3}, "paperback-8.5x11-bleed")
    (issue,) = validate_project(data | {"print": with_margins}).issues
    assert (issue.path, issue.code) == ("print.margins.outside", "margin_too_small")
    assert "0.375 in" in issue.message and "bleed" in issue.message
    without = validate_project(data | {"print": printing({"outside": 0.3})})
    assert without.issues == ()


# ------------------------------------------------------------------ the pages


def test_margins_replace_only_the_sides_that_are_set():
    plain = PROFILES[LETTER]
    assert book_spec(None) == plain and book_spec(book().printing) == plain
    spec = book_spec(book({"inside": 0.875, "top": 0.7}).printing)
    assert spec.margins.inside == 63 and spec.margins.top == 50.4  # Not 50.39999999999999.
    assert (spec.margins.outside, spec.margins.bottom) == (36, 45)
    # A book built with another profile before it chose its own: that profile as it is.
    other = book_spec(book(WIDE).printing, "paperback-6x9")
    assert other == PROFILES["paperback-6x9"]


def test_a_book_prints_inside_its_own_margins(tmp_path):
    project = book(WIDE)
    source = saved(tmp_path, project)
    out = tmp_path / "out"
    assert main(["book", "build", str(source), "--output", str(out)]) == 0
    recorded = json.loads((out / "interior.json").read_text(encoding="utf-8"))["print_profile"]
    assert recorded["profile_id"] == LETTER
    assert recorded["margins"] == {"inside": 72, "outside": 45, "top": 54, "bottom": 63}
    quality = json.loads((out / "quality-report.json").read_text(encoding="utf-8"))
    (margins,) = [check for check in quality["checks"] if check["id"] == "margins"]
    assert margins["outcome"] == "passed" and margins["problems"] == []
    with open_book((out / "interior.pdf").read_bytes()) as pdf:
        for number in range(1, pdf.page_count + 1):
            page = pdf.page(number)
            boxes = [glyph.ink for glyph in page.glyphs if glyph.char.strip()]
            if not boxes:
                continue
            left, right = (72, 612 - 45) if number % 2 else (45, 612 - 72)
            assert min(b.left for b in boxes) >= left - 0.5
            assert max(b.right for b in boxes) <= right + 0.5
            assert min(b.bottom for b in boxes) >= 63 - 0.5
            assert max(b.top for b in boxes) <= 792 - 54 + 0.5


def test_a_gutter_too_narrow_for_the_page_count_stops_the_build(production_book, tmp_path):
    """0.375 in is enough up to 150 pages; nothing is widened for the author."""
    from puzzlepress.interior.engine import page_count_checks

    spec = book_spec(book({"inside": 0.375}).printing)
    assert page_count_checks(spec, 150)[0] == ()
    (issue,) = page_count_checks(spec, 151)[0]
    assert (issue.code, issue.region) == ("gutter_too_small", "print.margins.inside")
    assert (issue.actual, issue.required) == ("0.375 in", "0.5 in")


# ------------------------------------------------------------------ what follows from them


def test_margins_are_part_of_what_was_built(tmp_path):
    narrow, wide = book(), book(WIDE)
    assert build_identity(narrow) != build_identity(wide)
    source = tmp_path / "source"
    source.mkdir()
    out = tmp_path / "out"
    write_interior(build_interior(wide, book_spec(wide.printing), source), out, source)
    artifacts = read_interior_artifacts(out)
    current = preflight_interior(wide, artifacts, source_directory=source).report
    assert current.structurally_valid
    # The cover is sized from this interior and accepts it as current.
    assert read_interior_facts(out, wide).page_count == 13
    # Changing them makes the built interior, and so the cover, out of date.
    later = book(WIDE | {"top": 0.8})
    stale = preflight_interior(later, artifacts, source_directory=source).report
    failed = {finding.rule.code for finding in stale.findings}
    assert {"source_current", "print_profile_current"} <= failed
    (margins,) = [f for f in stale.findings if f.rule.code == "print_profile_current"]
    assert margins.message == "The book's margins changed after this interior was built."
    assert margins.measure.actual == "1 / 0.625 / 0.75 / 0.875 in"
    assert margins.measure.required == "1 / 0.625 / 0.8 / 0.875 in"
    with pytest.raises(CoverError) as error:
        read_interior_facts(out, later)
    assert error.value.issues[0].code == "interior_stale"


def test_coloring_pages_outline_the_books_own_margins(tmp_path):
    data = load_project(composed_coloring_book(tmp_path, 1)).project.to_dict()
    project = validate_project(data | {"print": printing(WIDE)}).require_project()
    live = coloring_page_geometry(project)["sides"]["recto"]["live"]
    assert live["x"] == 72 and round(612 - live["x"] - live["width"], 3) == 45


def test_a_saved_book_reports_its_margins(tmp_path, capsys):
    source = saved(tmp_path, book({"outside": 0.2 + 0.05}))
    assert load_project(source).project.printing.margins == PageMargins(outside=0.25)
    assert main(["book", "build", str(source), "--output", str(tmp_path / "out")]) == 0
    assert "margins 0.75 / 0.25 / 0.625 / 0.625 in" in capsys.readouterr().out
    assert to_inches(18) == 0.25


def test_margins_that_leave_exactly_three_inches_build_as_they_validate():
    margins = {"inside": 0.382, "outside": 2.618}
    assert issues(margins) == []
    spec = book_spec(PrintSettings("paperback-6x9", PageMargins(**margins)))
    assert validate_print_spec(spec) == ()
