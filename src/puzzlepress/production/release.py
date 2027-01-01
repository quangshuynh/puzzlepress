"""A release directory: verified against its manifest, swapped in whole, recovered.

A release is a directory holding `production.json` and exactly the files it lists
(names relative to the directory; dot-names are never listed). Staged releases are
verified before they replace the previous one; the previous one survives until the
new one is in place, moved aside under a backup prefix and removed afterwards. A
process that dies between the two renames leaves the release missing and its
previous version in the backup: `recover` (run under the production lock) puts it
back. Only direct children of the release's parent with this release's own prefixes,
real directories (never links), are touched; backups must hold this book's manifest.

A word-search run keeps other files in its output folder, so it is not swapped whole:
`staging` makes a folder inside it and `move_in` exchanges the release's own files, all
of them or none.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..errors import ProjectError
from ..identity import build_identity
from ..models import Project
from ..renaming import replace_when_free
from .produce import KIND, MANIFEST_NAME, _fail
from .produce import _owned as check_owned

# Parts of a saved book that a release is made from and its build identity leaves out.
SOURCE_PARTS = ("interior", "cover", "publishing")


def made_from(project: Project) -> dict[str, object]:
    """What production.json records of the saved book: its build identity, and a digest of
    each part that identity leaves out (None for a part the book does not have)."""
    data = project.to_dict()
    parts = {part: _part_digest(data[part]) if part in data else None for part in SOURCE_PARTS}
    return {"build_identity": build_identity(project), "source": parts}


def _part_digest(part: object) -> str:
    text = json.dumps(part, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def changed_since(manifest: dict[str, object], now: dict[str, object]) -> tuple[str, ...]:
    """The parts of the saved book (`now`, from `made_from`) that changed after the release
    `manifest` describes: "book" for anything in its build identity, else a name from
    SOURCE_PARTS. A release without the record is compared by build identity alone."""
    changed = [] if manifest.get("build_identity") == now["build_identity"] else ["book"]
    recorded, current = manifest.get("source"), now["source"]
    if isinstance(recorded, dict) and isinstance(current, dict):
        changed += [part for part in SOURCE_PARTS if recorded.get(part) != current[part]]
    return tuple(changed)


def listing(directory: Path) -> list[str]:
    """Every file below `directory` a manifest lists: no dot-names, not the manifest."""
    names = []
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            relative = path.relative_to(directory).as_posix()
            if not any(part.startswith(".") for part in relative.split("/")):
                names.append(relative)
    return [name for name in names if name != MANIFEST_NAME]


STAGING = ".producing-"  # Folders inside an output that a run is still filling.
REPLACED = ".replaced"  # Inside it: the earlier release's files while they are exchanged.
# Every file a word-search run can write directly in its output. A manifest may name others:
# earlier versions listed whatever they found there, so a name alone proves nothing.
MADE = frozenset(
    {MANIFEST_NAME, "photo-check.json"}
    | {f"{stem}.{kind}" for stem in ("interior", "cover") for kind in ("pdf", "json")}
    | {"preflight.json", "cover-preflight.json"}
    | {
        f"{stem}.{kind}"
        for stem in ("answer-key", "duplicate-report", "publishing-validation", "quality-report")
        for kind in ("json", "md")
    }
)


@contextmanager
def staging(output: Path, book_id: str) -> Iterator[Path]:
    """An empty folder inside `output` for a run to fill, removed when the run ends.

    Inside it, the files only have to be renamed to reach their place."""
    fresh = not output.exists()
    output.mkdir(exist_ok=True)
    check_owned(output, book_id)
    _check_files(output, book_id)
    folder = Path(tempfile.mkdtemp(prefix=STAGING, dir=output))
    try:
        yield folder
    finally:
        # What an exchange could not put back is the only copy of it there is.
        if not any((folder / REPLACED).glob("*")):
            shutil.rmtree(folder, ignore_errors=True)
        if fresh and not any(output.iterdir()):
            output.rmdir()


def _check_files(output: Path, book_id: str) -> None:
    """Refuse an output whose interior or cover was not built for this book."""
    for pdf, manifest in (("interior.pdf", "interior.json"), ("cover.pdf", "cover.json")):
        if not _present(output / manifest):
            if _present(output / pdf):
                raise _fail(
                    "output_collision",
                    f"{pdf} exists without a PuzzlePress manifest; refusing to replace it.",
                )
            continue
        try:
            data = json.loads((output / manifest).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as error:
            raise _fail("output_collision", f"{manifest} is unreadable: {error}") from error
        if not isinstance(data, dict) or data.get("book_id") != book_id:
            raise _fail(
                "output_collision", f"{manifest} belongs to another book; refusing to replace it."
            )


def _listed_names(output: Path) -> set[str]:
    """The files directly in `output` that an earlier run wrote, by its manifest."""
    try:
        _, files = manifest_files(output)
    except ProjectError:
        return set()
    return {name for name, _, _ in files} & MADE


def move_in(staged: Path, output: Path) -> None:
    """Exchange the earlier release's files in `output` for the `staged` ones, or none."""
    new = sorted(path.name for path in staged.iterdir() if path.is_file())
    old = sorted(name for name in {*new, *_listed_names(output)} if _present(output / name))
    for name in old:
        if (output / name).is_symlink() or not (output / name).is_file():
            raise _fail("output_collision", f"Refusing to replace {name}.")
    aside = staged / REPLACED
    aside.mkdir()
    moved: list[tuple[Path, Path]] = []
    try:
        for source, target in (
            *((output / name, aside / name) for name in old),
            *((staged / name, output / name) for name in new),
        ):
            replace_when_free(source, target)
            moved.append((source, target))
    except OSError as error:
        stuck = [before for before, after in reversed(moved) if not _put_back(after, before)]
        if stuck:
            names = ", ".join(path.name for path in stuck)
            raise _fail(
                "write_failed",
                f"{source.name} could not be replaced, and then {names} could not be put back, "
                f"because another program has a file open. Your earlier files are in {aside}: "
                "close the program, move them back, then delete that folder and produce again.",
            ) from error
        raise _fail(
            "write_failed",
            f"{source.name} could not be replaced, so nothing was replaced. Close it if it is open "
            f"in another program, then produce again. ({error.strerror or error})",
        ) from error
    shutil.rmtree(aside, ignore_errors=True)


