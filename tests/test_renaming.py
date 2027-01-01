"""Putting finished files in place while another program is still reading the old ones."""

import json
import os
import sys
import threading
import time

import pytest

from puzzlepress import renaming
from puzzlepress.errors import ProjectError
from puzzlepress.production import release
from puzzlepress.renaming import replace_when_free


@pytest.fixture
def busy(monkeypatch):
    """`busy(n)`: refuse the next n renames as Windows does; None refuses every one."""
    real = os.replace
    left: list[int | None] = [0]
    refused: list[str] = []

    def replace(source, target):
        if left[0] is None or left[0] > 0:
            left[0] = None if left[0] is None else left[0] - 1
            refused.append(str(source))
            raise PermissionError(13, "Access is denied", str(source), 5, str(target))
        real(source, target)

    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(renaming, "PAUSE", 0.0)

    def set_busy(times):
        left[0] = times
        return refused

    return set_busy


def test_a_rename_waits_for_a_reader_and_gives_up_after_a_bounded_time(tmp_path, busy) -> None:
    source, target = tmp_path / "new", tmp_path / "old"
    source.write_text("new")
    target.write_text("old")
    refused = busy(3)
    replace_when_free(source, target)
    assert target.read_text() == "new" and len(refused) == 3
    source.write_text("newer")
    busy(None)
    with pytest.raises(PermissionError):
        replace_when_free(source, target)
    assert len(refused) == 3 + renaming.ATTEMPTS
    assert target.read_text() == "new" and source.read_text() == "newer"


def a_release(directory, text) -> None:
    directory.mkdir()
    (directory / "interior.pdf").write_text(text)
    manifest = {"kind": "puzzlepress-production-run", "book_id": "book", "files": []}
    (directory / release.MANIFEST_NAME).write_text(json.dumps(manifest))


@pytest.fixture
def folders(tmp_path):
    a_release(tmp_path / "book-release", "old")
    a_release(tmp_path / "staged", "new")
    return tmp_path / "staged", tmp_path / "book-release"


@pytest.mark.parametrize("refusals", [1, 5])
def test_a_release_goes_in_once_its_old_files_are_free(folders, busy, refusals) -> None:
    staged, target = folders
    busy(refusals)
    release.swap_in(staged, target, ".book-previous-")
    assert (target / "interior.pdf").read_text() == "new"
    assert [p.name for p in target.parent.iterdir()] == ["book-release"]


def test_a_release_that_stays_in_use_is_kept_and_the_author_told_why(folders, busy) -> None:
    staged, target = folders
    busy(None)
    with pytest.raises(ProjectError) as caught:
        release.swap_in(staged, target, ".book-previous-")
    (issue,) = caught.value.issues
    assert issue.code == "write_failed"
    assert issue.message == (
        "The previous output is in use, so the new one was not put in place. Close any of its "
        "files that are open in another program, then produce again."
    )
    assert (target / "interior.pdf").read_text() == "old"
    assert sorted(p.name for p in target.parent.iterdir()) == ["book-release", "staged"]


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows refuses a folder in use")
def test_windows_lets_the_release_in_when_a_reader_closes_its_file(folders) -> None:
    staged, target = folders
    opened = threading.Event()

    def read() -> None:
        with open(target / "interior.pdf") as stream:
            opened.set()
            time.sleep(0.3)
            stream.read()

    reader = threading.Thread(target=read)
    reader.start()
    opened.wait()
    release.swap_in(staged, target, ".book-previous-")
    reader.join()
    assert (target / "interior.pdf").read_text() == "new"
