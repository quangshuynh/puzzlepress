# Print interior engine

`puzzlepress book build` turns a composed project into a print interior PDF. It
consumes the verified [publication plan](book-composition.md) and never changes
it: one physical page per plan entry, in plan order.

```text
project -> generation -> plan -> plan verification -> digest binding
        -> print specification -> layout -> layout validation
        -> PDF -> PDF inspection -> interior.pdf + interior.json
```

```text
puzzlepress book build books/composition-demo
puzzlepress book build books/composition-demo --output /tmp/demo --json
```

## Renderer contract

The plan decides what is on each page; the renderer decides where. Layout may
choose coordinates, grid scale and the arrangement of an already-planned
solution group. It never reorders, omits, inserts, merges or splits entries,
regroups solutions, changes numbering, regenerates puzzles or shrinks content
below profile minimums. Content that does not fit fails with a diagnostic.

Code lives in `puzzlepress.interior`: `spec` (profiles, units, KDP constraints),
`fonts`, `text` (wrapping), `geometry`, `engine` (layout), `validation`,
`render` (ReportLab), `inspection` (pypdf) and `build` (pipeline and writer).
`build_interior(project, spec, source_directory=None)` is pure (the directory
is read only for styled photographs); `write_interior` is the only writer.
`sample_interior` lays out every page but renders only representative pages
(`sample_roles`: a facing puzzle pair, a puzzle page, a full and the final
answer page, a divider, instructions, the title page), for Studio previews;
`answer_layouts` reports how every solutions-per-page choice prints the book's
grids, using the solution renderer's own geometry.

