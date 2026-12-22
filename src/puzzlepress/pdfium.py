"""The one gate to PDFium (pypdfium2), used by page previews and the quality checks.

PDFium is not thread-safe, so every call into it, from any module and any thread,
runs while `LOCK` is held. The library loads on first use, so commands that never
open a PDF do not pay for it.
"""

from threading import Lock
from types import ModuleType

LOCK = Lock()


class PdfiumUnavailable(Exception):
    """pypdfium2 cannot be imported (a broken installation)."""


def load() -> ModuleType:
    """The pypdfium2 module. Call with `LOCK` held: importing it initialises PDFium."""
    try:
        import pypdfium2
        import pypdfium2.raw  # noqa: F401  (callers read `pypdfium2.raw`)
    except ImportError as error:
        raise PdfiumUnavailable(str(error)) from error
    module: ModuleType = pypdfium2
    return module
