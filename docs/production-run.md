# Production run, previous-book duplicates and photographs

## Puzzle inventories

`puzzle inventory SOURCE` lists a book's puzzles as normalized word sets and grids.
SOURCE is a project (`book.yaml` or its folder; puzzles are regenerated, so the
inventory is authoritative), an interior PDF, a release folder holding
`interior.pdf`, or a saved inventory `.json`. Sources are only read.

PDF import reads text with positions. A page yields a puzzle only when it holds a
rectangular letter grid and a word list and every listed word is found in that
grid; otherwise it is `unverified` with the reason. Image-only (scanned) or
unreadable pages, grids without word lists (usually solutions) and pages without
puzzles are listed. Coverage is:

| Status | Meaning |
| --- | --- |
| `complete` | project source with every puzzle generated, or a PDF whose verified count equals `--expected-puzzles` with nothing unverified or unreadable |
| `unconfirmed` | a PDF with nothing wrong, but no expected count was given |
| `incomplete` | anything unverified, unreadable, or a count mismatch |

Spread layouts (word list facing the grid) are paired. PDFs not made by
PuzzlePress may not extract; they are then reported incomplete, never assumed.

## Comparison

`puzzle compare PROJECT --previous SOURCE [...]` compares every new puzzle with
every previous puzzle and new puzzles pairwise.

- Exact: equal word sets (order and spaces ignored) or equal grids, including
  rotations and mirror images.
- Near: word Jaccard >= `--near-jaccard` (0.6); word overlap (shared / smaller
  set) >= `--near-overlap` (0.8) with >= `--min-shared` (3) shared words; grid
  agreement (same letter in the same cell, best symmetry) >= `--near-grid` (0.5;
  random grids agree near 0.04).

The report (`duplicate-report.json`/`.md` with `--output`) lists puzzles examined,
exact and near duplicates, unverified puzzles and recommended replacements (how
many shared words to swap, with unused words from the same bank). It is `clean`
only when nothing matched and every source's coverage is complete. It also names, book by
book, the words an earlier book already asked for. A series may use a word again, so this
never changes the verdict; `book produce` puts the count under manual review. Exit 0 only
when clean. These measures flag candidates for review; they are not an
originality guarantee.

## Photographs

`cover photos PROJECT --manifest FILE` (or `--photo PATH`, repeatable) checks
only the files named; folders are never scanned. A manifest:

```yaml
photo_manifest_version: 1
base_directory: 'E:\cameras'      # optional; else relative to the manifest
photos:
  - path: '2025\Track Day\IMG_0412.JPG'
    role: cover                   # cover | interior
```

Each file is read, never modified: present, JPEG/PNG within the import limits,
upright pixels, aspect ratio, and the DPI it delivers when it fills the book's own
front panel with bleed (cover) or its page inside the margins (interior). Below 300 DPI
warns; below 150 is an error. `--import` copies usable files into `cover-assets/`
(content-addressed, never overwriting). Crop with the cover `crop` or photo
elements, and add a [watermark](cover.md#watermark). Nothing is uploaded.

## One-command production

```text
puzzlepress book produce PROJECT --output DIR [--previous SOURCE ...]
    [--expected-puzzles N] [--photos MANIFEST] [threshold flags] [--json]
```

Writes to DIR: `interior.pdf` (puzzles and solutions), `interior.json`,
`preflight.json`, `cover.pdf`/`cover.json`/`cover-preflight.json` (when a cover is
configured), `quality-report.json`/`.md` ([what a second PDF reader found](quality-report.md)),
`answer-key.md` (row, column and direction of every word, puzzle by puzzle, also for a book
that prints no solutions), `duplicate-report.json`/`.md`, `photo-check.json` (with `--photos`),
`publishing-validation.json`/`.md` and `production.json` (inputs, toolchain, what the
release was made from and every file's SHA-256). `source` holds a digest of the interior
design, the cover and the publishing details, which the build identity leaves out, so a
later edit to any of them can be named. DIR must not overlap the project, any `--previous` source or
the photo archive (the manifest's `base_directory`, else the manifest's folder), and is reused only for the same book.

`publishing-validation` separates blocking failures (failed or unevaluated error
rules, duplicates, incomplete coverage, a missing cover, unusable photos, an
answer-key mismatch), warnings, and manual review (content, Print Previewer,
proof, cover appearance, rights and metadata). It names under `verified` only
what passed. The answer key is read back from the built PDF: every puzzle needs
one solution grid with the same letters whose marked letters spell every listed
word and nothing else. The words come from the source, so they may be printed in any
capitals. A book with `solutions.placement: omit` has no such check, and manual review says
that its readers need the answers another way. Exit 0 only with no blocking failure. Nothing contacts
Amazon.

Determinism: no times are recorded and PDFs are rendered in ReportLab invariant
mode, so the same source, seed and toolchain (engine, ReportLab, Pillow, fonts)
give byte-identical files. A different toolchain version can change PDF bytes;
`production.json` records it. Word-search pages are also compressed, so another zlib
library can write the same pages as different bytes: Python 3.14 on Windows uses zlib-ng,
Python 3.13 the classic zlib. Compare digests between machines with the same Python version.

### Coloring books

`book produce` packages a coloring book with the same writers and checks, and a
different shape of run (`puzzlepress.production.coloring`). `--previous`,
`--expected-puzzles` and `--photos` compare word-search puzzles and photographs
and are refused for coloring books (`not_applicable_for_engine`).

| File | Content |
| --- | --- |
| `interior.pdf`, `interior.json`, `preflight.json` | Interior and its coloring preflight (`puzzlepress-kdp-coloring` v3) |
| `cover.pdf`, `cover.json`, `cover-preflight.json` | Cover, when configured |
| `artwork-integrity.json` | Each printed drawing: pinned original SHA-256, prepared pixel digest, pixels, bits, DPI, placement, pages and its preflight findings; the integrity rules' outcomes |
| `artwork-duplicates.json`/`.md` | Same file under two entries, drawings on several pages, look-alike pairs (heuristic), and anything not compared |
| `publishing-readiness.json`, `kdp-metadata.json` | Readiness of the run's own files, and the KDP field values (with a publishing section) |
| `publishing/` | The KDP package (only when readiness passes; see publishing.md) |
| `publishing-validation.json`/`.md` | Blocking, warnings, manual review, verified |
| `production.json` | Version 2: `engine`, `environment` (Python, Pillow, zlib), status (`ready_for_manual_kdp_submission` or `blocked`), package path, the guarantee statement and every file's SHA-256, including `publishing/` |

The run is all-or-nothing. Everything is written to a staging directory (beside DIR for a
coloring book, inside it for a word search), every file is read back against the manifest,
and only then is the new release moved into place; the previous output stays until then. A
word-search run replaces the files it makes, removes those an earlier release listed and
this one does not make, and leaves every other file in DIR alone. If a file is open in
another program nothing is replaced, and the message names it. A failed or
interrupted run removes its staging directory and leaves DIR as it was. A lock
file `.<DIR name>.produce.lock` beside DIR refuses a second run for the same output
(`production_in_progress`); the OS releases it when a run dies, and an abandoned
record from this host is reclaimed. Studio runs the same production as a job in a
worker process ([production jobs](production-jobs.md)). A completed run with
blocking findings, an error in the page check among them, is written in full but reported
as `blocked`, and no package is written. Manual review always lists the artwork, Print Previewer, printed-proof,
cover and rights items: automated checks cannot guarantee KDP acceptance or judge
a drawing. When the previous run recorded another Python, Pillow or zlib, a warning
says the files differ for that reason (coloring PDF bytes depend on deflate).
