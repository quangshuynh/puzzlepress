"""Renames that outlast a brief "in use".

Windows refuses to rename a file, or a folder that holds one, while another program (a virus
scanner, a PDF viewer, a Studio page) has it open. Finished work should not be lost to that.
"""

import os
import time
from pathlib import Path

ATTEMPTS = 60
PAUSE = 0.05  # Seconds between attempts: three in all before the refusal stands.


def replace_when_free(source: Path, target: Path) -> None:
    """`os.replace`, tried again while permission is refused; the last refusal is raised."""
    for left in range(ATTEMPTS - 1, -1, -1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(PAUSE)
