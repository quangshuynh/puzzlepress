# Word-search engine contract

The public API is `puzzlepress.wordsearch`. It performs no filesystem I/O and
does not print. Dataclass constructors are typed value objects; generation and
`normalize_targets` are validation boundaries. The verifier accepts typed models,
including corrupted values, rather than arbitrary deserialized objects.

## Inputs and normalization

- `TargetEntry(id, display)` supplies an explicit stable identity and display text.
  IDs use 1..64 ASCII letters, digits, underscores, or hyphens and must be unique.
- Accept 1..100 entries, each with 1..200 ASCII letters or literal spaces.
  Trim edge spaces for display; preserve casing and internal spaces.
- Search forms remove spaces and uppercase letters. Require 1..50 letters.
  Reject normalized duplicates, including `FUEL PUMP` and `FUELPUMP`.
- Tabs, newlines, punctuation, digits, accented letters, and other Unicode
  characters are errors. There is no implicit transliteration or punctuation removal.
- Seeds follow the project convention: unsigned 64-bit integers or decimal strings.
  Equivalent forms such as `42` and `" 00042 "` normalize identically.

`GenerationConfig` contains a `GridSize(width, height)`, a nonempty tuple of distinct
`Direction` values, `max_restarts`, and `max_attempts`. Dimensions are independently
bounded to 1..50. Directions are canonicalized in declaration order: right, left,
down, up, down-right, down-left, up-right, up-left. Caller direction order is ignored.

## Placement and limits

### Generation 1

Generation v1 uses a local `random.Random(seed)`. Each pass shuffles target order,
then stably sorts by descending search length. For each target it shuffles all
start-cell/direction candidates and accepts the first compatible placement.
Candidate cells are enumerated row first, then column, then canonical direction.
Matching occupied letters may overlap; conflicting letters cannot be overwritten.

If a target has no compatible candidate, restart with an empty grid and the same
advancing generator. There is no backtracking. Completed placements are returned
in the original requested target order. Fill only empty cells, in row order, with
uniform choices from uppercase A-Z using that same local generator.

### Generation 2

`GenerationConfig(version=2)` keeps three promises that version 1 leaves to chance:

- **One place per word.** No listed word can be read anywhere but at its placement.
  A palindrome read both ways along the same cells is one place. Words that are part
  of another listed word, forwards or backwards, are refused before generation
  (`nested_target`), because no grid could hide them in one place.
- **Screened words stay out.** `avoid` lists 0..100 words that neither filler letters
  nor crossing words may spell. One inside a listed word stays: that is the author's
  word, and quality screening still reports it.
- **Directions are spread.** Each word takes the enabled direction used least so far in
  which it fits, so counts differ by at most one unless a word finds no room.

Words are placed longest first at a random start inside the grid; empty cells are
filled in row order with equal chance among the letters that keep the promises. A
word or cell without a choice restarts the pass. An attempt is one start tried or one
cell checked for unwanted words, so the same limits bound the work.

Version 1 stays the default for a source that names none and never changes, so existing
books keep their grids. Books made with `book new` or in Studio start on version 2. The
two versions give different grids.

### Limits

- `max_restarts`: default 20, allowed 0..100, excluding the initial pass.
- `max_attempts`: default 100,000, allowed 1..1,000,000, shared across all passes.
  Each tested candidate counts, in version 1 including out-of-bounds ones. Candidate
  lists contain at most 20,000 integers; dimensions, target count, and restarts
  also bound enumeration/shuffling work.
- Geometrically oversized targets fail before searching (`cannot_fit`).
- Budget or restart exhaustion raises `WordSearchError` with `search_exhausted`
  and `GenerationStats`. This does **not** prove mathematical impossibility.
- Errors carry the existing `ValidationIssue` shape: path, code, message.

Repeated normalized inputs give equal immutable results for each generation version
and the supported runtime semantics. Tests pin a known result and compare processes
with different hash seeds. Changes to RNG behavior, enumeration, or normalization
require deliberate generation-version review; no cross-version promise is made
for arbitrary future Python random implementations.

## Solutions and verification

Coordinates are zero-based `(column, row)`, with `(0, 0)` at the upper left.
`Placement` stores target ID, search form, start, and direction. Its coordinates
and end are derived. `Solution` groups authoritative placements. `WordSearch`
retains the requested normalized targets, effective configuration, seed, grid,
solution, work statistics, and generation version.

`verify_word_search` returns immutable `VerificationResult` issues. It checks
the target manifest, grid dimensions/alphabet, identity coverage, unique
placements, enabled directions, bounds, spelling, and metadata agreement. It
computes coordinates independently of the generator and placement properties.
It checks internal consistency against the embedded manifest, not authenticity
against an external project, and does not replay the seed or discover solutions.

For generation 2 it also searches every row, column and diagonal and reports a target
found in any other place (`solution_count`) or a screened word outside a listed one
(`avoided`). In generation 1 accidental extra occurrences and offensive filler are not
suppressed; authoritative placements remain clear by ID, and quality checks report them.

## Project boundary

The standalone CLI uses repeated `--word` values and assigns ordered IDs
`word-1`, `word-2`, etc. It always verifies before printing; `--solution` shows
placements, `--generation 2` and `--avoid WORD` choose generation 2. It writes no
files. `puzzle batch` reads the optional schema-v1 `word_search` section,
derives a seed per definition, invokes this same engine, and reports quality.
Project puzzle settings participate in build identity. See
[batch and quality contracts](batch-quality.md).
