"""Every interior style option prints on every page size the engine offers.

Laying out a small book takes milliseconds, so each option is tried by itself on all of
them. The book's texts are of ordinary length: an option that cannot hold them is a
defect of the option, not of the book.
"""

import pytest

from puzzlepress.interior.design import resolve_design
from puzzlepress.interior.engine import layout_interior
from puzzlepress.interior.images import InteriorPhotos
from puzzlepress.interior.issues import InteriorError
from puzzlepress.interior.model import Panel, Rule, TextLine
from puzzlepress.interior.spec import PROFILES
from puzzlepress.interior.validation import validate_layout
from puzzlepress.print_config import TRIM_NAMES
from puzzlepress.publication import PageKind, build_publication
from tests.helpers import demo_variant

PARAGRAPH = (
    "A harbour is never quiet. Ropes creak, gulls argue over the morning's catch, and the "
    "tide lifts every boat a little at a time until even the heaviest barge is afloat. "
    "These puzzles follow a day by the water, from the first ferry to the last lantern."
)

OPTIONS = [
    *({"theme": name} for name in ("racing_orange", "classic_garage", "editorial_minimal")),
    *({"theme": name} for name in ("high_contrast", "ink_saver")),
    *({"layout": name} for name in ("bold_header", "clean_minimal", "large_readability")),
    *({"banner": name} for name in ("rule", "outline", "solid")),
    *({"background": name} for name in ("header_band", "frame")),
    *({"motif": name} for name in ("stripes", "chevrons")),
    *({"density": name} for name in ("compact", "spacious")),
    *(
        {"folio": place, "folio_style": style}
        for place in ("center", "outside")
        for style in ("plain", "rule", "outline")
    ),
    *({"title_page": {"layout": name}} for name in ("editorial", "color_block", "framed")),
    *({"title_page": {"title_size": size}} for size in (18, 40)),
    *({"dividers": {"layout": name}} for name in ("framed", "band")),
    *(
        {"puzzle_pages": page}
        for page in (
            {"header_align": "left"},
            {"title_size": 30},
            {"theme_label": False},
            {"header_rule": True},
            {"grid_frame": 3},
            {"word_size": 16},
            {"word_columns": 2},
            {"word_rule": True},
            {"word_position": "above"},
            {"word_align": "center"},
            {"word_weight": "bold"},
            {"letter_scale": "large"},
            {"puzzle_number": True, "answer_reference": "Solution on page {page}"},
        )
    ),
    {"solution_pages": {"caption_size": 12, "mark_width": 2, "page_label": "page {page}"}},
]


def book(style, text=PARAGRAPH):
    def mutate(data):
        for profile in data["word_search"]["profiles"]:
            profile["width"] = profile["height"] = 8
        for number, puzzle in enumerate(data["word_search"]["puzzles"]):
            puzzle["theme"] = "Shore" if number < 2 else "Harbour"
        data["composition"]["puzzles"] = {
            "start": "any",
            "dividers": {
                "start": "any",
                "themes": [
                    {"theme": "Shore", "title": "Along the Shore", "text": text},
                    {"theme": "Harbour", "title": "In the Harbour", "text": "Boats and quays."},
                ],
            },
        }
        data["composition"]["running_heads"] = {}
        data["interior"] = {"version": 2, **style}

    return demo_variant(mutate, puzzles=4)


def pages(style, trim, text=PARAGRAPH):
    """The laid-out pages, or a failure that names what the layout refused."""
    project = book(style, text)
    report, plan = build_publication(project)
    layout = layout_interior(
        plan,
        report,
        PROFILES[f"paperback-{trim}"],
        resolve_design(project.interior),
        InteriorPhotos(),
    )
    assert validate_layout(layout, plan, report) == ()
    return layout.pages


@pytest.fixture(scope="module")
def planned():
    return build_publication(book({}))  # A style never changes the plan.


@pytest.mark.parametrize("style", OPTIONS, ids=str)
def test_every_option_prints_on_every_page_size(planned, style):
    report, plan = planned
    design = resolve_design(book(style).interior)
    refused = {}
    for trim in TRIM_NAMES:
        spec = PROFILES[f"paperback-{trim}"]
        try:
            layout = layout_interior(plan, report, spec, design, InteriorPhotos())
            found = validate_layout(layout, plan, report)
        except InteriorError as error:
            found = error.issues
        if found:
            refused[trim] = sorted({f"{i.code} {i.region or ''} {i.message}" for i in found})
    assert refused == {}


