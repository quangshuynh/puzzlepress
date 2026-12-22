"""The answer key as a page to read: where every word of every puzzle is.

It lists the authoritative placements with the page numbers the book prints. The same
answers are printed in the book's solutions, and the quality report solves every
printed puzzle again on its own, so this page never has to be trusted by itself.
"""

from .batch import BatchReport
from .models import Project
from .publication import PageKind, PublicationPlan
from .wordsearch.models import Direction

WAYS = {way: way.name.lower().replace("_", " ") for way in Direction}


def answers_markdown(project: Project, report: BatchReport, plan: PublicationPlan) -> str:
    """Raises ValueError for a book with a puzzle that was not generated."""
    results = {result.id: result for result in report.puzzles}
    pages = [page for page in plan.pages if page.kind is PageKind.PUZZLE]
    sections: list[str] = []
    words = 0
    for page in pages:
        ref = page.puzzle
        assert ref is not None
        puzzle = results[ref.id].puzzle
        if puzzle is None:
            raise ValueError(f"Puzzle {ref.id} was not generated.")
        placed = {placement.target_id: placement for placement in puzzle.solution.placements}
        words += len(puzzle.targets)
        size = puzzle.config.size
        answer = (
            "solution not printed in the book"
            if page.solution_page is None
            else f"solution on page {plan.pages[page.solution_page - 1].number.label}"
        )
        sections += [
            f"## {ref.ordinal}. {ref.title}",
            "",
            f"Page {page.number.label}, {size.width} x {size.height} letters, {answer}",
            "",
            "| Word | Row | Column | Reads |",
            "| --- | ---: | ---: | --- |",
        ]
        for target in puzzle.targets:
            place = placed[target.id]
            sections.append(
                f"| {target.display} | {place.start.y + 1} | {place.start.x + 1} "
                f"| {WAYS[place.direction]} |"
            )
        sections.append("")
    count = f"{len(pages)} puzzle{'' if len(pages) == 1 else 's'}"
    head = [
        f"# Answer key: {project.book.title}",
        "",
        f"{count}, {words} words. Each row says where the first letter of a word is and which "
        "way the word reads.",
        "Rows count from the top of the grid and columns from its left, both from 1.",
        "",
    ]
    return "\n".join([*head, *sections]).rstrip("\n") + "\n"
