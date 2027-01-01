"""An optional contents page: what it lists, where that is, and how it is checked."""

from dataclasses import replace

import pytest
from coloring_helpers import composed_coloring_book
from helpers import DEMO
from qa_helpers import changed, interior, problems, quality, redrawn, small_book

from puzzlepress import build_identity, dump_project, load_project, parse_project, validate_project
from puzzlepress.book_cli import describe
from puzzlepress.coloring.plan import verify_coloring_plan
from puzzlepress.engines.registry import engine_for
from puzzlepress.interior import InteriorError, layout_interior
from puzzlepress.interior.model import TextLine
from puzzlepress.interior.spec import PAPERBACK_LETTER, print_profile
from puzzlepress.interior.validation import validate_layout
from puzzlepress.publication import ContentsEntry, PageKind, build_publication
from puzzlepress.publication_verification import verify_publication_plan

CONTENTS = {"kind": "contents", "title": "Contents"}


def listing(**changes):
    """`small_book` with a contents page after its copyright page."""

    def add(data):
        data["composition"]["front_matter"].insert(2, dict(CONTENTS))
        for path, value in changes.items():
            node = data
            *parents, leaf = path.split("__")
            for key in parents:
                node = node[int(key) if key.isdigit() else key]
            node[leaf] = value

    return changed(small_book(), add)


def planned(project):
    report, plan = build_publication(project)
    verification = verify_publication_plan(plan, project, report)
    assert verification.valid, verification.issues
    return report, plan


def entries(plan):
    page = next(p for p in plan.pages if p.kind is PageKind.CONTENTS)
    return [(entry.title, entry.page) for entry in page.contents]


def issues(data):
    return {(issue.path, issue.code) for issue in validate_project(data).issues}


# ---------------------------------------------------------------- source


def test_a_contents_page_is_front_matter_with_a_heading():
    project = listing()
    assert parse_project(dump_project(project)) == project
    data = project.to_dict()
    assert data["composition"]["front_matter"][2] == CONTENTS
    data["composition"]["front_matter"][2] = {"kind": "contents", "text": "No."}
    path = "composition.front_matter.2"
    assert issues(data) == {(f"{path}.title", "text"), (f"{path}.text", "unknown_field")}
    data = project.to_dict()
    data["composition"]["back_matter"].append(dict(CONTENTS))
    assert ("composition.back_matter.1.kind", "kind") in issues(data)


def test_a_book_without_a_contents_page_keeps_its_identity_and_plan():
    project = load_project(DEMO).project
    _, plan = planned(project)
    assert all("contents" not in page for page in plan.to_dict()["pages"])
    assert build_identity(listing()) != build_identity(small_book())


def test_a_listed_theme_must_have_its_puzzles_together():
    data = listing().to_dict()
    del data["composition"]["puzzles"]["dividers"]
    puzzles = data["word_search"]["puzzles"]
    assert issues(data) == set()
    puzzles[1]["theme"], puzzles[2]["theme"] = puzzles[2]["theme"], puzzles[1]["theme"]
    # One cause is one problem, at the page that asks for it, however many themes return.
    assert issues(data) == {("composition.front_matter.2", "themes_not_contiguous")}
    (issue,) = validate_project(data).issues
    assert issue.message == (
        "A contents page needs each theme's puzzles together, but 'Shore' comes back at "
        "puzzle 3, the first of 2 such places. Put them together in the puzzle order, or "
        "remove the contents page."
    )
    data["composition"]["puzzles"]["dividers"] = {"start": "any", "themes": []}
    assert issues(data) == {("composition.puzzles.dividers", "themes_not_contiguous")}
    del data["composition"]["puzzles"]["dividers"], data["composition"]["front_matter"][2]
    assert issues(data) == set()


# ---------------------------------------------------------------- plan


def test_it_lists_every_titled_part_that_follows_it():
    _, plan = planned(listing())
    assert entries(plan) == [
        ("How to Play", 4),
        ("The Shore", 5),
        ("Harbour", 8),
        ("Solutions", 11),
        ("Thanks", 13),
    ]
    page = plan.pages[2]
    assert page.matter.title == "Contents"
    assert page.to_dict()["contents"][1] == {"title": "The Shore", "page": 5}


def test_what_stands_before_it_is_not_listed():
    project = changed(
        small_book(),
        lambda data: data["composition"]["front_matter"].append(dict(CONTENTS)),
    )
    _, plan = planned(project)
    assert entries(plan)[0] == ("The Shore", 5)