def _all(page, kind, role):
    return [e for e in page.elements if isinstance(e, kind) and e.role == role]


@pytest.mark.parametrize("trim", ["5x8", "8.5x11"])
def test_a_ruled_page_number_at_the_outer_edge_starts_its_rule_there(trim):
    for page in pages({"folio": "outside", "folio_style": "rule"}, trim):
        if page.folio is None:
            continue
        (rule,), (number,) = _all(page, Rule, "folio_rule"), _all(page, TextLine, "folio")
        content = page.frame.content
        edge = (rule.x2, content.right) if page.frame.recto else (rule.x1, content.x)
        assert edge[0] == pytest.approx(edge[1])
        assert rule.x2 - rule.x1 == pytest.approx(24)
        assert rule.y1 > number.bounds.top


def dividers(style, trim, text=PARAGRAPH):
    return [p for p in pages(style, trim, text) if p.kind == PageKind.DIVIDER]


def test_text_keeps_clear_of_the_frame_of_a_divider():
    for page in dividers({"dividers": {"layout": "framed"}}, "6x9"):
        (frame,) = _all(page, Panel, "divider_frame")
        for line in (e for e in page.elements if isinstance(e, TextLine)):
            assert line.bounds.x >= frame.box.x + 24 and line.bounds.right <= frame.box.right - 24


def test_framed_dividers_that_already_printed_keep_their_lines():
    """The narrower lines are for a book that could not be printed, on all its dividers."""
    short = "The ferry leaves at eight and every seat is taken long before."
    kept = dividers({"dividers": {"layout": "framed"}}, "6x9", short)
    plain = dividers({}, "6x9", short)
    for framed, centred in zip(kept, plain, strict=True):
        lines = [
            [e.text for e in page.elements if isinstance(e, TextLine)] for page in (framed, centred)
        ]
        assert lines[0] == lines[1]


@pytest.mark.parametrize(
    ("style", "role", "share"),
    [
        ({"title_page": {"layout": "color_block"}}, "title_block", 0.42),
        ({"dividers": {"layout": "band"}}, "divider_band", 0.34),
    ],
    ids=["title", "divider"],
)
def test_a_tinted_block_grows_only_when_its_title_needs_more(style, role, share):
    def block(trim):
        page = next(p for p in pages(style, trim) if _all(p, Panel, role))
        (panel,) = _all(page, Panel, role)
        body = page.frame.content.height - 24  # The page number keeps the last 24 points.
        return page, panel, share * body

    page, panel, usual = block("8.5x11")
    assert panel.box.height == pytest.approx(usual)
    page, panel, usual = block("8.25x6" if role == "divider_band" else "5x8")
    assert panel.box.height > usual
    inside = [e for e in page.elements if isinstance(e, TextLine) and e.gray == 1.0]
    assert inside and all(line.bounds.y >= panel.box.y + 11.9 for line in inside)
    outside = [e for e in page.elements if isinstance(e, TextLine) and e.gray == 0.0]
    assert all(line.bounds.top <= panel.box.y for line in outside)


@pytest.mark.parametrize("trim", ["5x8", "8.25x6", "8.5x11"])
def test_a_framed_title_page_leaves_room_for_its_page_number(trim):
    def mutate(data):
        data["composition"]["page_numbers"] = {"show_front_matter": True}
        data["interior"] = {"version": 2, "title_page": {"layout": "framed"}}

    project = demo_variant(mutate, puzzles=4)
    report, plan = build_publication(project)
    design = resolve_design(project.interior)
    layout = layout_interior(plan, report, PROFILES[f"paperback-{trim}"], design, InteriorPhotos())
    assert validate_layout(layout, plan, report) == ()
    (frame,) = _all(layout.pages[0], Panel, "title_frame")
    assert layout.pages[0].folio is not None
    (number,) = _all(layout.pages[0], TextLine, "folio")
    assert frame.box.y > number.bounds.top


def test_a_divider_that_is_too_full_names_what_to_shorten():
    with pytest.raises(InteriorError) as caught:
        pages({"dividers": {"layout": "framed"}}, "8.25x6", text="Ropes\n" * 90)
    assert "Shorten its text" in str(caught.value)
