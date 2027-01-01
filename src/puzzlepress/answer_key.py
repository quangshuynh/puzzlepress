"""Independent answer-key check of a built interior PDF, from its text alone.

The engine already verifies solutions against authoritative placements before it
draws them. This check reads the finished PDF instead, so it observes what will
print. For every puzzle of the book, a page must print its words beside a grid that
holds them all; one solution must show the same letters; and that solution's marked
(bold) letters must spell every listed word along a straight line and mark nothing
else. Grids that belong to no puzzle are reported too. Which texts are words comes
from the book's source, so capitals, titles and themes cannot be mistaken for them.
It never modifies the PDF.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .inventory import _LETTER, read_pdf_pages
from .models import Project
from .printed_list import TextItem, normalize_word
from .qa.words import appears, covered, occurrences


@dataclass(frozen=True)
class SolutionGrid:
    page: int
    rows: tuple[str, ...]
    marked: frozenset[tuple[int, int]]  # (column, row) of bold letters.
    order: tuple[float, float] = (0.0, 0.0)  # Reading order on the page.


@dataclass(frozen=True)
class AnswerKeyResult:
    puzzles: int
    solutions: int
    matched: int
    issues: tuple[str, ...] = field(default=())
    unreadable_pages: tuple[int, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.issues and 0 < self.puzzles == self.matched == self.solutions

    def to_dict(self) -> dict[str, object]:
        return {
            "complete": self.complete,
            "puzzles": self.puzzles,
            "solutions": self.solutions,
            "matched": self.matched,
            "issues": list(self.issues),
            "unreadable_pages": list(self.unreadable_pages),
        }


def _segments(row: list[TextItem]) -> list[list[TextItem]]:
    if len(row) < 2:
        return [row]
    gaps = [b.x - a.x for a, b in zip(row, row[1:], strict=False)]
    pitch = statistics.median(gaps)
    out: list[list[TextItem]] = [[row[0]]]
    for gap, item in zip(gaps, row[1:], strict=True):
        if gap > pitch * 1.8:
            out.append([item])
        else:
            out[-1].append(item)
    return out


def solution_grids(page: int, items: list[TextItem]) -> list[SolutionGrid]:
    """Split a page's letters into separate grids (stacked or side by side)."""
    letters = [i for i in items if _LETTER.match(i.text)]
    sizes = sorted({i.size for i in letters})
    # Grids of different dimensions share a page at different letter sizes.
    grids = [g for size in sizes for g in _grids(page, [i for i in letters if i.size == size])]
    return sorted(grids, key=lambda g: g.order)


def _grids(page: int, letters: list[TextItem]) -> list[SolutionGrid]:
    size = letters[0].size
    rows: list[list[TextItem]] = []
    for item in sorted(letters, key=lambda i: (-i.y, i.x)):
        if rows and abs(rows[-1][0].y - item.y) <= size * 0.3:
            rows[-1].append(item)
        else:
            rows.append([item])
    open_grids: list[dict[str, object]] = []
    done: list[list[list[TextItem]]] = []
    for row in rows:
        row.sort(key=lambda i: i.x)
        y = row[0].y
        for segment in _segments(row):
            x = segment[0].x
            target = None
            for grid in open_grids:
                last: list[TextItem] = grid["rows"][-1]  # type: ignore[index]
                pitch = grid["pitch"]
                dy = last[0].y - y
                limit = size * 3 if pitch is None else float(pitch) * 1.3  # type: ignore[arg-type]
                if len(last) == len(segment) and abs(last[0].x - x) <= size and 0 < dy <= limit:
                    target = grid
                    break
            if target is None:
                open_grids.append({"rows": [segment], "pitch": None})
            else:
                grid_rows: list[list[TextItem]] = target["rows"]  # type: ignore[assignment]
                if target["pitch"] is None:
                    target["pitch"] = grid_rows[-1][0].y - y
                grid_rows.append(segment)
    for grid in open_grids:
        done.append(grid["rows"])  # type: ignore[arg-type]
    out = []
    for grid_rows in done:
        if len(grid_rows) < 2:
            continue
        marked = frozenset(
            (c, r) for r, row in enumerate(grid_rows) for c, item in enumerate(row) if item.bold
        )
        first = grid_rows[0][0]
        out.append(
            SolutionGrid(
                page,
                tuple("".join(i.text for i in row) for row in grid_rows),
                marked,
                (-round(first.y), round(first.x)),
            )
        )
    return out


