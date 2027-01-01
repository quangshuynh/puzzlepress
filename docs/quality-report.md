# Quality report

Every interior build ends with a report on the finished PDF: whether each page is there,
whether every puzzle can be solved from the printed letters, whether every answer is
right, and what would print badly. It is written beside `interior.pdf` as
`quality-report.md` (to read) and `quality-report.json` (for programs), and Studio's
**Print proof** shows it beside the pages.

```text
puzzlepress book build PROJECT              # builds, then checks; --no-report skips it
puzzlepress book quality PROJECT            # checks an interior that is already built
puzzlepress book quality PROJECT --reproduce --json --no-write
```

`book quality` exits 1 when the report has errors. `book produce` always writes the full
report and stops on an error, on a check that could not be made, or on a second build
that differs. Exporting the [publishing package](publishing.md#package) makes the same
checks on the file it packs, except the second build, and stops the same way.

## How it stays independent

The report does not ask the engine whether it did well. PDFium, a second PDF reader, opens
the finished file and renders every page. What should be on the pages is worked out again
from `book.yaml` alone, by code that never sees the plan, the generated puzzles, the
layout or the renderer. Grids, word lists and marked answers are read from the printed
letters and lines, and each puzzle is solved from them. A test fails if a check ever
imports the code it checks.

[Preflight](preflight.md) answers another question: whether the file still matches its
build and KDP's published limits. Both run on every production build.

## What is checked

An **error** means the book is wrong or cannot print as it is. A **warning** means it
prints as written and the author should look. Every problem names its page, says what to do,
and names the Studio page and `book.yaml` field where there is one.

| Area | Check | Finds |
| --- | --- | --- |
| File | Printable file | A locked file, bookmarks, links or comments, transparency, or a file a second reader cannot open |
| | Page size | Pages of another size than the book's, turned pages, a misplaced cut line |
| | Page count | More pages than KDP prints at this size and paper; fewer than 24 (warning) |
| | Fonts | Fonts not embedded, or whose own licence flag forbids it |
| | Black ink only | Colour in a black-ink book |
| | Same source, same file | A second build, in a new process, that is not the same file byte for byte |
| Pages | Page order | Missing, repeated or displaced pages, and pages the source does not call for |
| | Blank pages | Unexplained or missing blanks, and longer runs than KDP accepts |
| | Page numbers | Wrong, missing or unwanted numbers; even numbers on the right (warning) |
| | Page references | Puzzle-to-answer, answer-to-puzzle and contents-page numbers that lead elsewhere |
| | Printed text | Titles, text and running heads that are missing, and text nobody wrote |
| | Finished text | The starter puzzle's "replace before publishing"; placeholder text and notes to oneself (warning) |
| | Promises in the text | Page numbers the text gets wrong; puzzle counts, grid sizes, word counts, directions, answers per page and "large print" that the book does not keep (warnings). A paragraph about one level or grid size is held against those puzzles |
| Puzzles | Puzzles and answers | A puzzle or answer that is not printed |
| | Word lists | Words missing from a printed list |
| | Letter grids | Wrong size, missing letters, characters other than A to Z, letters bolder or darker than the rest |
| | Every word can be found | A listed word that is not in its grid, or runs in a direction its level does not allow |
| | One place for each word | A listed word that can be found twice (an error in [generation 2](word-search.md#generation-2), which promises one place) |
| | Answers | Another grid, a word not marked, a mark on something else, bold letters that disagree with the outlines |
| | Clear word lists | A word inside another word of its list, forwards or backwards; words of one or two letters (warnings) |
| | Unwanted words | A word the book keeps out that a grid spells; a book that lists none (warning) |
| | Repeated puzzles | The same grid, also turned or mirrored; nearly the same grid or words; shared titles (warnings) |
| | Repeated words | Words used in more puzzles than the book allows, and puzzles made only of words from others (warnings) |
| | Difficulty | Puzzles whose words run in far fewer directions than their level allows; levels with very uneven word counts (warnings) |
| Print | Margins | Ink closer to an edge or the binding than KDP allows; ink inside the book's own margins (warning). A page of another size is not measured: nobody knows where it is cut |
| | Everything shows | Text or letters that are hidden or cut off on the rendered page; answer outlines that do not show in full or are nearly as pale as the paper; other lines that vanish and very pale text (warnings) |
| | Overlaps | Text, grids, straight, slanted or curved lines, or pictures printed over each other |
| | Type size | Type under 7 pt; grid letters under 12 pt (warning) |
| | Line weight | Lines under 0.75 pt |
| | Shading | Gray lighter than the 10% KDP suggests (warning) |
| | Pictures | A photograph the book asks for that is not printed, and a picture it does not ask for; pictures under 300 dots per inch (warning; preflight decides whether that blocks) |

KDP's limits come from one table in `interior/spec.py`; see
[print interior](print-interior.md). The 12 pt advice for grid letters is the minimum in
RNIB's clear-print guidance, and "large print" is held to 16 pt.

## Outcomes

Each check **passed**, has **warnings**, **failed**, **does not apply**, or was **not
evaluated**. A check that was not made never counts as passed: the report lists it, and
`complete` is false in the JSON. An ordinary build lists one, "Same source, same file",
because building twice takes twice as long; `--reproduce` or `book produce` makes it. When
`--reproduce` could not finish the second build, `book build` and `book quality` exit 1.

`verdict` is `passed`, `passed_with_warnings` or `failed`. The Markdown page also lists
every page with what it holds, and every puzzle with its level, grid, word count,
directions, page and answer page, for reading beside the PDF.

The JSON carries `kind: puzzlepress-quality-report` and `version: 1`, the source's build
identity, the print profile and the PDF's SHA-256, so a report can be matched to its file.
It has no dates and no paths; the same source gives the same report.

## In Studio

**Print proof** groups the problems, blocking ones first, with one instruction for each
kind. **Show page** turns the preview to the page; **Edit puzzle** opens the puzzle. The
strip of pages marks where problems are. A report that belongs to an earlier build says
so. **Check every page** makes one for an interior built without it.

## Limits

- It checks what can be measured. It does not proofread, judge whether a clue or a
  picture is good, look for trademarks, or replace a person reading a printed proof.
- Only plain statements in the book's text are held against the book. A program can
  misread prose, so apart from wrong page numbers these are warnings that quote the words.
- Letters are read from the text in the PDF, and the page is rendered to see that ink shows
  there. Whether the ink has the shape of that letter is not checked; the fonts are bundled
  and pinned by digest instead.
- A shape the book does not ask for is found when it crosses text, a grid or a picture, not
  when it stands alone on an empty part of the page.
- Unwanted words are the ones the author lists. PuzzlePress ships no list.
- In a coloring book the drawings themselves are compared by preflight, not here. Its
  report leaves the puzzle checks out.
- A clean report is not acceptance by Amazon KDP.

It takes about four seconds for a 95-page book of 60 puzzles on a desktop computer.
