"""Another grid for one puzzle, compared with the one it has; and for every unapproved puzzle."""

import pytest
from fastapi.testclient import TestClient

from puzzlepress import dump_project
from puzzlepress.creation import NewProject, create_project
from puzzlepress.studio.server import create_app
from tests.helpers import demo_variant

URL = "/api/projects/demo"


@pytest.fixture
def studio(tmp_path):
    book = tmp_path / "books" / "demo" / "book.yaml"
    book.parent.mkdir(parents=True)
    book.write_text(dump_project(demo_variant(puzzles=4)), encoding="utf-8")
    return TestClient(create_app(tmp_path / "books", tmp_path / "frontend")), book


def source(client):
    return client.get(URL).json()["source"]


def redraw(client, puzzle, variant, draft=None):
    body = {"source": draft or source(client), "puzzle": puzzle, "variant": variant}
    return client.post(f"{URL}/draft/redraw", json=body)


def grids(client, draft):
    report = client.post(f"{URL}/draft/preview", json={"source": draft}).json()
    return {p["id"]: p for p in report["report"]["puzzles"]}, report


def approve(client, *puzzles):
    for puzzle in puzzles:
        status = client.get(f"{URL}/reviews").json()
        identity = next(p for p in status["report"]["puzzles"] if p["puzzle"] == puzzle)["identity"]
        body = {
            "source_revision": status["source_revision"],
            "revision": status["revision"],
            "puzzle": puzzle,
            "status": "reviewed",
            "identity": identity,
        }
        assert client.post(f"{URL}/reviews/record", json=body).status_code == 200


def test_both_grids_are_shown_as_the_whole_book_would_draw_them(studio):
    client, book = studio
    before = book.read_bytes()
    answer = redraw(client, "p2", 7).json()
    assert answer["puzzle"] == "p2"
    assert (answer["current"]["variant"], answer["candidate"]["variant"]) == (0, 7)
    draft = source(client)
    for side, variant in (("current", None), ("candidate", 7)):
        if variant is not None:
            draft["word_search"]["puzzles"][1]["variant"] = variant
        whole, report = grids(client, draft)
        shown = answer[side]
        assert shown["result"] == whole["p2"]
        assert shown["solution_cells"] == report["solution_cells"]["p2"]
        assert shown["verification"] == report["verification"]["p2"]
        assert shown["verification"]["valid"] is True
        own = [f for f in report["report"]["findings"] if f["puzzle_ids"] == ["p2"]]
        assert shown["findings"] == own
    assert (
        answer["current"]["result"]["puzzle"]["grid"]
        != (answer["candidate"]["result"]["puzzle"]["grid"])
    )
    assert book.read_bytes() == before


def test_a_grid_that_cannot_be_made_is_reported_beside_one_that_can(studio):
    client, _ = studio
    draft = source(client)
    draft["word_search"]["profiles"][0]["max_attempts"] = 1
    answer = redraw(client, "p1", 1, draft).json()
    for side in ("current", "candidate"):
        assert answer[side]["result"]["puzzle"] is None
        assert answer[side]["verification"] is None and answer[side]["solution_cells"] == {}
        assert answer[side]["result"]["errors"][0]["code"] == "search_exhausted"


@pytest.mark.parametrize(
    ("puzzle", "variant", "path", "code"),
    [
        ("missing", 1, "word_search.puzzles", "reference"),
        ("p3", 1000, "word_search.puzzles.2.variant", "range"),
        ("p3", -1, "word_search.puzzles.2.variant", "range"),
    ],
)
def test_a_request_that_cannot_be_met_says_why(studio, puzzle, variant, path, code):
    client, _ = studio
    response = redraw(client, puzzle, variant)
    assert response.status_code == 422
    (issue,) = response.json()["error"]["issues"]
    assert (issue["path"], issue["code"]) == (path, code)


def test_only_unapproved_puzzles_are_redrawn_together(studio):
    client, book = studio
    approve(client, "p2", "p4")
    before, _ = grids(client, source(client))
    saved = book.read_bytes()
    response = client.post(f"{URL}/draft/redraw-others", json={"source": source(client)})
    assert response.status_code == 200
    answer = response.json()
    assert (answer["redrawn"], answer["kept"]) == (["p1", "p3"], ["p2", "p4"])
    after, _ = grids(client, answer["source"])
    same = {i for i in before if before[i]["puzzle"]["grid"] == after[i]["puzzle"]["grid"]}
    assert same == {"p2", "p4"}
    assert book.read_bytes() == saved  # A draft; saving stays the author's step.


def test_an_approval_the_draft_has_overtaken_protects_nothing(studio):
    client, _ = studio
    approve(client, "p2", "p4")
    draft = source(client)
    draft["word_search"]["puzzles"][1]["title"] = "Another title"
    answer = client.post(f"{URL}/draft/redraw-others", json={"source": draft}).json()
    assert answer["kept"] == ["p4"]
    draft["build"]["seed"] = "1"
    answer = client.post(f"{URL}/draft/redraw-others", json={"source": draft}).json()
    assert answer["kept"] == []


def test_a_coloring_book_has_no_grids_to_redraw(tmp_path):
    create_project(tmp_path, NewProject("coloring", "colors", "Colors"))
    client = TestClient(create_app(tmp_path, tmp_path / "frontend"))
    draft = client.get("/api/projects/colors").json()["source"]
    response = client.post("/api/projects/colors/draft/redraw-others", json={"source": draft})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "no_puzzles")


def test_a_bulk_redraw_keeps_a_seed_the_browser_cannot_count_to(studio):
    """JSON numbers lose digits above 2**53 in a browser, so a seed travels as text."""
    client, _ = studio
    draft = source(client)
    assert isinstance(draft["build"]["seed"], str)
    draft["build"]["seed"] = "9007199254740993123"
    answer = client.post(f"{URL}/draft/redraw-others", json={"source": draft}).json()
    assert answer["source"]["build"]["seed"] == "9007199254740993123"
