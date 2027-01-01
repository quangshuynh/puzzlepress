"""Build a book again in a fresh process and compare the two files.

A clock, a leftover from an earlier build or a collection without a fixed order can change
a file although its source did not change. A new interpreter with another hash seed shares
none of these with the build under test.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .model import Finding, Problem

REBUILD = "Build the book again, and check the new file."
REPORT = (
    "Do not publish this file. Please report it to the PuzzlePress project with the version "
    "you use: the same source must always give the same file."
)


def built_again(
    source: Path, profile: str, pdf: bytes, identity: str | None, seconds: float = 900
) -> Finding:
    """Build `source` once more and compare the result with `pdf`.

    `identity` is the interior identity recorded with `pdf`. It tells a file built from
    another source apart from one that changes by itself.
    """
    seed = "1" if os.environ.get("PYTHONHASHSEED") == "0" else "0"
    with tempfile.TemporaryDirectory(
        prefix="puzzlepress-again-", ignore_cleanup_errors=True
    ) as folder:
        command = [sys.executable, "-P", "-m", "puzzlepress", "book", "build", str(source)]
        command += ["--output", folder, "--profile", profile, "--no-report"]
        try:
            done = subprocess.run(
                command,
                env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=seconds,
                # Studio may run without a console; do not flash one on Windows.
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            return Finding.not_evaluated(
                f"The second build was stopped after {seconds / 60:.0f} minutes."
            )
        except OSError as error:
            return Finding.not_evaluated(f"The second build could not start: {error}")
        if done.returncode != 0:
            said = " ".join(done.stderr.decode("utf-8", "replace").split())
            message = f"The saved source does not build any more: {said[:300] or 'no reason given'}"
            return Finding("", [Problem(message, "Correct the source, then build the book again.")])
        again = (Path(folder) / "interior.pdf").read_bytes()
        manifest = json.loads((Path(folder) / "interior.json").read_text(encoding="utf-8"))
    if again == pdf:
        return Finding("Building the source again in a new process gave this file, byte for byte.")
    if manifest["interior_identity"] != identity:
        message = (
            "The saved source builds a different book: it was edited after this file was built, "
            "or the file was built with another print profile or PuzzlePress version."
        )
        return Finding("", [Problem(message, REBUILD)])
    return Finding("", [Problem("Building the same source again gave a different file.", REPORT)])