Coloring books take the same pipeline with prepared artwork in place of generated
puzzles (`interior.coloring`): the same plan rules, matter templates, folio band,
validation, writer and inspection, plus a lossless line-art branch (`ImageBlock`
with `encoding: lossless`, embedded as FlateDecode DeviceGray) and an independent
decode of every embedded drawing. The renderer refuses an element type it does not
know, and an image whose payload does not match its encoding, instead of drawing it
as something else. See [coloring.md](coloring.md#interior).

## Interior styles

An optional `interior` section restyles the same plan
([production design](production-design-polish.md#interior-styles)): presets
classic, editorial, modern and high_contrast, title-page layouts (minimal,
editorial, color block, framed, photo feature), puzzle-page header, grid frame
and word-list settings, solution captions, mark weight and muted letters, and
divider layouts. `interior/design.py` resolves a style into one `InteriorDesign`
(version 1); the engine reads only that object. Tints are DeviceGray percentages
of black, panels stay inside the live area and photographs are converted to
grayscale by Python (`interior/images.py`). Without a style the engine uses the
classic constants and renders byte-identical PDFs; with one, the manifest records
the resolved design as its `style` input, so the interior identity changes while
the build identity, plan and grids do not.

Version 2 styles add a theme, a page layout and look overrides, resolved into a
`Look` inside the same design (`look_version` 1; absent for version 1 and no
style, so those identities hold). Themed puzzle, word-list, solution and divider
pages may carry a page frame (stroked `Panel`), a motif band of filled `Polygon`
elements on the outer side, banners (filled or stroked `Panel`s with optional
rounded corners) and rounded grid frames. Validation also refuses
`decoration_overlap`, `frame_crosses_content` and stroked or filled panels over
grids. Solution templates: 1 (1 x 1), 2 (1 x 2), 4 (2 x 2), 6 (2 x 3) and 8 (2 x
4, letters 68% of the cell; the others 56%), one per book from the plan's
largest group. A density whose letters fall below the profile minimum fails once
as `solution_layout_unreadable`, naming the densest choice that fits. See
[interior design](interior-design.md).

## Print specification

A `PrintSpecification` is renderer-facing and separate from composition; nothing
physical enters the plan. Profiles are built in: a book names one in `print.profile`
(Settings), and a CLI `--profile` must match it. Specs are validated before layout.

| Property | Value |
| --- | --- |
| Ink and paper | black ink; white paper (default) or cream paper |
| Trim | any size in the table below; media box = trim box |
| Bleed | none, or full bleed for coloring books (below) |
| Margins | inside 0.75 in, outside 0.5 in, top and bottom 0.625 in; top and bottom 0.5 in when the page is under 8 in wide or tall. A book may [set its own](#margins) |
| Live area | what the margins leave (7.25 x 9.75 in on 8.5 x 11), mirrored between recto and verso |
| Ink | DeviceGray only, no transparency |
| Folios | centered at the foot of the live area (`outside` also supported) |

### Page sizes

Every size in KDP's standard paperback table ("Set Trim Size, Bleed, and Margins",
read 2026-12-22), in black ink on white or cream paper. `puzzlepress book profiles`
lists them; `--json` adds every profile's margins, page limits and engines.

| Size | Profile | Pages on white | Pages on cream |
| --- | --- | --- | --- |
| 8.5 x 11 in (default) | `paperback-8.5x11` | 24-590 | 24-550 |
| 5 x 8 in | `paperback-5x8` | 24-828 | 24-776 |
| 5.06 x 7.81 in | `paperback-5.06x7.81` | 24-828 | 24-776 |
| 5.25 x 8 in | `paperback-5.25x8` | 24-828 | 24-776 |
| 5.5 x 8.5 in | `paperback-5.5x8.5` | 24-828 | 24-776 |
| 6 x 9 in | `paperback-6x9` | 24-828 | 24-776 |
| 6.14 x 9.21 in | `paperback-6.14x9.21` | 24-828 | 24-776 |
| 6.69 x 9.61 in | `paperback-6.69x9.61` | 24-828 | 24-776 |
| 7 x 10 in | `paperback-7x10` | 24-828 | 24-776 |
| 7.44 x 9.69 in | `paperback-7.44x9.69` | 24-828 | 24-776 |
| 7.5 x 9.25 in | `paperback-7.5x9.25` | 24-828 | 24-776 |
| 8 x 10 in | `paperback-8x10` | 24-828 | 24-776 |
| 8.25 x 6 in | `paperback-8.25x6` | 24-800 | 24-750 |
| 8.25 x 8.25 in | `paperback-8.25x8.25` | 24-800 | 24-750 |
| 8.27 x 11.69 in | `paperback-8.27x11.69` | 24-780 | 24-730 |
| 8.5 x 8.5 in | `paperback-8.5x8.5` | 24-590 | 24-550 |

Add `-cream` for cream paper, then `-bleed` for full bleed: `paperback-6x9-cream`,
`paperback-6x9-cream-bleed`. `tests/test_print_profiles.py` builds one word-search
book on all sixteen sizes and reads every PDF back; coloring books are built on 5 x 8
and 8.25 x 6. A grid that fits a large page can be too small to read on a small one:
the build then fails with the measured letter size, and nothing is shrunk. The one
page wider than it is tall (8.25 x 6) sets its answers side by side. Not offered:
custom sizes, groundwood and color papers, hardcover.

### Margins

```yaml
print:
  profile: paperback-7x10
  margins:          # optional; inches, up to 3 decimals
    inside: 0.875   # the binding edge: left on right-hand pages, right on left-hand ones
    outside: 0.5
    top: 0.625
    bottom: 0.75
```

A side that is not set keeps the profile's margin. Validation refuses a margin below
KDP's smallest (`margin_too_small`: 0.25 in outside, top and bottom, 0.375 in with
bleed, 0.375 in inside) and margins that leave less than 3 x 3 in for the page
(`live_area_too_small`). The inside margin KDP needs grows with the page count (see
KDP constraints), which is known only once the book is laid out: too narrow a gutter
then stops the build with `gutter_too_small`. Nothing is widened for the author.

Margins are part of the build identity and of the recorded print profile, so changing
them makes the built interior, and the cover sized from it, out of date. A profile
named with `--profile` for a book without a `print` section uses its own margins.

### Full bleed (coloring books, Interval 9)

KDP rules, read 2026-11-05 on the official help pages "Set Trim Size, Bleed, and
Margins" and "Paperback Submission Guidelines":

- Bleed is 0.125 in beyond the trim at the top, bottom and outside edge; the inside
  (gutter) edge has none. The PDF page is 0.125 in wider and 0.25 in taller than the
  trim. Bleed needs a PDF upload, and one bleed page makes the whole file bleed.
- With bleed, outside, top and bottom margins are at least 0.375 in (0.25 in
  without); the gutter table is the same. No crop or trim marks.

Every no-bleed profile has a `-bleed` twin with the same trim, paper and margins (all
at least 0.375 in). They are for coloring books only: a word-search book
choosing one is invalid (`bleed_not_for_engine`) and its build refuses the profile
(`unsupported_bleed_configuration`); word-search pages print nothing past the trim.

| Trim | Bleed page (MediaBox = BleedBox) | TrimBox, recto | TrimBox, verso |
| --- | --- | --- | --- |
| 8.5 x 11 | 8.625 x 11.25 in | x 0..8.5, y 0.125..11.125 | x 0.125..8.625, y 0.125..11.125 |
| 6 x 9 | 6.125 x 9.25 in | x 0..6, y 0.125..9.125 | x 0.125..6.125, y 0.125..9.125 |

The other sizes follow the same rule. The trim sits against the inside edge of every page (left on rectos, right on
versos), so the bleed is only on the outside, top and bottom; margins, the live area,
folios, matter pages, dividers, borders and contained drawings are measured from each
page's trim box (`geometry.page_frame`), and move with it unchanged. Blank backs and
section starts follow the plan exactly as without bleed.

Drawings: `coloring.pages[].placement.fit` is `contain` (default: the whole drawing in
the art box, never cropped) or `fill`: the drawing covers the bleed edge at the top,
bottom and outside and stops at the inside margin (nothing in the gutter), scaled to
cover that area times a zoom of 1..3, with `x`/`y` choosing what shows. It is drawn
whole, clipped to the fill area, never resampled; its effective DPI drops as it is
enlarged and `kdp_image_resolution` reports it. Fill on a profile without bleed is
refused (`fill_needs_bleed`), never converted; so is a page number on a filled page
(`folio_over_bleed_art`); a filled page has no border.

Preflight: `page_boxes` checks MediaBox, BleedBox and the parity-dependent TrimBox;
`kdp_page_size` expects the trim plus bleed; `kdp_outside_margins` uses 0.375 in;
margins and the live area exclude only the fill art (flagged `bleed` in the layout),
which `coloring_art_placement` and `coloring_bleed_art` check: line work cropped off the
page, printed only in the bleed (cut at trimming) or inside the trim but outside KDP's
safe area, each above 0.1 % of the drawing's ink, is reported (warning) and never moved.
The cover depends on trim, page count and paper only, so a bleed interior has the same
cover geometry as its no-bleed twin; the cover's stored interior profile makes it out of
date when the profile changes. `tests/test_bleed_raster.py` renders every bleed
profile's filled recto and verso with PDFium and compares them with a raster built from
Studio's crop preview alone: page boxes by parity, the best alignment within 1 px of the
preview, nothing printed beyond the fill area on the binding side
(`docs/images/coloring/bleed-pages.png` is a sheet for a person to inspect). The KDP
checklist says "Bleed (PDF only)", and the
package's print configuration records `interior_bleed`. Not modeled: bleed on
word-search pages, color interiors, and art that should bleed into the gutter.

Paper is stated by the profile, never inferred: it does not change interior page
geometry or PDF bytes, but it is part of the interior identity and sets the cover's
spine width ([cover](cover.md)). Version 1 of `paperback-8.5x11` did not model
paper; v2 states white paper explicitly, so v1 interiors report as stale and must
be rebuilt. Groundwood and color papers are not offered: KDP publishes no
groundwood spine multiplier, and interiors are black ink only.

Units: PDF points (1 in = 72 pt), converted once in `spec.inches`; trims are rounded
to 0.0001 pt so 7.81 in is recorded as exactly that. Geometry comparisons use
1e-6 pt; layout validation and PDF box checks use 0.01 pt.

Recto pages are odd physical pages with the inside (binding) margin on the left;
verso pages are even with it on the right. Tests use asymmetric margins to catch
mirroring mistakes.

### KDP constraints

Centralized in `spec.KdpConstraints`, checked against KDP help pages ("Set Trim
Size, Bleed, and Margins"; "Paperback Manuscript File Requirements"):

- Gutter by page count: 24-150 0.375 in; 151-300 0.5; 301-500 0.625; 501-700
  0.75; 701-828 0.875. Above 828 pages the build fails.
- Outside/top/bottom at least 0.25 in without bleed (0.375 in with bleed).
- Text at least 7 pt; lines at least 0.75 pt; fonts embedded; no annotations,
  bookmarks or printer's marks.
- At least 24 pages. A shorter book still builds with warning
  `kdp_minimum_page_count`: the plan owns page count and the renderer never pads.
  [Preflight](preflight.md) reports it as a KDP readiness failure.

The full KDP rule set, its provenance and documented ambiguities (maximum page
count, full embedding) are in [preflight](preflight.md).

Physical page count equals the plan's logical page count. The gutter is the profile's
or the book's own and is validated against that count; it is never enlarged
automatically.

## Typography

Bitstream Vera Sans Regular, Bold and Italic are bundled in
`src/puzzlepress/interior/fonts/` with their license (copied from ReportLab's
distribution; redistributable, embeddable, may not be sold alone). Each file's
SHA-256 is pinned and checked before registration; system fonts are never
consulted. Vera has clear, distinct capitals for grids and covers Latin-1 plus
common punctuation. Text containing a character the font cannot draw fails
with `unsupported_character` and its code point.

| Role | Size (pt) |
| --- | --- |
| Title / subtitle / author / imprint | 30 bold / 16 / 14 / 11 |
| Heading, puzzle title | 22 bold |
| Body, copyright | 11.5, 9.5 |
| Theme | 12 italic |
| Word list, contents page | 13 |
| Puzzle grid letters | 9 to 20, scaled with cells |
| Solution grid letters | 7 to 14, scaled with cells |
| Captions; folios and running heads | 9.5; 10 |

## Layout model

`layout_interior(plan, report, spec)` returns an immutable `InteriorLayout`:
the spec, plan digest and identity, warnings, and `PhysicalPage`s, each with
its plan index and kind, media/trim/live boxes, displayed folio and elements.
Elements are `TextLine` (measured, with bounds), `Rule` and `LetterGrid`
(authoritative rows, square cells, frame, emphasized cells and `SolutionMark`
capsules). Origin is the bottom-left of the trim box. The renderer draws exactly
these elements, so layout is tested without parsing PDFs.

Every element's `bounds` is its painted extent: a text line's advance width with
the font's ascent and descent, a rule including its stroke width, and a grid frame
plus half its stroke on every side (strokes are centered on their path). Grids are
fitted so this whole extent fits their region: the cell is the largest that leaves
room for the frame stroke, and the painted frame is centered and top-aligned.
Validation, collision checks and preflight measure the same painted extents.

A 24 pt folio band is reserved at the foot of every live area, and 30 pt at the top of
a page with a running head. That line is 65% black and stands where the page number
does: centred, or at the outer edge. Page frames and motifs stay below it.

- **Title page:** title, a short rule, subtitle and author from book metadata;
  imprint at the foot if authored. Nothing is invented.
- **Copyright:** authored text at the foot, in a 5.5 in measure, line breaks kept.
- **Contents:** heading, then page numbers in one column with the parts beside them,
  centred as a block without dot leaders. A long list closes up (13, 9, 6 or 3 pt
  between entries); one that still does not fit is refused (`contents_too_long`).
- **Instructions / about:** heading, then text wrapped in a 5.5 in measure.
- **Notes:** heading, then ruled writing lines (0.75 pt, gray).
- **Puzzle:** title, theme, framed grid and word list centered together below
  the header. Cells are square, largest whose painted frame fits, capped at 20 pt
  letters; the word list starts 22 pt below the painted frame.
  Words keep their display text and authored order, column-major in up to five
  equal columns.
- **Solutions:** the first page carries the plan's heading. Template by the
  plan's largest group: 1 (1x1), 2 (stacked), 4 (2x2), 6 (2 columns x 3 rows) or 8
  (2 x 4), turned sideways on landscape trims and filled in reading order. Each slot has the puzzle title and the puzzle page's
  plan label above its grid. Target letters are bold black inside 1 pt capsule
  outlines from first to last cell; other letters are 55% gray. Shape carries
  the meaning, so it reads in grayscale and crossings remain legible.
- **Blank:** a real, empty PDF page with no folio.

Wrapping is greedy, keeps authored line breaks and collapses runs of spaces. It
never hyphenates, truncates or shrinks; an unbreakable word fails.

## Diagnostics

`InteriorError(stage, issues)`; stages `print_spec`, `integrity`, `layout`,
`layout_validation`, `pdf_verification`, `output`. Each `LayoutIssue` has a
`code`, `message`, logical `page`, `physical_page`, plan `kind`, `subject`
(puzzle ID), `region`, and measured `actual`/`required` values where relevant.

Codes include `unsupported_profile`, `unsupported_trim_size`,
`unsupported_bleed_configuration`, `margin_too_small`, `gutter_too_small`,
`invalid_page_geometry`, `font_too_small`, `line_weight_too_small`,
`incomplete_plan`, `missing_puzzle`, `identity_mismatch`, `digest_mismatch`,
`solution_invalid`, `plan_order`, `unsupported_page_type`,
`unsupported_solution_density`, `solution_layout_unreadable`, `text_overflow`,
`word_list_overflow`, `contents_too_long`, `decoration_overlap`, `frame_crosses_content`,
`grid_too_small`, `unsupported_character`, `page_count_unsupported`, `font_invalid`,
PDF inspection codes (`pdf_*`, `font_not_embedded`) and output codes.

## Integrity and verification

1. The plan is verified by `verify_publication_plan`.
2. Every puzzle and solution entry is bound to the batch report by recomputing
   `puzzle_digest`; IDs alone are not trusted. Incomplete plans, foreign reports
   and mismatches fail; nothing regenerates. Solutions are independently verified.
3. `validate_layout` restates the contract: page order and kind, mirrored margins,
   folios and running heads equal to the plan's, empty blanks, grids equal to generated rows, word
   lists, exact solution groups and marks, minimum sizes and strokes, containment
   in the live area and no overlapping elements.
4. After rendering, pypdf reopens the bytes (`inspection.read_pdf_facts`, the
   same observation layer preflight uses) and checks page count, media and trim
   boxes, rotation, annotations, outline, forms, embedded font programs
   (`FontFile2`), empty blank pages and printed folios.

## PDF and determinism

ReportLab draws the layout with invariant mode (fixed 2000-01-01 dates, fixed
document ID), page compression and empty title/author/subject/keywords. Fonts
are embedded as TrueType subsets with deterministic subset names. No
annotations, outlines, links, crop or trim marks.

Renderer version 2 is current. Renderer 1 fitted grid frames without their stroke,
so a width-limited grid (14 x 14 in `cover-demo`) painted 0.5 pt (0.007 in) past
the live area. Version 2 reserves the stroke: grid geometry and PDF bytes change,
pagination, plan and puzzle content do not, and renderer 1 interiors report stale
(`toolchain_current`) until rebuilt. The supported grid sizes are unchanged.

Guarantee: identical project source, profile, engine/renderer version, bundled
fonts and ReportLab version produce byte-identical `interior.pdf` and
`interior.json`. Tests compare bytes within a process and across processes with
different working directories and `PYTHONHASHSEED`. A different ReportLab
release may change bytes; its version is part of the interior identity.

## Output

Files go to the project's `output.directory` (for example
`build/composition-demo/`) or `--output DIR`:

- `interior.pdf`
- `interior.json`: manifest version, book ID, `interior_identity`
  (`pp1-interior-sha256-...` over project identity, plan digest, profile,
  renderer and engine versions, PDF library and font digests), page count, trim,
  PDF SHA-256 and byte size, and warnings. No timestamps or paths.

The writer resolves the directory again at write time and rejects any overlap
with the source directory. It only replaces an interior whose manifest names
the same book; an unowned `interior.pdf` or a foreign manifest is never touched.
Both files are staged beside their targets, fsynced, read back, then moved with
`os.replace`. A failed build writes nothing; a failed write leaves the previous
interior in place and removes staged files. The two replacements are not one
atomic transaction: an interruption between them can pair a new PDF with the
previous manifest, which the manifest's PDF SHA-256 reveals.

## CLI

`puzzlepress book build PROJECT [--output DIR] [--profile ID] [--json]`. Text
output gives paths, page count, trim, profile, interior identity and PDF
SHA-256; warnings go to stderr. JSON: `{success, output{pdf, manifest},
manifest}` or `{success: false, stage, diagnostics}`. Exit 0 success, 1 expected
failure (nothing written) or an error the page check found (files written), 2 usage. Studio's **Print** tab runs the same build
for saved source; `book preflight` inspects the result ([preflight](preflight.md)).

## Limitations

Black ink on white or cream paper; bleed for coloring books only. Fonts are
subset-embedded (KDP recommends, but does not require, full embedding). One sans family with Latin-1
coverage. No PDF/X conformance, color management, color images or hyphenation;
typography is limited to the style's bounded settings. The KDP page minimum
is a build warning and a preflight readiness failure. Layout never repaginates, so
overflow must be fixed in source or composition. Covers are built from the
interior's facts ([cover](cover.md)).
