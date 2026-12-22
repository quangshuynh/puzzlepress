"""Build history: Studio records every build it starts and says what changed in between."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from puzzlepress import dump_project, load_project
from puzzlepress.production import history
from puzzlepress.project import resolve_output_directory
from puzzlepress.studio.producing import release_directory
from puzzlepress.studio.server import create_app
from tests.coloring_helpers import composed_coloring_book
from tests.qa_helpers import small_book
from tests.web.test_produce_api import finish, start


@pytest.fixture
def studio(tmp_path):
    books = tmp_path / "books"
    (books / "words").mkdir(parents=True)
    data = small_book().to_dict()
    data["output"]["directory"] = "../../build/words"
    book = books / "words" / "book.yaml"
    book.write_text(dump_project(load(data)), encoding="utf-8")
    composed_coloring_book(books / "colors", 2)
    with TestClient(create_app(books, tmp_path / "frontend")) as client:
        yield client, books


def load(data):
    from puzzlepress import validate_project

    return validate_project(data).require_project()


def output(books, key="words"):
    return resolve_output_directory(load_project(books / key).project, books / key)


def build(client, key="words"):
    revision = client.get(f"/api/projects/{key}").json()["revision"]
    response = client.post(f"/api/projects/{key}/interior/build", json={"revision": revision})
    assert response.json()["build"]["success"], response.text


def edit(books, mutate, key="words"):
    book = books / key / "book.yaml"
    data = load_project(book).project.to_dict()
    mutate(data)
    book.write_text(dump_project(load(data)), encoding="utf-8")


def read(client, key="words"):
    response = client.get(f"/api/projects/{key}/builds")
    assert response.status_code == 200, response.text
    return response.json()


def another_grid(data):
    data["word_search"]["puzzles"][1]["variant"] = 1


def new_cover_and_margins(data):
    data["publishing"] = {"version": 2, "keywords": ["seaside"]}
    data["composition"]["back_matter"][0]["text"] = "Goodbye."


def test_a_book_that_was_never_built_has_no_history(studio):
    client, books = studio
    data = read(client)
    assert (data["key"], data["builds"], data["folder"]) == ("words", [], ".words.builds")
    assert data["unrecorded"] == []
    assert not output(books).parent.exists()  # Reading writes nothing.
    assert client.get("/api/projects/none/builds").status_code == 404


def test_a_file_that_studio_did_not_build_is_named_as_such(studio):
    client, books = studio
    build(client)
    assert read(client)["unrecorded"] == []
    (output(books) / "interior.pdf").write_bytes(b"%PDF-1.4 from somewhere else")
    data = read(client)
    assert data["unrecorded"] == ["interior"]
    assert [b["current"] for b in data["builds"]] == [False]


def test_every_build_is_listed_with_what_changed_before_and_since(studio):
    client, books = studio
    build(client)
    edit(books, another_grid)
    build(client)
    edit(books, new_cover_and_margins)
    data = read(client)
    newest, oldest = data["builds"]
    assert oldest["changes"] is None and newest["changes"] == ["Puzzle 2 has another grid."]
    # The publishing details are no part of an interior.
    text = "The texts, sections, answer pages or page numbers changed."
    assert newest["since"] == [text]
    assert oldest["since"] == ["Puzzle 2 has another grid.", text]
    assert (newest["kind"], newest["outcome"], newest["pages"]) == ("interior", None, 13)
    assert (newest["errors"], newest["warnings"]) == (0, 3)
    pdf = (output(books) / "interior.pdf").read_bytes()
    assert newest["pdf_sha256"] == hashlib.sha256(pdf).hexdigest()
    assert (newest["current"], oldest["current"]) == (True, False)
    assert newest["revision"] != oldest["revision"]


def test_the_same_source_gives_the_same_file_again(studio):
    client, _ = studio
    build(client)
    build(client)
    newest, oldest = read(client)["builds"]
    assert newest["changes"] == [] and newest["since"] == []
    assert newest["same_file"] is True and newest["differs"] is False
    assert (newest["current"], oldest["current"]) == (True, False)  # One row, not every one.


def test_another_file_from_the_same_source_is_reported(studio):
    client, books = studio
    build(client)
    (record,) = history.folder(output(books)).iterdir()
    data = json.loads(record.read_bytes())
    record.write_text(json.dumps({**data, "pdf": "0" * 64}), encoding="utf-8")
    build(client)
    newest, oldest = read(client)["builds"]
    assert newest["changes"] == [] and newest["same_file"] is False
    assert (newest["differs"], oldest["differs"]) == (True, False)


def test_another_file_from_other_tools_is_no_fault(studio, monkeypatch):
    client, _ = studio
    with monkeypatch.context() as patch:  # Python 3.14 on Windows compresses with zlib-ng.
        patch.setattr(history, "zlib_implementation", lambda: "zlib-ng 2.2")
        build(client)
    ours = history.keep
    monkeypatch.setattr(
        history, "keep", lambda *a, **k: ours(*a[:3], {**a[3], "pdf": "0" * 64}, *a[4:], **k)
    )
    build(client)
    newest, _ = read(client)["builds"]
    assert newest["changes"] == ["PuzzlePress or a library it uses changed."]
    assert newest["same_file"] is False and newest["differs"] is False


def test_a_rebuild_of_outdated_files_is_recorded(studio):
    client, books = studio
    revision = client.get("/api/projects/words").json()["revision"]
    result = client.post("/api/projects/words/rebuild", json={"revision": revision}).json()
    assert result["rebuild"]["success"], result
    (only,) = read(client)["builds"]
    assert (only["kind"], only["revision"]) == ("interior", revision)


def test_a_build_that_fails_leaves_no_record(studio):
    client, books = studio
    too_long = "x\n" * 999 + "x"
    edit(books, lambda d: d["composition"]["front_matter"][2].update(text=too_long))
    revision = client.get("/api/projects/words").json()["revision"]
    failed = client.post("/api/projects/words/interior/build", json={"revision": revision}).json()
    assert failed["build"]["success"] is False
    assert read(client)["builds"] == []


def test_a_history_that_cannot_be_written_never_fails_the_build(studio, monkeypatch):
    client, _ = studio

    def refuse(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(history, "keep", refuse)
    build(client)
    assert read(client)["builds"] == []


@pytest.mark.parametrize("key", ["words", "colors"])
def test_the_worker_records_a_release_and_compares_it_with_the_one_before(studio, key):
    client, books = studio
    start(client, key)
    assert finish(client, key)["run"]["state"] == "completed"
    build(client, key)
    edit(books, lambda d: d["book"].update(subtitle="Second edition"), key)
    start(client, key)
    assert finish(client, key)["run"]["state"] == "completed"
    release, interior, first = read(client, key)["builds"]
    assert [b["kind"] for b in (release, interior, first)] == ["release", "interior", "release"]
    assert release["outcome"] == "blocked"
    assert release["changes"] == ["The book details changed."]
    assert interior["changes"] == [] and interior["same_file"] is True
    manifest = json.loads(
        (
            release_directory(load_project(books / key).project, books / key) / "production.json"
        ).read_text(encoding="utf-8")
    )
    digests = {f["name"]: f["sha256"] for f in manifest["files"]}
    assert release["pdf_sha256"] == digests["interior.pdf"]
    assert release["current"] is True and first["current"] is False
