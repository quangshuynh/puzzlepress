"""Studio adapter for the build history: records what Studio builds and compares it.

Records stand in `.<output>.builds/` beside the output folder (`production.history`); a
production worker writes those of releases itself. A record that cannot be written never
fails the build it describes. Reading the history writes nothing.
"""

import hashlib
import logging
from pathlib import Path

from puzzlepress.errors import ProjectError
from puzzlepress.interior import InteriorBuild
from puzzlepress.interior.spec import PROFILES, PrintSpecification, book_spec
from puzzlepress.models import Project
from puzzlepress.production import history
from puzzlepress.project import resolve_output_directory
from puzzlepress.qa.report import QualityReport

from .producing import release_directory
from .service import StudioError, StudioService

LOGGER = logging.getLogger(__name__)
RELEASE = "release"


class HistoryService:
    def __init__(self, service: StudioService) -> None:
        self.store = service.store

    def record(
        self,
        project: Project,
        revision: str,
        spec: PrintSpecification,
        directory: Path,
        build: InteriorBuild,
        report: QualityReport,
    ) -> None:
        """Record an interior that was just written to the output folder `directory`."""
        try:
            built = history.facts(project, spec, build, report)
            history.keep(history.folder(directory), "interior", revision, built)
        except OSError:
            LOGGER.warning("Could not record a build", exc_info=True)

    def status(self, key: str) -> dict[str, object]:
        """Every recorded build, newest first, with what changed before it and since."""
        project, revision = self.store.snapshot(key)
        source = self.store.source(key).parent
        try:
            output = resolve_output_directory(project, source)
            release = release_directory(project, source)
        except ProjectError as error:
            raise StudioError(
                503, "output_unavailable", "The output folder is unavailable."
            ) from error
        folder = history.folder(output)
        builds = history.read(folder)
        files = {
            kind: _digest(directory / "interior.pdf")
            for kind, directory in (("interior", output), (RELEASE, release))
        }
        present = {kind: _newest(builds, kind, digest) for kind, digest in files.items()}
        saved: dict[str, history.Source] = {}  # The saved book on each build's paper.
        rows = []
        for position, build in enumerate(builds):
            within = history.INTERIOR if build.kind != RELEASE else tuple(history.PARTS)
            earlier = builds[:position]
            before = next(
                (b for b in reversed(earlier) if build.kind != RELEASE or b.kind == RELEASE), None
            )
            if build.profile not in saved:
                profile = build.profile if build.profile in PROFILES else None
                saved[build.profile] = history.describe(
                    project, book_spec(project.printing, profile)
                )
            rows.append(
                {
                    "id": build.id,
                    "at": build.at,
                    "kind": build.kind,
                    "outcome": build.outcome,
                    "revision": build.revision,
                    "identity": build.identity,
                    "pdf_sha256": build.pdf,
                    "pages": build.pages,
                    "profile": build.profile,
                    "trim": build.trim,
                    "errors": build.errors,
                    "warnings": build.warnings,
                    "changes": before
                    and list(history.changes(before.source, build.source, within)),
                    "same_file": before is not None and before.pdf == build.pdf,
                    # The same source, page setup and tools must give the same file.
                    "differs": any(_same_making(b, build) and b.pdf != build.pdf for b in earlier),
                    "since": list(history.changes(build.source, saved[build.profile], within)),
                    "current": build.id == present.get(build.kind),
                }
            )
        return {
            "key": key,
            "revision": revision,
            "folder": folder.name,
            "kept": history.KEPT,
            # Files on disk that no record describes, such as those of a command-line build.
            "unrecorded": [kind for kind in files if files[kind] and not present[kind]],
            "builds": rows[::-1],
        }


def _same_making(one: history.Build, other: history.Build) -> bool:
    return one.identity == other.identity and (
        one.source.parts.get("tools") == other.source.parts.get("tools")
    )


def _newest(builds: tuple[history.Build, ...], kind: str, pdf: str | None) -> str | None:
    """The newest record of the file that stands in the folder now."""
    return next((b.id for b in reversed(builds) if b.kind == kind and b.pdf == pdf), None)


def _digest(path: Path) -> str | None:
    try:
        with open(path, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None
