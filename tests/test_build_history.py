"""The record of a book's builds: what each was made from, and what changed in between."""

import json
from dataclasses import replace

import pytest
from coloring_helpers import composed_coloring_book
from qa_helpers import changed, quality, small_book

from puzzlepress import load_project
from puzzlepress.interior import build_interior
from puzzlepress.interior.spec import book_spec
from puzzlepress.production import history


def spec_of(project):
    return book_spec(project.printing, "paperback-8.5x11")


def built(project, source_directory=None):
    """What a finished build of the project was made from."""
    spec = spec_of(project)
    return history.describe(project, spec, build_interior(project, spec, source_directory))


def edited(mutate):
    return changed(small_book(), mutate)


@pytest.fixture(scope="module")
def first():
    return built(small_book())


def puzzles(data):
    return data["word_search"]["puzzles"]


def test_the_same_source_has_no_changes(first):
    assert history.changes(first, built(small_book())) == ()


@pytest.mark.parametrize(
    ("mutate", "said"),
    [
        (lambda d: puzzles(d)[1].update(variant=1), "Puzzle 2 has another grid."),
        (
            lambda d: puzzles(d)[2]["target_ids"].reverse(),
            "Puzzle 3 has other words.",
        ),
        (lambda d: puzzles(d)[0].update(difficulty="varied"), "Puzzle 1 has another level."),
        (lambda d: puzzles(d)[3].update(title="At Anchor"), "Puzzle 4 has another title or theme."),
        (lambda d: d["build"].update(seed=7), "Every puzzle has another grid."),
        (lambda d: puzzles(d).pop(), "1 puzzle was removed."),
        (lambda d: puzzles(d)[:2].reverse() or puzzles(d).insert(0, puzzles(d).pop(1)), None),
    ],
)
def test_changes_of_puzzles_name_the_puzzles(first, mutate, said):
    found = history.changes(first, built(edited(mutate)))
    assert found == ((said,) if said else ("The puzzles stand in another order.",))


def test_a_new_puzzle_is_named_by_its_place(first):
    def insert(data):
        puzzles(data).insert(1, {**puzzles(data)[0], "id": "extra", "title": "Extra"})

    assert history.changes(first, built(edited(insert))) == ("Puzzle 2 is new.",)


def test_one_puzzle_can_change_in_two_ways_and_is_told_once_for_its_grid(first):
    def mutate(data):
        puzzles(data)[1].update(title="Renamed", variant=3, difficulty="gentle")

    assert history.changes(first, built(edited(mutate))) == (
        "Puzzle 2 has another level.",  # The other grid follows from it.
        "Puzzle 2 has another title or theme.",
    )


@pytest.mark.parametrize(
    ("mutate", "said"),
    [
        (lambda d: d["book"].update(title="Other"), "The book details changed."),
        (
            lambda d: d.update(
                print={
                    "profile": "paperback-8.5x11",
                    "margins": {"inside": 1, "outside": 0.5, "top": 0.75, "bottom": 0.75},
                }
            ),
            "The page size, paper or margins changed.",
        ),
        (
            lambda d: d["composition"]["back_matter"][0].update(text="Goodbye."),
            "The texts, sections, answer pages or page numbers changed.",
        ),
        (lambda d: d["interior"].update(theme="ink_saver"), "The interior design changed."),
    ],
)
def test_changes_around_the_puzzles_are_named_by_their_place_in_studio(first, mutate, said):
    assert history.changes(first, built(edited(mutate))) == (said,)


def test_a_cover_counts_for_a_release_but_not_for_an_interior(first):
    after = replace(first, parts={**first.parts, "cover": "0123456789", "publishing": "ab"})
    assert history.changes(first, after) == (
        "The cover changed.",
        "The publishing details changed.",
    )
    assert history.changes(first, after, history.INTERIOR) == ()


def test_other_tools_are_named_and_the_grids_they_changed(first):
    moved = [replace(piece, printed="0") for piece in first.pieces]
    after = replace(first, pieces=tuple(moved), parts={**first.parts, "tools": "0"})
    assert history.changes(first, after) == (
        "Every puzzle has another grid.",
        "PuzzlePress or a library it uses changed.",
    )


def test_a_saved_source_is_compared_without_building_it(first):
    def unbuilt(project):
        return history.describe(project, spec_of(project))

    assert history.changes(first, unbuilt(small_book())) == ()
    redrawn = edited(lambda d: puzzles(d)[1].update(variant=1))
    assert history.changes(first, unbuilt(redrawn)) == ("Puzzle 2 has another grid.",)


@pytest.mark.parametrize(
    ("numbers", "said"),
    [
        ([4], "Puzzle 4 is new."),
        ([4, 5], "Puzzles 4 and 5 are new."),
        ([1, 2, 3, 7], "Puzzles 1 to 3 and 7 are new."),
        ([2, 9, 11, 14], "Puzzles 2, 9, 11 and 14 are new."),
        ([*range(1, 24, 2)], "12 puzzles are new."),
        ([*range(1, 41)], "Every puzzle is new."),
    ],
)
def test_many_numbers_become_ranges_or_a_count(numbers, said):
    assert history.numbered("puzzle", numbers, 40, "is", "are", "new") == said


