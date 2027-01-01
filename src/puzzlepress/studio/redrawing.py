"""Studio adapter for drawing puzzles again: compare one, or replace every unapproved one.

Both work on the draft the author is editing and write nothing. A new grid is a new variant
number in the draft, so it is kept only when the author saves the book.
"""

from dataclasses import asdict

from puzzlepress.batch import generate_puzzle
from puzzlepress.editorial import evaluate_reviews, read_reviews
from puzzlepress.models import Project
from puzzlepress.redraw import redraw_others, with_variant

from .editing import DraftStore
from .service import StudioError, StudioService, solution_cells, verified


class RedrawService:
    def __init__(self, service: StudioService) -> None:
        self.service = service
        self.store = service.store
        self.drafts = DraftStore(service.store)

    def compare(self, key: str, source: object, puzzle: str, variant: int) -> dict[str, object]:
        """The grid a puzzle has in this draft beside the one another variant gives it."""
        current = self._draft(key, source)
        candidate = with_variant(current, puzzle, variant)
        with self.service.exclusive(wait=5):
            return {
                "puzzle": puzzle,
                "current": _shown(current, puzzle),
                "candidate": _shown(candidate, puzzle),
            }

    def others(self, key: str, source: object) -> dict[str, object]:
        """The draft with another grid for every puzzle not approved as this draft has it."""
        project = self._draft(key, source)
        document = read_reviews(self.store.source(key).parent).document
        with self.service.exclusive(wait=5):
            states = evaluate_reviews(project, document).puzzles
        kept = [review.puzzle for review in states if review.state == "reviewed"]
        redrawn = redraw_others(project, kept)
        # The seed as text, as every other answer gives it: a browser rounds large numbers.
        source = redrawn.to_dict() | {"build": {"seed": str(redrawn.build.seed)}}
        return {
            "source": source,
            "redrawn": [review.puzzle for review in states if review.puzzle not in kept],
            "kept": kept,
        }

    def _draft(self, key: str, source: object) -> Project:
        project = self.drafts.validate(key, source)
        if project.word_search is None:
            raise StudioError(422, "no_puzzles", "This project has no word-search definitions.")
        return project


def _shown(project: Project, puzzle: str) -> dict[str, object]:
    assert project.word_search is not None
    definition = next(p for p in project.word_search.puzzles if p.id == puzzle)
    result, findings = generate_puzzle(project, definition)
    return {
        "variant": definition.variant,
        "result": result.to_dict(),
        "verification": verified(result),
        "solution_cells": solution_cells(result),
        "findings": [asdict(finding) for finding in findings],
    }
