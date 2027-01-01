"""Quality report API: made with every build, bound to the file it judged."""

import json

import pytest
from fastapi.testclient import TestClient

from puzzlepress import dump_project, load_project
from puzzlepress.studio.server import create_app
from tests.helpers import DEMO, demo_variant

DATA, PAGE = "quality-report.json", "quality-report.md"


@pytest.fixture
def studio(tmp_path):
    books = tmp_path / "books"
    (books / "demo").mkdir(parents=True)
    (books / "demo" / "book.yaml").write_text(
        dump_project(load_project(DEMO).project), encoding="utf-8"
    )
    client = TestClient(create_app(books, tmp_path / "frontend"))
    return client, books, tmp_path / "build" / "composition-demo"


def build(client):
    revision = client.get("/api/projects/demo").json()["revision"]
    return client.post("/api/projects/demo/interior/build", json={"revision": revision}).json()


def quality(client):
    return client.get("/api/projects/demo/interior").json()["quality"]


def test_a_build_returns_and_saves_its_quality_report(studio):
    client, _, output = studio
    assert quality(client) == {"state": "missing", "report": None}
    built = build(client)
    assert built["quality"]["state"] == "current"
    report = built["quality"]["report"]
    assert report == json.loads((output / DATA).read_bytes())
    assert report["pdf"]["sha256"] == built["preview"]["pdf_sha256"]
    assert report["errors"] == 0
    assert (output / PAGE).is_file()
    assert quality(client) == built["quality"]


def test_a_report_about_another_file_or_source_is_stale(studio):
    client, books, output = studio
    build(client)
    pdf = (output / "interior.pdf").read_bytes()
    (output / "interior.pdf").write_bytes(pdf + b"\n% altered")
    assert quality(client)["state"] == "stale"
    (output / "interior.pdf").write_bytes(pdf)
    assert quality(client)["state"] == "current"
    newer = demo_variant(lambda data: data["build"].update(seed="77"))
    (books / "demo" / "book.yaml").write_text(dump_project(newer), encoding="utf-8")
    assert quality(client)["state"] == "stale"


@pytest.mark.parametrize("damage", [b"{", b"[]", b'{"kind": "something else"}'])
def test_an_unreadable_report_counts_as_missing(studio, damage):
    client, _, output = studio
    build(client)
    (output / DATA).write_bytes(damage)
    assert quality(client) == {"state": "missing", "report": None}


def test_a_built_interior_can_be_checked_without_building_it_again(studio):
    client, _, output = studio
    url = "/api/projects/demo/interior/quality"
    assert client.post(url, json={"pdf": "0" * 64}).status_code == 404
    seen = {"pdf": build(client)["preview"]["pdf_sha256"]}
    expected = (output / DATA).read_bytes()
    (output / DATA).unlink()
    before = (output / "interior.pdf").stat().st_mtime_ns
    assert client.post(url, json={"pdf": "0" * 64}).json()["error"]["code"] == "preview_stale"
    response = client.post(url, json=seen)
    assert response.status_code == 200 and response.json()["quality"]["state"] == "current"
    assert (output / DATA).read_bytes() == expected
    assert (output / "interior.pdf").stat().st_mtime_ns == before


def test_the_readable_page_can_be_downloaded(studio):
    client, _, output = studio
    url = "/api/projects/demo/interior/quality/page"
    assert client.get(url).status_code == 404
    build(client)
    response = client.get(url)
    assert response.content == (output / PAGE).read_bytes()
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="quality-report.md"' in response.headers["content-disposition"]
