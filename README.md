<p align="center">
  <img src="docs/images/puzzlepress-logo.png" alt="PuzzlePress icon" width="256">
</p>

# PuzzlePress

[![CI](https://github.com/quangshuynh/puzzlepress/actions/workflows/ci.yml/badge.svg)](https://github.com/quangshuynh/puzzlepress/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Ruff](https://img.shields.io/badge/lint-Ruff-261230.svg)](https://docs.astral.sh/ruff/)
[![mypy: strict](https://img.shields.io/badge/mypy-strict-blue.svg)](https://mypy-lang.org/)

PuzzlePress is a deterministic Python engine and local publishing studio for
themed puzzle books. Plan a book from research to an approved blueprint, validate
authored projects, generate verified word searches,
compose them into an ordered book, build a deterministic print interior PDF, check
every printed page with a second PDF reader, proof the real pages, build a full-wrap
paperback cover around your own photograph, and assemble a verified package for manual
KDP upload, all locally.

Coloring books use the same pipeline: import and prepare your own line art,
arrange drawings and section dividers in Studio's Pages composer, build a lossless
interior, design the cover, declare artwork origin and rights, and produce a
verified package with `book produce`. See
[Creating and Publishing a Coloring Book](docs/coloring-publishing.md).

**Latest interval (12): publishing quality, automated validation and book production.**

- Every interior build ends with a [quality report](docs/quality-report.md). A second PDF
  reader solves each puzzle from the printed letters and checks answers, page references,
  order, margins, overlaps and leftover placeholder text against the source alone.
- New books draw [generation 2](docs/word-search.md#generation-2) grids: each listed word in
  exactly one place, kept-out words in none, directions spread. Older books keep their grids.
- Studio redraws one puzzle at a time, keeps the grids you approved, deals out themes and
  levels for a whole book, and records every build with what changed since the last.
- Interiors print at all sixteen standard KDP paperback sizes with your own margins, and can
  have a contents page and running heads.
- `book produce` turns a source into interior, solutions, cover, answer key and checked
  evidence in one command, builds it twice to prove that it repeats, and refuses a book with
  errors. [The same steps](docs/production-scale.md#the-same-steps-for-every-book) serve every
  book; the ones that need a person are marked.

## Quick start

Requires Python 3.11+. The Studio build also requires Node.js 22+.
From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,studio,web-test]"
cd studio
npm.cmd ci
npm.cmd run build
cd ..
.\.venv\Scripts\puzzlepress-studio.exe
```

Open **http://127.0.0.1:8000/books** and choose **Garden Word Searches**.
After setup, start the Studio with the last command alone. One local Python
process serves the UI and API. On Linux/macOS use `.venv/bin/python`,
`.venv/bin/puzzlepress-studio` and `npm`.

Each new terminal needs the virtual environment activated before a plain `puzzlepress` works:
`.\.venv\Scripts\Activate.ps1`, or `source .venv/bin/activate` on Linux/macOS.

New here? [Your first book](docs/first-book.md) builds a demo from its source to checked print
files, step by step, with the CLI alone.

For CLI-only use, install with `python -m pip install -e .` and activate the
virtual environment. Runtime dependencies are PyYAML, ReportLab (PDF output),
pypdf (structural PDF inspection), pypdfium2 (page previews and independent quality
checks) and Pillow (photograph decoding). The `studio` extra adds FastAPI and uvicorn.

## CLI

```text
puzzlepress --version
puzzlepress book new books/my-book --type word_search --title "My First Word Searches"
puzzlepress validate tests/fixtures/legacy-automotive
puzzlepress inspect books/garden-demo
puzzlepress puzzle generate --width 10 --height 8 --seed 2026 --word ENGINE --word PISTON --solution
puzzlepress puzzle batch books/garden-demo --json
puzzlepress puzzle batch books/garden-demo --strict-quality
puzzlepress book plan books/composition-demo
puzzlepress book plan books/composition-demo --json
puzzlepress book build books/composition-demo
puzzlepress book build books/composition-demo --output build/demo-interior --json
puzzlepress book preflight books/composition-demo
puzzlepress book preflight books/composition-demo --json --no-write
puzzlepress book quality books/composition-demo --reproduce
puzzlepress book build books/cover-demo
puzzlepress cover inspect books/cover-demo
puzzlepress cover build books/cover-demo
puzzlepress cover preflight books/cover-demo
puzzlepress cover import books/my-book ~/Pictures/harbour.jpg
puzzlepress publish validate books/publishing-demo
puzzlepress publish inspect books/publishing-demo
puzzlepress publish package books/publishing-demo --zip
puzzlepress book produce books/cover-demo --output build/cover-demo-production
python tests/production_book.py build/synthetic/books/production
puzzlepress plan inspect build/synthetic/books/production
puzzlepress plan report build/synthetic/books/production --json
puzzlepress plan approve books/my-book --identity pp1-planning-sha256-...
puzzlepress plan handoff books/my-book --json
puzzlepress plan production build/synthetic/books/production
puzzlepress puzzle inventory releases/my-first-book --expected-puzzles 60 --output inv.json
puzzlepress puzzle compare books/my-book --previous releases/my-first-book --expected-puzzles 60
puzzlepress cover photos books/my-book --manifest approved-photos.yaml --import
puzzlepress book produce books/my-book --output build/production --previous inv.json
puzzlepress book audit books/my-book --previous ../books/volume-1 --report build/audit
```

Previous-book duplicate checks, photo manifests, cover watermarks and the one-command
production run are described in [docs/production-run.md](docs/production-run.md).
`book audit` reviews an existing or published book (listing, page count, difficulty
facts, series repeats, evidence) as prioritized recommendations, read-only:
[docs/book-audit.md](docs/book-audit.md).

Lines with `books/my-book` or `releases/` need a book of your own. These commands write; the
others only read, except that `puzzle inventory`, `puzzle compare` and `book audit` save a report
when you name a place for it. Output goes to the project's output directory
(for the demo above `build/composition-demo/`) or to `--output`.

| Command | Writes |
| --- | --- |
| `book new` | A new folder with a starter `book.yaml` |
| `book build` | `interior.pdf`, `interior.json` and the quality report |
| `book quality`, `book preflight` | Their reports beside the interior; nothing with `--no-write` |
| `cover build`, `cover preflight` | `cover.pdf`, `cover.json`; `cover-preflight.json` |
| `cover import` | A copy of a photograph or font in the project's `cover-assets/`; so does `cover photos --import` |
| `book produce` | One release folder with every file above, the answer key and the evidence |
| `publish package` | `publishing/` (and `publishing.zip`), only when the package is ready |
| `plan approve` | Your approval, in `planning.yaml` |

Exit codes: **0** success, **1** expected configuration or generation failure or a book that is
not ready, **2** usage error. `composition-demo` has 11 pages, so its preflight exits 1: valid,
but the paperback minimum is 24 pages. Batch quality findings are warnings unless
`--strict-quality` is used. `book plan` exits 1 when a puzzle fails to generate, still printing
the plan. `book build` exits 1 with structured diagnostics (overflow, digest mismatch, invalid
profile) and writes nothing. When only the page check finds errors, as in a new book whose
starter puzzle still has to be replaced, it writes the files and exits 1. `plan report` exits 0 only for a plan that is ready for approval or
approved. `python -m puzzlepress` is also supported.

## Web Studio

- Plan the book first: research notes, audience, comparable books, themes,
  vocabulary, puzzle allocation and difficulty, with coverage charts, gate-by-gate
  readiness, production feasibility and an explicit, identity-bound approval.
- Create word-search and coloring books; discover local projects and inspect metadata,
  validation and build identity.
- Edit puzzle titles, themes, IDs, ordered targets and reusable word-bank entries; pick words
  from a bank and see where else each is used.
- Add, remove and reorder puzzles; select and configure shared difficulty profiles; see and
  set themes and levels for the whole book.
- Try another grid for one puzzle beside the current one, or redraw every puzzle you have not
  approved.
- Validate unsaved drafts, with each problem linked to its page, puzzle and field; preview
  them, then save with stale-source protection.
- Generate and inspect real grids, exact seeds and independent verification.
- Toggle authoritative solutions with highlighted paths and a coordinate register.
- Review quality findings, screening completeness, reuse and similarity reports.
- Compose the book: front matter, a contents page, puzzle order, theme dividers, solutions,
  back matter, page numbers and running heads.
- Preview the verified publication plan: every logical page, its side and its number.
- Design the interior: puzzle-page layouts (one page or a word-list spread), four
  solutions per printed page by default (1, 2, 4, 6 or 8), themes with accents,
  banners, frames and decoration printed in black ink, previewed from Python's PDF
  ([interior design](docs/interior-design.md)).
- Choose a KDP page size, white or cream paper and your own margins.
- Build the interior, then proof real rendered pages: thumbnails, spreads, zoom, margin
  overlays, and preflight and quality findings linked to pages.
- See every build of the book and what changed in the source since then.
- Design the cover from your own photograph: crop by drag, slider or keyboard, type
  presets, live preview of the real cover PDF, bleed/safe/spine/barcode overlays,
  spine width from the interior, effective DPI, then build and preflight it.
- Prepare KDP metadata with Python findings beside each field, declare AI content,
  confirm rights, see exactly what blocks publishing and export the package. A page with an
  error is never exported.

[`publishing-demo`](books/publishing-demo/book.yaml) is a 35-page book with a
full-wrap cover over a synthetic stand-in photograph and complete KDP metadata;
its interior and cover are KDP ready under the modeled rules, and it awaits a
person's AI disclosure and confirmations before it can be packaged.
[`cover-demo`](books/cover-demo/book.yaml) has the same puzzles with 14 x 14 grids;
its interior and cover are KDP ready under the modeled rules.
[`composition-demo`](books/composition-demo/book.yaml) is a small composed book:
front matter, four puzzles, grouped solutions and a notes page.
[`garden-demo`](books/garden-demo/book.yaml) has two themed puzzles without a
composition. [`tests/production_book.py`](tests/production_book.py) writes a
SYNTHETIC 60-puzzle production book with an unapproved plan. None is presented as a
finished publishing product. Real books, such as the automotive word search, live
in the separate private book repository (`quangshuynh/puzzlepress-books`) and are
opened by path or with `puzzlepress-studio --books` ([production scale](docs/production-scale.md)).

Open a book and choose **Puzzles**. Make changes, **Validate draft**, then **Preview
draft** to inspect the grid and quality. **Save changes** validates again and
reloads the persisted source. Drafts survive project tabs; **Revert draft** discards
unsaved work deliberately. Saves canonicalize YAML, including removal of comments
and original formatting. See the [editing workflow](docs/studio.md#authoring-workflow).

Choose **Book** to compose. Reorder puzzles, edit matter and set solution and
numbering policy, then **Preview plan**. The plan is not a print preview: it states
what belongs in the book and in what order, not how pages are laid out. Composition
edits share the same draft, validation and save. See [book composition](docs/book-composition.md).

### A look inside

<p>
  <a href="docs/images/studio/draft-preview.png"><img src="docs/images/studio/draft-preview.png" alt="Visual editor beside an unsaved generated puzzle and authoritative solution" width="48%"></a>
  <a href="docs/images/studio/redraw.png"><img src="docs/images/studio/redraw.png" alt="The grid in the book beside a newly drawn one with the same words, each with its findings" width="48%"></a>
</p>
<p>
  <a href="docs/images/studio/themes-and-levels.png"><img src="docs/images/studio/themes-and-levels.png" alt="Puzzles counted by theme and level, above the list of puzzles" width="48%"></a>
  <a href="docs/images/studio/composer-plan.png"><img src="docs/images/studio/composer-plan.png" alt="Book composer beside an unsaved publication plan with sections, sides and page numbers" width="48%"></a>
</p>
<p>
  <a href="docs/images/studio/print.png"><img src="docs/images/studio/print.png" alt="Print proof: structural valid, KDP not ready, the rendered title page and preflight findings" width="48%"></a>
  <a href="docs/images/studio/print-spread.png"><img src="docs/images/studio/print-spread.png" alt="Facing-page spread of a puzzle and a solution page with live-area and KDP margin overlays" width="48%"></a>
</p>
<p>
  <a href="docs/images/studio/quality-report.png"><img src="docs/images/studio/quality-report.png" alt="Quality report of a built interior: warnings with their pages, and the checks that passed" width="48%"></a>
  <a href="docs/images/studio/build-history.png"><img src="docs/images/studio/build-history.png" alt="Earlier builds with their result and what changed in the source since then" width="48%"></a>
</p>
<p>
  <a href="docs/images/studio/cover-1440.png"><img src="docs/images/studio/cover-1440.png" alt="Cover Studio: photograph controls beside the rendered full-wrap cover" width="48%"></a>
  <a href="docs/images/studio/cover-overlays.png"><img src="docs/images/studio/cover-overlays.png" alt="Full-wrap cover with trim, folds, bleed, safe-area and barcode-corner overlays" width="48%"></a>
</p>
<p>
  <a href="docs/images/studio/publishing.png"><img src="docs/images/studio/publishing.png" alt="Publishing workspace: front cover, verdicts, KDP metadata form and readiness" width="48%"></a>
  <a href="docs/images/studio/publishing-export.png"><img src="docs/images/studio/publishing-export.png" alt="Exported package summary with files, digests and the KDP checklist" width="48%"></a>
</p>

Actual application captures from disposable demo projects. See the
[quality review](docs/images/studio/editor-quality.png),
[validation](docs/images/studio/editor-validation.png),
[puzzle ordering](docs/images/studio/composer-order.png),
[narrow composer](docs/images/studio/composer-390.png),
[preflight findings](docs/images/studio/print-findings.png) and
[narrow print proof](docs/images/studio/print-390.png),
[cover readiness](docs/images/studio/cover-readiness.png),
[narrow Cover Studio](docs/images/studio/cover-390.png),
[publishing findings](docs/images/studio/publishing-blocking.png) and
[narrow Publishing](docs/images/studio/publishing-390.png).

## Development

Install the development extras shown above. With the Python environment activated:

```text
python -m pytest --basetemp=.pytest_cache/tmp
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pip check
git diff --check
```

From `studio/`:

```text
npm ci
npm run check
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

`npm run check` runs strict TypeScript, ESLint and formatting checks. Browser tests
use real engine output and include accessibility, keyboard, responsive and solution
checks. For hot reload, run `npm run dev` alongside the Python server. Detailed
startup options, API contracts and test commands are in [Studio documentation](docs/studio.md).

CI covers Windows and Linux on Python 3.11, 3.13 and 3.14. On both systems it also builds
interiors, covers, a publishing package and one whole production from the clean checkout, and
reads the finished pages again with a second PDF reader. A separate job covers the frontend in
Chromium. Symlink tests skip when OS permission is unavailable.

## Architecture

```text
                 PuzzlePress Python core
                 /                     \
               CLI                Studio service
                                       |
                                FastAPI / uvicorn
                                       |
                                React / TypeScript
```

planning.yaml -> planning analysis -> readiness -> approved blueprint (handoff only;
no build reads it). Project -> generation -> quality -> composition -> publication plan -> layout -> PDF
-> preflight, and separately source + finished PDF -> quality report; built interior facts + photograph + cover section -> cover layout ->
cover.pdf -> cover preflight; metadata + fresh interior and cover preflight ->
readiness -> verified publishing package for manual KDP upload.
The print engine consumes the plan and the generated puzzles, verifies their
digests, lays out pages without repaginating and rejects content that does not fit.

Immutable Python models own validation, deterministic generation, identity,
quality and publication planning. The web adapter exposes existing reports; the browser renders them.
There is no JavaScript generator, solver, planner or second project validator. Build
identities include engine version and output-affecting inputs. Seeds travel over
HTTP as decimal strings. Source and disposable build directories stay disjoint.

Contracts: [book planning](docs/book-planning.md), [project format](docs/project-format.md), [word-search engine](docs/word-search.md),
[batch and quality](docs/batch-quality.md), [book composition](docs/book-composition.md),
[print interior](docs/print-interior.md), [interior design](docs/interior-design.md),
[preflight and preview](docs/preflight.md), [quality report](docs/quality-report.md),
[production run](docs/production-run.md), [book audit](docs/book-audit.md),
[paperback cover](docs/cover.md), [KDP publishing package](docs/publishing.md),
[Studio architecture](docs/studio.md), [coloring books](docs/coloring.md),
[coloring publishing](docs/coloring-publishing.md).
Contribution rules: [AGENTS.md](AGENTS.md). Current handoff: [CONTEXT.md](CONTEXT.md).

## Current limitations

ASCII A-Z targets, at most 100 definitions per batch within a 20,000,000-check work
budget, and bounded greedy generation
that can fail on feasible inputs. Quality is descriptive, with explicit scan
limits and no built-in prohibited-word list or automatic repair. Profile names
are authored settings, not calibrated difficulty scores.
Planning reports a plan larger than the 100-puzzle cap as unsupported rather than
raising the cap; its heuristics are review prompts, and no research is verified by
PuzzlePress.

Studio creates and edits projects only within its configured books root.
It has no arbitrary filesystem browser, accounts, cloud services or telemetry.
Drafts are in memory, without autosave or merge; conflicts require review and reload.
Use one Studio process per library. YAML comments and formatting are not preserved.
Frontend assets are built from this checkout. Interiors use KDP's sixteen standard
paperback sizes in black ink on white or cream paper (full bleed for coloring books only) and
one bundled sans family; books under 24 pages build with a KDP warning and fail KDP readiness. Preflight models a documented subset of
KDP rules; some official values are ambiguous (see [preflight](docs/preflight.md)).
Covers are RGB without CMYK conversion and print
spine text only from 80 pages and only when the spine holds 7 pt type.
Publishing is manual: no KDP login, upload, submission, ISBN purchase, category
taxonomy, keyword research or pricing (see [publishing](docs/publishing.md)).

## License

[MIT](LICENSE).