def _put_back(moved: Path, place: Path) -> bool:
    try:
        replace_when_free(moved, place)
    except OSError:
        return False
    return True


def _present(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def verify(directory: Path, files: tuple[tuple[str, str, int], ...]) -> None:
    """Every listed file is present with its bytes, and nothing else is."""
    expected = {name: (digest, size) for name, digest, size in files}
    if set(listing(directory)) != set(expected):
        raise _fail("verification_failed", "The staged files differ from the manifest's list.")
    for name, (digest, size) in expected.items():
        data = (directory / name).read_bytes()
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise _fail("verification_failed", f"Staged {name} does not match the manifest.")


def manifest_files(directory: Path) -> tuple[dict[str, object], tuple[tuple[str, str, int], ...]]:
    """(manifest, its file records); raises when production.json is unusable."""
    try:
        manifest = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))
        files = tuple(
            (str(f["name"]), str(f["sha256"]), int(f["bytes"])) for f in manifest["files"]
        )
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        raise _fail("verification_failed", f"{MANIFEST_NAME} is unusable: {error}") from error
    if not isinstance(manifest, dict) or manifest.get("kind") != KIND:
        raise _fail("verification_failed", f"{MANIFEST_NAME} is not a production manifest.")
    return manifest, files


def verify_release(directory: Path) -> dict[str, object]:
    """The manifest of a release whose files match it exactly; raises otherwise."""
    manifest, files = manifest_files(directory)
    verify(directory, files)
    return manifest


def swap_in(staged: Path, release: Path, backup_prefix: str) -> None:
    """Put the verified `staged` directory in place of `release`; the previous release
    survives until the new one is in place. Waits briefly for a program that is reading one."""
    if not release.exists():
        replace_when_free(staged, release)
        return
    backup = Path(tempfile.mkdtemp(prefix=backup_prefix, dir=release.parent))
    backup.rmdir()
    try:
        replace_when_free(release, backup)
    except PermissionError as error:
        raise _fail(
            "write_failed",
            "The previous output is in use, so the new one was not put in place. Close any of "
            "its files that are open in another program, then produce again.",
        ) from error
    try:
        replace_when_free(staged, release)
    except OSError as error:
        replace_when_free(backup, release)
        raise _fail("write_failed", f"Could not put the new output in place: {error}") from error
    shutil.rmtree(backup, ignore_errors=True)


def _ours(path: Path, parent: Path, prefix: str) -> bool:
    return (
        path.parent == parent
        and path.name.startswith(prefix)
        and not path.is_symlink()
        and path.is_dir()
    )


def _owned(path: Path, book_id: str) -> bool:
    try:
        data = json.loads((path / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return False
    return isinstance(data, dict) and data.get("kind") == KIND and data.get("book_id") == book_id


def recover(
    release: Path, book_id: str, staging_prefix: str, backup_prefix: str
) -> tuple[str, ...]:
    """Under the lock: finish what an interrupted earlier run left beside `release`."""
    parent = release.parent
    notes: list[str] = []
    entries = sorted(parent.iterdir())
    backups = [p for p in entries if _ours(p, parent, backup_prefix) and _owned(p, book_id)]
    if not release.exists() and len(backups) == 1:
        replace_when_free(backups[0], release)
        notes.append("Restored the previous output, which an interrupted run had moved aside.")
        backups = []
    for path in backups:
        if release.exists() and _ours(path, parent, backup_prefix):
            shutil.rmtree(path)
            notes.append(f"Removed {path.name}, a previous output an interrupted run kept.")
    for path in entries:
        if _ours(path, parent, staging_prefix):
            shutil.rmtree(path)
            notes.append(f"Removed {path.name}, the files of an interrupted run.")
    return tuple(notes)


def pending_recovery(release: Path, backup_prefix: str) -> bool:
    """True when the release is missing and a backup of it waits beside it."""
    parent = release.parent
    if release.exists() or not parent.is_dir():
        return False
    return any(_ours(p, parent, backup_prefix) for p in parent.iterdir())
