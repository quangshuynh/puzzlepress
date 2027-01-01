import { useEffect, useRef, useState } from 'react';
import { ApiError, request } from './api';
import type { Draft } from './draft';
import { counted, Field, SelectField, type Content, type Source } from './editor-fields';
import { LetterGrid } from './Puzzles';
import type { Definition, DrawnGrid, GridComparison } from './types';
import { Findings, Issues, Status } from './ui';

// Another grid for the same words. Python draws, verifies and checks every grid; a new one
// is a new variant number in the draft, so the book keeps its grid until the author saves.

const VARIANTS = 1000; // Python accepts variants 0 to 999.

function withVariant(puzzle: Definition, variant: number): Definition {
  const next = { ...puzzle };
  // Python leaves variant 0 out of the source; so does the draft.
  if (variant) next.variant = variant;
  else delete next.variant;
  return next;
}

export function useRedraw(d: Draft, puzzle: Definition | undefined) {
  const [comparison, setComparison] = useState<GridComparison>();
  const [drawing, setDrawing] = useState(false);
  const [error, setError] = useState('');
  const active = useRef<AbortController | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const id = puzzle?.id;
  // A comparison belongs to one puzzle of one draft; an edit makes it out of date.
  useEffect(() => {
    active.current?.abort();
    setComparison(undefined);
    setDrawing(false);
    setError('');
  }, [d.draft, id]);
  useEffect(() => () => active.current?.abort(), []);

  async function draw() {
    if (!puzzle) return;
    const controller = new AbortController();
    active.current?.abort();
    active.current = controller;
    setDrawing(true);
    setError('');
    const last = comparison?.candidate.variant ?? puzzle.variant ?? 0;
    try {
      const answer = await request<GridComparison>(
        `/api/projects/${encodeURIComponent(d.key)}/draft/redraw`,
        controller.signal,
        { source: d.draft, puzzle: puzzle.id, variant: (last + 1) % VARIANTS },
      );
      if (!controller.signal.aborted) setComparison(answer);
    } catch (err) {
      if (controller.signal.aborted) return;
      setError((err as Error).message);
      if (err instanceof ApiError && err.issues.length) d.refuse(err);
    } finally {
      if (!controller.signal.aborted) setDrawing(false);
    }
  }
  return {
    comparison,
    drawing,
    error,
    opener,
    draw,
    close: () => {
      active.current?.abort();
      setDrawing(false);
      setComparison(undefined);
      opener.current?.focus();
    },
  };
}

export type Redraw = ReturnType<typeof useRedraw>;

export function RedrawControls({ redraw, puzzle }: { redraw: Redraw; puzzle: Definition }) {
  return (
    <div className="grid-tools">
      <button
        type="button"
        className="small-button"
        ref={redraw.opener}
        disabled={redraw.drawing}
        onClick={() => void redraw.draw()}
      >
        Try another grid
      </button>
      <p className="small muted">
        The same words, arranged anew. You compare both grids and choose.
        {puzzle.variant ? ` This puzzle uses variant ${puzzle.variant}.` : ''}
      </p>
      <p role="status" className="small draft-status">
        {redraw.error}
      </p>
    </div>
  );
}

export function CompareGrids({
  redraw,
  puzzle,
  onUse,
}: {
  redraw: Redraw;
  puzzle: Definition;
  onUse: (puzzle: Definition) => void;
}) {
  const [solution, setSolution] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  if (!redraw.comparison) return null;
  const { current, candidate } = redraw.comparison;
  return (
    <section className="grid-compare" aria-labelledby="grid-compare-heading">
      <div className="section-heading">
        <h3 id="grid-compare-heading" ref={heading} tabIndex={-1}>
          Compare grids for {puzzle.title}
        </h3>
        <button
          type="button"
          className="small-button"
          aria-pressed={solution}
          onClick={() => setSolution(!solution)}
        >
          Show words
        </button>
      </div>
      <div className="grid-pair">
        <Side label="Current grid" grid={current} solution={solution} />
        <Side label="New grid" grid={candidate} solution={solution} />
      </div>
      <div className="button-row">
        <button
          type="button"
          className="primary"
          disabled={redraw.drawing || !candidate.verification?.valid}
          onClick={() => {
            redraw.close();
            onUse(withVariant(puzzle, candidate.variant));
          }}
        >
          Use this grid
        </button>
        <button type="button" disabled={redraw.drawing} onClick={() => void redraw.draw()}>
          Try another
        </button>
        <button type="button" onClick={redraw.close}>
          Keep the current grid
        </button>
      </div>
      <p className="small muted">
        A grid you use is part of your draft until you save. A review of the old grid becomes stale.
      </p>
    </section>
  );
}