def marking_problem(words: Sequence[str], solution: SolutionGrid) -> str | None:
    """How the marked letters differ from the listed words; None when they are the same."""
    explained: set[tuple[int, int]] = set()
    missing = []
    for word in words:
        places = [set(covered(*s)) for s in occurrences(solution.rows, normalize_word(word))]
        shown = [place for place in places if place <= solution.marked]
        if not shown:
            missing.append(word)
        explained.update(*shown)
    if missing:
        return f"its solution does not mark {', '.join(missing)}"
    extra = len(solution.marked - explained)
    if extra:
        letters = "letter" if extra == 1 else "letters"
        return f"its solution marks {extra} {letters} outside the listed words"
    return None


def _texts(items: Iterable[TextItem]) -> set[str]:
    return {normalize_word(i.text) for i in items if not _LETTER.match(i.text)}


def check_answer_key(path: str | Path, project: Project) -> AnswerKeyResult:
    """Every puzzle of `project`, found by its words in the PDF, and its solution."""
    content = project.word_search
    assert content is not None
    source = Path(path)
    pages, skipped, _count = read_pdf_pages(source.read_bytes(), source.name)
    puzzles: list[tuple[SolutionGrid, set[str]]] = []  # A grid and the texts beside it.
    solutions: list[SolutionGrid] = []
    facing: tuple[int, set[str]] = (0, set())
    for page in pages:
        grids = solution_grids(page.number, page.items)
        texts = _texts(page.items)
        if facing[0] == page.number - 1:
            texts |= facing[1]  # A spread: the word list faces the grid.
        solutions += [grid for grid in grids if grid.marked]
        puzzles += [(grid, texts) for grid in grids if not grid.marked]
        facing = (page.number, set() if grids else texts)
    issues: list[str] = []
    printed: set[int] = set()
    used: set[int] = set()
    matched = 0
    for definition in content.puzzles:
        words = [entry.display for entry in content.entries_for(definition)]
        forms = {normalize_word(word) for word in words}
        place = next(
            (
                n
                for n, (grid, texts) in enumerate(puzzles)
                if n not in printed
                and forms <= texts
                and all(appears(grid.rows, form) for form in forms)
            ),
            None,
        )
        if place is None:
            issues.append(
                f"{definition.title}: no page prints its words beside a grid that holds them all."
            )
            continue
        printed.add(place)
        rows, number = puzzles[place][0].rows, puzzles[place][0].page
        answer = next(
            (n for n, s in enumerate(solutions) if n not in used and s.rows == rows), None
        )
        problem: str | None = "no solution shows the same letters"
        if answer is not None:
            used.add(answer)
            problem = marking_problem(words, solutions[answer])
        if problem is None:
            matched += 1
        else:
            issues.append(f"{definition.title} (PDF page {number}): {problem}.")
    issues += [
        f"PDF page {grid.page}: this puzzle is not in the book."
        for n, (grid, _) in enumerate(puzzles)
        if n not in printed
    ]
    issues += [
        f"PDF page {solution.page}: a solution belongs to no puzzle."
        for n, solution in enumerate(solutions)
        if n not in used
    ]
    unreadable = tuple(s.page for s in skipped if s.reason in ("no_text", "unreadable"))
    return AnswerKeyResult(len(content.puzzles), len(solutions), matched, tuple(issues), unreadable)