@pytest.mark.parametrize("layout", ["single", "spread"])
def test_without_dividers_a_theme_starts_at_its_first_puzzle_page(layout):
    def edit(data):
        del data["composition"]["puzzles"]["dividers"]
        data["composition"]["puzzles"] = {"start": "any", "layout": layout}

    _, plan = planned(changed(listing(), edit))
    found = dict(entries(plan))
    first = {"single": (5, 7), "spread": (6, 10)}[layout]
    assert (found["Shore"], found["Harbour"]) == first
    kind = PageKind.PUZZLE if layout == "single" else PageKind.PUZZLE_WORDS
    assert all(plan.pages[index - 1].kind is kind for index in first)


def test_omitted_solutions_are_not_listed():
    _, plan = planned(listing(composition__solutions={"placement": "omit"}))
    assert [title for title, _ in entries(plan)] == [
        "How to Play",
        "The Shore",
        "Harbour",
        "Thanks",
    ]


def test_a_coloring_book_lists_its_sections(tmp_path):
    source = composed_coloring_book(tmp_path / "book", 4)
    loaded = load_project(source)

    def edit(data):
        pages = data["coloring"]["pages"]
        data["coloring"]["pages"] = [
            {"divider": {"title": "By the Sea"}},
            *pages[:2],
            {"divider": {"title": "In the Woods"}},
            *pages[2:],
        ]
        data["composition"]["front_matter"] = [{"kind": "title_page"}, dict(CONTENTS)]
        data["composition"]["back_matter"] = [{"kind": "notes", "title": "Notes"}]

    project = changed(loaded.project, edit)
    engine = engine_for(project)
    content, plan = engine.build_publication(project, loaded.source_path.parent)
    assert engine.verify_publication(plan, project, content).valid
    assert entries(plan) == [("By the Sea", 3), ("In the Woods", 9), ("Notes", 15)]
    pages = list(plan.pages)
    pages[1] = replace(pages[1], contents=(ContentsEntry("By the Sea", 5), *pages[1].contents[1:]))
    broken = verify_coloring_plan(replace(plan, pages=tuple(pages)), project, content)
    assert [issue.code for issue in broken.issues] == ["contents"]

    data = project.to_dict()
    data["coloring"]["pages"] = [p for p in data["coloring"]["pages"] if "divider" not in p]
    data["composition"]["back_matter"] = []
    assert issues(data) == {("composition.front_matter.1", "nothing_to_list")}


@pytest.mark.parametrize(
    "edit",
    [
        lambda found: found[1:],
        lambda found: (found[1], found[0], *found[2:]),
        lambda found: (replace(found[0], page=5), *found[1:]),
        lambda found: (replace(found[0], title="Rules"), *found[1:]),
        lambda found: (*found[:-1], replace(found[-1], page=12)),
        lambda found: (*found, ContentsEntry("Contents", 3)),
    ],
    ids=["lost", "swapped", "wrong page", "renamed", "last wrong", "lists itself"],
)
def test_a_wrong_contents_page_fails_verification(edit):
    project = listing()
    report, plan = planned(project)
    pages = list(plan.pages)
    pages[2] = replace(pages[2], contents=edit(pages[2].contents))
    issues = verify_publication_plan(replace(plan, pages=tuple(pages)), project, report).issues
    assert {(issue.path, issue.code) for issue in issues} == {("pages.2.contents", "contents")}


def test_only_the_contents_page_lists_parts():
    project = small_book()
    report, plan = planned(project)
    pages = list(plan.pages)
    pages[2] = replace(pages[2], contents=(ContentsEntry("The Shore", 5),))
    issues = verify_publication_plan(replace(plan, pages=tuple(pages)), project, report).issues
    assert [(issue.path, issue.code) for issue in issues] == [("pages.2.contents", "contents")]


# ---------------------------------------------------------------- page


def rows(page):
    """(page number, title) as set; a wrapped title's lines are joined."""
    found = []
    for element in page.elements:
        if isinstance(element, TextLine) and element.role == "contents_page":
            found.append([element.text, ""])
        elif isinstance(element, TextLine) and element.role == "contents_title":
            found[-1][1] = f"{found[-1][1]} {element.text}".strip()
    return [tuple(row) for row in found]


def test_the_page_prints_each_number_beside_its_part():
    project = listing(
        composition__page_numbers={"scheme": "roman_front_matter", "show_front_matter": True}
    )
    report, plan = planned(project)
    layout = layout_interior(plan, report, PAPERBACK_LETTER)
    assert validate_layout(layout, plan, report) == ()
    page = layout.pages[2]
    assert rows(page) == [
        ("iv", "How to Play"),
        ("1", "The Shore"),
        ("4", "Harbour"),
        ("7", "Solutions"),
        ("9", "Thanks"),
    ]
    numbers = [e for e in page.elements if e.role == "contents_page"]
    titles = [e for e in page.elements if e.role == "contents_title"]
    assert len({round(e.bounds.right, 3) for e in numbers}) == 1
    assert len({e.x for e in titles}) == 1
    assert [e.baseline for e in numbers] == [e.baseline for e in titles]
    center = page.frame.content.x + page.frame.content.width / 2
    left = min(e.bounds.x for e in numbers)
    right = max(e.bounds.right for e in titles)
    assert (left + right) / 2 == pytest.approx(center)


