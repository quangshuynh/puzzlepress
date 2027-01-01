"""The checks may not lean on the code they check."""

import ast
from pathlib import Path

import pytest

import puzzlepress

ROOT = Path(puzzlepress.__file__).parent
CHECKS = sorted((ROOT / "qa").glob("*.py"))

# What makes, plans, draws or already judges a book. A mistake there must not be able to
# hide itself by being part of the check.
MAKERS = (
    "answer_key",
    "batch",
    "coloring",
    "duplicates",
    "engines",
    "interior.build",
    "interior.design",
    "interior.engine",
    "interior.geometry",
    "interior.inspection",
    "interior.render",
    "interior.validation",
    "inventory",
    "preflight",
    "production",
    "publication",
    "publishing.identity",
    "publishing.package",
    "publishing.readiness",
    "publication_verification",
    "quality",
    "wordsearch.generation",
    "wordsearch.validation",
)
# Shared vocabulary: the authored source, the print profile and how English counts.
SHARED = {
    "coloring_config",
    "composition",
    "content",
    "identity",
    "interior.spec",
    "models",
    "pdfium",
    "publishing.text",
}


def imports(path):
    """Every puzzlepress module a file imports, as "package.module"."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for name in node.names:
                if name.name.split(".")[0] == "puzzlepress":
                    yield name.name.partition(".")[2]
        elif isinstance(node, ast.ImportFrom) and node.level == 2:
            if node.module is None:
                yield from (name.name for name in node.names)
            elif (ROOT / node.module.replace(".", "/") / "__init__.py").is_file():
                yield from (f"{node.module}.{name.name}" for name in node.names)
            else:
                yield node.module
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("puzzlepress"):
            yield (node.module or "").partition(".")[2]


@pytest.mark.parametrize("path", CHECKS, ids=lambda path: path.stem)
def test_no_check_uses_the_code_that_made_the_book(path):
    found = {
        module
        for module in imports(path)
        for maker in MAKERS
        if module == maker or module.startswith(f"{maker}.")
    }
    assert found == set()


def test_what_the_checks_share_with_the_engine_is_a_short_list():
    assert {module for path in CHECKS for module in imports(path)} <= SHARED


def test_the_list_of_makers_names_real_modules():
    for maker in MAKERS:
        path = ROOT.joinpath(*maker.split("."))
        assert path.with_suffix(".py").is_file() or (path / "__init__.py").is_file(), maker
