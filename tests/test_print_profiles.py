"""The added paperback profiles: KDP sizes, shared margins, real builds on each trim."""

from pathlib import Path

import pytest
from coloring_helpers import composed_coloring_book
from qa_helpers import PAGES, interior, quality, small_book

from puzzlepress.cover.geometry import cover_geometry
from puzzlepress.interior import PROFILES, InteriorError, build_interior, write_interior
from puzzlepress.interior.design import CLASSIC
from puzzlepress.interior.engine import answer_fits
from puzzlepress.interior.spec import (
    KDP,
    SUPPORTED_TRIMS,
    Margins,
    Paper,
    inches,
    validate_print_spec,
)
from puzzlepress.preflight import preflight_interior, read_interior_artifacts
from puzzlepress.project import load_project
from puzzlepress.publication import PageKind
from tests.helpers import DEMO

# KDP "Set Trim Size, Bleed, and Margins", read 2026-12-22: the most pages of black ink
# on white and on cream paper for every trim on the standard paperback list.
KDP_TABLE = {
    "5x8": (828, 776),
    "5.06x7.81": (828, 776),
    "5.25x8": (828, 776),
    "5.5x8.5": (828, 776),
    "6x9": (828, 776),
    "6.14x9.21": (828, 776),
    "6.69x9.61": (828, 776),
    "7x10": (828, 776),
    "7.44x9.69": (828, 776),
    "7.5x9.25": (828, 776),
    "8x10": (828, 776),
    "8.25x6": (800, 750),
    "8.25x8.25": (800, 750),
    "8.5x8.5": (590, 550),
    "8.5x11": (590, 550),
    "8.27x11.69": (780, 730),
}
FIRST = ["paperback-6x9", "paperback-8x10", "paperback-8.5x8.5"]  # Interval 7.
BLEED = [pid for pid in PROFILES if PROFILES[pid].bleed]


def test_every_standard_kdp_paperback_size_is_offered_on_white_and_cream_paper() -> None:
    assert SUPPORTED_TRIMS[0].name == "8.5x11"  # The default, and the covers' reference.
    assert {t.name for t in SUPPORTED_TRIMS} == set(KDP_TABLE)
    for name, most in KDP_TABLE.items():
        width, height = (round(inches(float(side)), 4) for side in name.split("x"))
        for suffix, paper, pages in (
            ("", Paper.WHITE, most[0]),
            ("-cream", Paper.CREAM, most[1]),
        ):
            spec = PROFILES[f"paperback-{name}{suffix}"]
            assert (spec.trim.width, spec.trim.height, spec.paper) == (width, height, paper)
            assert spec.ink.value == "black" and not spec.bleed
            assert validate_print_spec(spec) == ()
            assert KDP.trim_supported(width, height)
            assert KDP.max_pages_for(name, paper) == pages
            # KDP's gutter for up to 700 pages, whatever the size.
            assert spec.margins.inside == inches(0.75)


def test_the_first_profiles_are_unchanged() -> None:
    """Books already built on them keep their identity."""
    letter = PROFILES["paperback-8.5x11"]
    assert (letter.profile_version, letter.margins) == (
        2,
        Margins(inches(0.75), inches(0.5), inches(0.625), inches(0.625)),
    )
    for pid in FIRST:
        top = inches(0.5 if pid == "paperback-6x9" else 0.625)
        assert PROFILES[pid].profile_version == 1
        assert PROFILES[pid].margins == Margins(inches(0.75), inches(0.5), top, top)


@pytest.mark.parametrize("trim", KDP_TABLE)
def test_a_whole_book_prints_cleanly_on_every_size(trim: str) -> None:
    """Built, then read back page by page by the independent checks."""
    book = small_book()
    letter = quality(interior(book), book)
    report = quality(interior(book, f"paperback-{trim}"), book, f"paperback-{trim}")
    assert report.page_count == PAGES and report.errors == 0
    # Only what the book itself says on any page size: too short, no list of words to
    # keep out, two words used three times.
    said = [[p.message for check in r.checks for p in check.problems] for r in (letter, report)]
    if trim == "8.25x6":  # The one landscape page: its height sets the size of a grid.
        assert said[1].pop() == "Grid letters are only 11 pt in puzzles 2 and 4."
    assert said[0] == said[1] and len(said[1]) == 3