def test_a_coloring_book_speaks_of_its_drawings(tmp_path):
    folder = composed_coloring_book(tmp_path / "book", 3)
    project = load_project(folder).project
    before = built(project, folder)

    def mutate(data):
        art, pages = data["coloring"]["artwork"], data["coloring"]["pages"]
        art[0]["adjustments"]["line_weight"] = 1
        art[2]["title"] = "Harbour"
        pages[1]["placement"] = {"scale": 0.5}

    assert history.changes(before, built(changed(project, mutate), folder)) == (
        "Drawing 1 has another picture.",
        "Drawing 2 is placed differently.",
        "Drawing 3 has another title.",
    )
    assert history.changes(
        before, built(changed(project, lambda d: d["coloring"]["pages"].reverse()), folder)
    ) == ("The drawings stand in another order.",)


# ---------------------------------------------------------------- the records


@pytest.fixture(scope="module")
def facts():
    project = small_book()
    spec = spec_of(project)
    build = build_interior(project, spec)
    return history.facts(project, spec, build, quality(build.pdf, project))


def test_a_record_holds_what_was_built(tmp_path, facts, first):
    folder = history.folder(tmp_path / "build" / "seaside")
    assert folder == tmp_path / "build" / ".seaside.builds"
    assert history.read(folder) == ()
    history.keep(folder, "interior", "sha256-1", facts)
    history.keep(folder, "release", "sha256-2", facts, "blocked")
    older, newer = history.read(folder)
    assert (older.kind, older.outcome, older.revision) == ("interior", None, "sha256-1")
    assert (newer.kind, newer.outcome, newer.revision) == ("release", "blocked", "sha256-2")
    assert older.at <= newer.at and older.id < newer.id
    assert (older.pages, older.errors, older.warnings) == (13, 0, 3)
    assert (older.trim, older.profile) == ("8.5x11", "paperback-8.5x11")
    assert older.identity.startswith("pp1-interior-sha256-") and len(older.pdf) == 64
    assert older.source == first
    assert older.at.endswith("Z")


def test_only_the_newest_records_stay(tmp_path, facts, monkeypatch):
    monkeypatch.setattr(history, "KEPT", 3)
    folder = history.folder(tmp_path / "seaside")
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    for number in range(5):
        history.keep(folder, "interior", f"sha256-{number}", facts)
    assert [build.revision[-1] for build in history.read(folder)] == ["2", "3", "4"]
    assert (folder / "notes.txt").read_text() == "mine"
    assert not list(folder.glob("*.tmp"))


def test_a_record_survives_a_clock_set_back_and_a_reader_of_old_ones(tmp_path, facts, monkeypatch):
    monkeypatch.setattr(history, "KEPT", 2)
    folder = history.folder(tmp_path / "seaside")
    for number in range(2):
        history.keep(folder, "interior", f"sha256-{number}", facts)
    monkeypatch.setattr(history, "new_job_id", lambda: "20000101T000000000000Z-0123456789")
    history.keep(folder, "interior", "sha256-late", facts)
    assert "sha256-late" in [build.revision for build in history.read(folder)]

    def busy(self, missing_ok=False):
        raise PermissionError(13, "in use")

    monkeypatch.undo()
    monkeypatch.setattr(history, "KEPT", 2)
    unlink = type(folder).unlink
    monkeypatch.setattr(
        type(folder),
        "unlink",
        lambda self, missing_ok=False: (busy if self.suffix == ".json" else unlink)(
            self, missing_ok
        ),
    )
    history.keep(folder, "interior", "sha256-new", facts)  # Cleaning up can wait.
    assert history.read(folder)[-1].revision == "sha256-new"


@pytest.mark.parametrize(
    "damage",
    [
        lambda data: b"{",
        lambda data: b"[]",
        lambda data: json.dumps({**data, "version": 2}).encode(),
        lambda data: json.dumps({**data, "pages": None}).encode(),
        lambda data: json.dumps({**data, "source": {**data["source"], "pieces": [1]}}).encode(),
        lambda data: json.dumps({**data, "source": {**data["source"], "parts": []}}).encode(),
        lambda data: json.dumps({**data, "pages": float("inf")}).encode(),
        lambda data: b"[" * 100_000,
    ],
)
def test_a_record_that_cannot_be_read_is_passed_over(tmp_path, facts, damage):
    folder = history.folder(tmp_path / "seaside")
    history.keep(folder, "interior", "sha256-1", facts)
    (record,) = folder.iterdir()
    history.keep(folder, "interior", "sha256-2", facts)
    record.write_bytes(damage(json.loads(record.read_bytes())))
    assert [build.revision for build in history.read(folder)] == ["sha256-2"]


def test_a_linked_folder_is_neither_read_nor_written(tmp_path, facts):
    elsewhere = tmp_path / "elsewhere"
    history.keep(elsewhere, "interior", "sha256-1", facts)
    folder = history.folder(tmp_path / "seaside")
    try:
        folder.symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("This account may not create links.")
    assert history.read(folder) == ()
    with pytest.raises(OSError, match="link"):
        history.keep(folder, "interior", "sha256-2", facts)
