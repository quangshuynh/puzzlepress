# Your first book, from source to print files

This walkthrough builds a complete word-search book from a demo that is already in this
repository: [`books/cover-demo`](../books/cover-demo/book.yaml), 20 puzzles about the
harbour, 35 pages, with a cover. Everything runs on your computer. Nothing is uploaded.

## Before you start

You need Python 3.11 or newer. Studio also needs Node.js
([Quick start](../README.md#quick-start)), but this walkthrough does not. In a terminal, in the
repository folder:

| Step | Windows (PowerShell) | macOS, Linux |
| --- | --- | --- |
| Create an environment | `python -m venv .venv` | `python3 -m venv .venv` |
| Activate it | `.\.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |
| Install | `python -m pip install -e .` | `python -m pip install -e .` |

After that, every command below is the same on all systems; paths with `/` also work in
PowerShell. If PowerShell refuses to run the activation script, skip it and write
`.\.venv\Scripts\python.exe` for `python` and `.\.venv\Scripts\puzzlepress.exe` for
`puzzlepress`.

## 1. Look at the book (writes nothing)

```text
puzzlepress validate books/cover-demo
puzzlepress puzzle batch books/cover-demo
puzzlepress book plan books/cover-demo
```

`validate` checks `book.yaml`. `puzzle batch` prints every grid with its words and what
to look at. `book plan` lists the 35 pages in order, with their printed numbers and the
page of each solution.

The same source always gives the same book: run a command twice and compare.

## 2. Build the pages

```text
puzzlepress book build books/cover-demo
```

This writes four files to `build/cover-demo/`, which Git ignores:

| File | Content |
| --- | --- |
| `interior.pdf` | The pages to print |
| `interior.json` | What they were built from |
| `quality-report.md` | What a second PDF reader found on them |
| `quality-report.json` | The same, for programs |

Open the PDF, then the report. PuzzlePress opens its own PDF again with another reader,
solves every puzzle from the printed letters and measures margins, type and overlaps
([all checks](quality-report.md)). The demo passes with four warnings, which are real:

- The copyright page still says "Placeholder".
- HULL can be found twice in puzzle 1, and COD hides inside HADDOCK in puzzle 15. The demo
  keeps the first version of the grid generator. A new book of yours uses the second, which
  puts every word in exactly one place
  ([both versions](word-search.md#placement-and-limits)).
- Nobody has listed words to keep out of the grids.

## 3. Check the pages for KDP

```text
puzzlepress book preflight books/cover-demo
```

Preflight compares the file with the Amazon KDP rules that PuzzlePress knows: trim size,
margins for this page count, fonts, line weights. It writes `preflight.json` beside the PDF
(add `--no-write` to only look) and ends with exit code 0 when the file is ready.

## 4. Build the cover

```text
puzzlepress cover build books/cover-demo
puzzlepress cover preflight books/cover-demo
```

The spine width comes from the pages you just built, so build the interior first and
again after every change to the book. This adds `cover.pdf`, `cover.json` and
`cover-preflight.json`.

## 5. Or do all of it at once

```text
puzzlepress book produce books/cover-demo --output build/first-book
```

`book produce` runs steps 2 to 4 into a folder of its own and builds the pages twice to
prove that they come out the same. It also writes `answer-key.md` (where every word is) and
`publishing-validation.md`, which sorts everything into what blocks, what to look at and what
was verified. Add `--previous path/to/an-earlier-book` to compare the puzzles with books you
already made ([production run](production-run.md)).

## 6. What is left for you

```text
puzzlepress publish inspect books/publishing-demo
```

This writes nothing and ends with exit code 1, because the demo is not ready. It lists the
files that were not built yet, and what only an author can decide, here for a demo with KDP
details: who made the text and pictures, the rights, the ISBN. PuzzlePress never fills
these in ([publishing](publishing.md)).

Uploading to KDP is a manual step, by you, on Amazon's website. PuzzlePress has no login and
sends nothing. Passing its checks does not mean that Amazon will accept a book: look at the
files in KDP's Print Previewer and order a printed proof first.

## Which commands write files

| Only read | Write into the output folder |
| --- | --- |
| `validate`, `inspect`, `puzzle batch`, `puzzle compare`, `book plan`, `book audit`, `cover inspect`, `publish validate`, `publish inspect` | `book build`, `book quality`, `book preflight`, `cover build`, `cover preflight`, `book produce`, `publish package` |

`puzzle compare` and `book audit` also write a report when you name a folder for it. The
output folder is `output.directory` in `book.yaml`, here `build/`, or `--output`. Builds never
change the book's source; only `book new`, `plan approve` and `cover import` write beside it.
Do not commit generated files.

## Your own book

```text
puzzlepress book new books/my-book --type word_search --title "My First Word Searches"
puzzlepress book build books/my-book
```

The first command writes a small starter book to `books/my-book/book.yaml`; the second
builds it. It ends with exit code 1 although the files are written: the quality report finds
the starter puzzle, which is a placeholder. Write your words under `banks` in `book.yaml`, each
with an ID of its own, and list those IDs in a puzzle's `target_ids`
([batch quality](batch-quality.md) describes the whole section). A new book has no cover, so
`book produce` reports it as blocked until you design one. The page is 8.5 x 11
inches unless you name another one with `--profile` (`puzzlepress book profiles` lists all of
them). To write in a browser instead of a text editor, install Studio
([quick start](../README.md#quick-start)), start `puzzlepress-studio` and choose **New book**
([Studio](studio.md)).

[Production scale](production-scale.md) describes the way from a plan to a finished book, and
which steps need a person.