def test_a_long_title_wraps_beside_its_number():
    long = "Tide pools, driftwood, shells and everything else that the winter storms leave behind"

    def edit(data):
        data["composition"]["puzzles"]["dividers"]["themes"][0]["title"] = long

    project = changed(listing(), edit)
    report, plan = planned(project)
    layout = layout_interior(plan, report, print_profile("paperback-5x8"))
    assert validate_layout(layout, plan, report) == ()
    page = layout.pages[2]
    assert rows(page)[1] == ("5", long)
    lines = [e for e in page.elements if e.role == "contents_title"]
    assert len(lines) > 5 and len({e.x for e in lines}) == 1


def many_themes(count):
    """`listing` with every puzzle repeated until the book has `count` themes."""

    def edit(data):
        first = data["word_search"]["puzzles"][0]
        data["word_search"]["puzzles"] = [
            {**first, "id": f"p{n}", "title": f"Puzzle {n}", "theme": f"Theme {n}"}
            for n in range(1, count + 1)
        ]
        data["composition"]["puzzles"] = {"start": "any"}

    return changed(listing(), edit)


def test_a_long_list_moves_closer_together_but_never_shrinks():
    def spacing(count):
        report, plan = planned(many_themes(count))
        page = layout_interior(plan, report, PAPERBACK_LETTER).pages[2]
        titles = [e for e in page.elements if e.role == "contents_title"]
        return titles[0].size, titles[0].baseline - titles[1].baseline

    size, wide = spacing(4)
    assert spacing(24)[0] == size and spacing(24)[1] < wide


def test_a_list_that_does_not_fit_one_page_is_refused():
    report, plan = planned(many_themes(40))
    with pytest.raises(InteriorError) as caught:
        layout_interior(plan, report, PAPERBACK_LETTER)
    (issue,) = caught.value.issues
    assert (issue.code, issue.page, issue.region) == ("contents_too_long", 3, "contents")
    assert "43 parts" in issue.message


def test_the_layout_check_notices_a_changed_entry():
    project = listing()
    report, plan = planned(project)
    layout = layout_interior(plan, report, PAPERBACK_LETTER)

    def altered(role, text):
        pages = list(layout.pages)
        elements = list(pages[2].elements)
        index = next(i for i, e in enumerate(elements) if e.role == role)
        elements[index] = replace(elements[index], text=text)
        pages[2] = replace(pages[2], elements=tuple(elements))
        return [i.code for i in validate_layout(replace(layout, pages=tuple(pages)), plan, report)]

    assert altered("contents_page", "9") == ["contents_mismatch"]
    assert altered("contents_title", "Rules") == ["contents_mismatch"]


# ---------------------------------------------------------------- the finished PDF


def test_the_finished_book_passes_the_independent_check():
    project = listing()
    report = quality(interior(project), project)
    assert report.errors == 0
    assert [problems(report, name) for name in ("page_order", "printed_text", "references")] == [
        [],
        [],
        [],
    ]
    plain = quality(interior(small_book()))
    followed = [r.check("references").summary.split()[0] for r in (plain, report)]
    assert int(followed[1]) - int(followed[0]) == 5


def drawn(role, before, after):
    """The finished book with one string of its contents page changed."""

    def edit(page, element):
        if getattr(element, "role", None) == role and getattr(element, "text", None) == before:
            return replace(element, text=after) if after else None
        return element

    project = listing()
    return quality(redrawn(project, edit), project)


def test_a_wrong_page_number_in_the_contents_is_found():
    report = drawn("contents_page", "8", "9")
    assert problems(report, "references") == [
        (3, "The contents page sends the reader to page 9 for “Harbour”, which starts on page 8.")
    ]
    report = drawn("contents_page", "8", None)
    assert problems(report, "references") == [
        (3, "The contents page gives no page number for “Harbour”, which starts on page 8.")
    ]


def test_a_part_missing_from_the_contents_is_found():
    report = drawn("contents_title", "Harbour", None)
    assert (3, "“Harbour” is not printed here.") in problems(report, "printed_text")


def test_the_command_line_names_the_parts_and_their_pages():
    _, plan = build_publication(listing())
    line = describe(plan.pages[2], plan)
    assert line == (
        "Contents: Contents | lists: How to Play (p. 4), The Shore (p. 5), Harbour (p. 8), "
        "Solutions (p. 11), Thanks (p. 13)"
    )


def test_a_title_with_a_space_that_does_not_break_is_listed():
    book = listing(composition__front_matter__3__title="Comment jouer\u00a0?")
    assert interior(book)
