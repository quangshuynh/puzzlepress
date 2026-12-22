"""Another grid for the same words: one puzzle, or every puzzle nobody has approved.

A puzzle's variant number is the only thing that changes, so its words, title, level and page
stay, and so does every other puzzle. Nothing here writes a file or picks a "better" grid.
"""

from collections.abc import Collection
from dataclasses import replace

from .content import MAX_VARIANT, PuzzleDefinition
from .errors import ProjectError, ValidationIssue
from .models import Project
from .validation import validate_project


def with_variant(project: Project, puzzle_id: str, variant: int) -> Project:
    """The same book with one puzzle's variant set. Raises ProjectError."""
    content = project.word_search
    if content is None or all(puzzle.id != puzzle_id for puzzle in content.puzzles):
        message = f"The book has no puzzle {puzzle_id}."
        raise ProjectError((ValidationIssue("word_search.puzzles", "reference", message),))
    return _changed(
        project,
        [replace(p, variant=variant) if p.id == puzzle_id else p for p in content.puzzles],
    )


def redraw_others(project: Project, approved: Collection[str]) -> Project:
    """The same book with the next variant for every puzzle outside `approved`."""
    puzzles = project.word_search.puzzles if project.word_search else ()
    return _changed(
        project,
        [
            p if p.id in approved else replace(p, variant=(p.variant + 1) % (MAX_VARIANT + 1))
            for p in puzzles
        ],
    )


def _changed(project: Project, puzzles: list[PuzzleDefinition]) -> Project:
    content = project.word_search
    changed = replace(content, puzzles=tuple(puzzles)) if content else None
    return validate_project(replace(project, word_search=changed).to_dict()).require_project()