def test_a_build_records_the_page_size_in_whole_hundredths() -> None:
    """7.81 in is 562.32 pt, never 562.3199999999999 pt or 7.8100000000000005 in."""
    build = build_interior(small_book(), PROFILES["paperback-5.06x7.81-cream"])
    size = {"name": "5.06x7.81", "width_in": 5.06, "height_in": 7.81, "bleed": False}
    assert build.manifest["trim"] == size
    assert (build.layout.spec.trim.width, build.layout.spec.trim.height) == (364.32, 562.32)
    for trim in SUPPORTED_TRIMS:
        assert "x".join(f"{side!r}".removesuffix(".0") for side in trim.inches) == trim.name


def test_a_landscape_page_sets_its_answers_side_by_side() -> None:
    fits = {
        trim: {
            fit.per_page: (fit.columns, fit.rows)
            for fit in answer_fits(PROFILES[f"paperback-{trim}"], CLASSIC, ((10, 10),), "Answers")
        }
        for trim in ("8.25x6", "8.5x8.5", "6x9")
    }
    assert fits["8.25x6"] == {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 8: (4, 2)}
    assert fits["8.5x8.5"] == fits["6x9"] == {1: (1, 1), 2: (1, 2), 4: (2, 2), 6: (2, 3), 8: (2, 4)}


@pytest.mark.parametrize("pid", [p + paper for p in FIRST for paper in ("", "-cream")])
def test_word_search_builds_and_passes_structural_checks(pid: str, tmp_path: Path) -> None:
    project = load_project(DEMO).project
    build = build_interior(project, PROFILES[pid], DEMO)
    write_interior(build, tmp_path, DEMO)
    result = preflight_interior(
        project, read_interior_artifacts(tmp_path), build, source_directory=DEMO
    )
    assert result.report.structurally_valid
    # The demo is short; its only KDP error is the 24-page minimum, as on 8.5 x 11.
    errors = {f.rule for f in result.report.findings if f.severity.value == "error"}
    assert {getattr(r, "code", r) for r in errors} <= {"kdp_minimum_page_count"}
    spec = PROFILES[pid]
    assert all(page.frame.trim.width == spec.trim.width for page in build.layout.pages)


@pytest.mark.parametrize("pid", [*FIRST, "paperback-5x8", "paperback-8.25x6"])
def test_coloring_keeps_parity_and_lossless_art_on_each_trim(pid: str, tmp_path: Path) -> None:
    book = composed_coloring_book(tmp_path / "book", 2, size=(1088, 1463))
    project = load_project(book).project
    build = build_interior(project, PROFILES[pid], book)
    out = tmp_path / "out"
    write_interior(build, out, book)
    result = preflight_interior(project, read_interior_artifacts(out), build, source_directory=book)
    assert result.report.structurally_valid
    passed = {r.rule.code: r.outcome.value for r in result.report.results}
    for rule in ("coloring_art_placement", "coloring_page_parity", "coloring_image_integrity"):
        assert passed.get(rule) == "passed", (rule, passed.get(rule))
    art = [p for p in build.plan.pages if p.kind is PageKind.COLORING]
    assert art and all(p.index % 2 == 1 for p in art)


@pytest.mark.parametrize("trim", SUPPORTED_TRIMS, ids=lambda t: t.name)
def test_cover_wraps_every_supported_trim(trim) -> None:  # type: ignore[no-untyped-def]
    geometry = cover_geometry(120, trim.width, trim.height, Paper.WHITE)
    assert geometry.front.width == trim.width and geometry.front.height == trim.height
    assert geometry.media.width == pytest.approx(
        2 * inches(0.125) + 2 * trim.width + inches(120 * 0.002252)
    )


def test_every_trim_and_paper_has_a_full_bleed_profile_for_coloring_only() -> None:
    """Interval 9: a -bleed twin of each no-bleed profile (same trim, paper, margins);
    word-search builds refuse them with the reason; the no-bleed profiles are unchanged."""
    assert len(BLEED) == 2 * len(KDP_TABLE) == len(PROFILES) / 2
    for pid in BLEED:
        spec = PROFILES[pid]
        twin = PROFILES[pid.removesuffix("-bleed")]
        assert (spec.trim, spec.paper, spec.margins) == (twin.trim, twin.paper, twin.margins)
        assert not twin.bleed and "no bleed" in twin.description
        assert "full bleed" in spec.description and validate_print_spec(spec) == ()
        assert min(spec.margins.outside, spec.margins.top, spec.margins.bottom) >= (
            KDP.min_outside_margin_with_bleed
        )
    project = load_project(DEMO).project
    with pytest.raises(InteriorError) as raised:
        build_interior(project, PROFILES["paperback-8.5x11-bleed"], DEMO)
    assert raised.value.issues[0].code == "unsupported_bleed_configuration"