function Side({ label, grid, solution }: { label: string; grid: DrawnGrid; solution: boolean }) {
  const { result, verification, findings } = grid;
  const { puzzle } = result;
  return (
    <div className="grid-side">
      <h4>{label}</h4>
      {puzzle ? (
        <>
          <LetterGrid
            puzzle={puzzle}
            label={`${label} letters`}
            cells={solution ? grid.solution_cells : undefined}
            caption={`${label}, ${puzzle.config.height} rows and ${puzzle.config.width} columns.`}
          />
          <p className="small">
            Words run{' '}
            {puzzle.config.directions
              .map((name) => {
                const words = puzzle.placements.filter((p) => p.direction === name).length;
                return `${name.replaceAll('-', ' ')} ${words}`;
              })
              .join(' · ')}
          </p>
        </>
      ) : (
        <Issues issues={result.errors} />
      )}
      {verification && !verification.valid && (
        <Status tone="fail">This grid failed verification</Status>
      )}
      {findings.length > 0 ? (
        <Findings findings={findings} />
      ) : (
        puzzle && <Status tone="pass">No findings</Status>
      )}
    </div>
  );
}

const RULES: [string, string][] = [
  ['1', 'Version 1: the original rules'],
  ['2', 'Version 2: one place per word, directions spread evenly'],
];

// What every grid depends on: the shared seed, the grid rules and redrawing in bulk.
export function WholeBookGrids({
  d,
  content,
  reviewed,
}: {
  d: Draft;
  content: Content;
  reviewed: number | undefined;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const { draft, saved } = d;
  const version = content.generation_version ?? 1;
  const redrawsAll =
    draft.build.seed !== saved.source?.build.seed ||
    version !== (saved.source?.word_search?.generation_version ?? 1);

  function choose(next: string) {
    const rest = { ...content };
    delete rest.generation_version;
    // Version 1 is left out, as Python writes it; the key comes first there too.
    d.change({
      ...draft,
      word_search: next === '1' ? rest : { generation_version: Number(next), ...rest },
    });
  }
  async function redrawOthers() {
    const kept = reviewed ?? 0;
    const others = counted(content.puzzles.length - kept, 'puzzle');
    if (
      !window.confirm(
        `Draw new grids for the ${others} you have not marked reviewed, and keep the grids of ` +
          `the ${kept} reviewed? This changes your draft; nothing is saved yet.`,
      )
    )
      return;
    setBusy(true);
    try {
      const answer = await request<{ source: Source; redrawn: string[]; kept: string[] }>(
        `/api/projects/${encodeURIComponent(d.key)}/draft/redraw-others`,
        new AbortController().signal,
        { source: draft },
      );
      // Only the grids: the author may have gone on writing while they were drawn.
      const drawn = new Map(
        answer.source.word_search?.puzzles.map((puzzle) => [puzzle.id, puzzle.variant ?? 0]),
      );
      d.change((current) => ({
        ...current,
        ...(current.word_search && {
          word_search: {
            ...current.word_search,
            puzzles: current.word_search.puzzles.map((puzzle) =>
              withVariant(puzzle, drawn.get(puzzle.id) ?? puzzle.variant ?? 0),
            ),
          },
        }),
      }));
      const same = answer.kept.length;
      setMessage(
        `Drew new grids for ${counted(answer.redrawn.length, 'puzzle')}; ` +
          `${counted(same, 'reviewed puzzle')} kept ${same === 1 ? 'its' : 'their'} grid. ` +
          'Preview the draft to look at them, then save.',
      );
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="editor-settings">
      <summary>Grids for the whole book</summary>
      <SelectField
        label="Grid rules"
        path="word_search.generation_version"
        value={String(version)}
        options={RULES}
        issues={d.issues}
        onChange={choose}
      />
      <p className="small muted">
        Version 2 hides each word in one place only, keeps your prohibited words out of the other
        letters and spreads words over a level&apos;s directions. New books use it.
      </p>
      <Field
        label="Project seed"
        path="build.seed"
        value={draft.build.seed}
        issues={d.issues}
        onChange={(seed) => d.change({ ...draft, build: { seed } })}
        hint="Every puzzle draws its grid from this number, its own ID and its variant."
      />
      {redrawsAll && (
        <p className="small draft-status">
          This draws every grid anew.
          {reviewed
            ? ` ${counted(reviewed, 'reviewed puzzle')} will need another review once you save.`
            : ''}
        </p>
      )}
      <button
        type="button"
        className="small-button"
        disabled={busy || reviewed === undefined || reviewed >= content.puzzles.length}
        onClick={() => void redrawOthers()}
      >
        Redraw puzzles not yet reviewed
      </button>
      <p role="status" className="small">
        {message}
      </p>
    </details>
  );
}
