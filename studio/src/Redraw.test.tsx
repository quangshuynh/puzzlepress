import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from './App';
import projectData from './fixtures/project.json';
import generated from './fixtures/generation.json';

// Stands in for Python: two puzzles, one of them reviewed, and new grids on request.
const [flowers] = generated.report.puzzles;
const reversed = flowers.puzzle.grid.map((row) => [...row].reverse().join(''));

function shown(variant: number) {
  return {
    variant,
    result: variant
      ? { ...flowers, puzzle: { ...flowers.puzzle, grid: reversed, generation_version: 1 } }
      : flowers,
    verification: { valid: true },
    solution_cells: generated.solution_cells.flowers,
    findings: variant
      ? []
      : [
          {
            code: 'accidental_target',
            message: 'A listed word can be found in a second place.',
            puzzle_ids: ['flowers'],
            words: ['ROSE'],
          },
        ],
  };
}

function reviews(
  states: Record<string, { state: string; changed?: string[]; recorded?: object }> = {},
) {
  const puzzles = projectData.source.word_search.puzzles.map((p) => ({
    puzzle: p.id,
    title: p.title,
    theme: p.theme,
    identity: `pp1-puzzle-review-sha256-${p.id}`,
    recorded: null,
    changed: [],
    ...(states[p.id] ?? { state: 'not_reviewed' }),
  }));
  const count = (state: string) => puzzles.filter((p) => p.state === state).length;
  return {
    source_revision: projectData.revision,
    revision: 'sha256-reviews',
    report: {
      puzzles,
      orphaned: [],
      policy: { require_all: false },
      summary: {
        total: puzzles.length,
        reviewed: count('reviewed'),
        needs_changes: count('needs_changes'),
        not_reviewed: count('not_reviewed'),
        stale: count('stale'),
        complete: false,
      },
    },
  };
}

type Answer = (body: Record<string, never>) => { status?: number; body: unknown };

function setup(answers: Record<string, Answer> = {}) {
  let saved = structuredClone(projectData);
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    const path = String(url);
    const body = options?.body ? JSON.parse(String(options.body)) : {};
    calls.push({ url: path, body });
    const special = Object.entries(answers).find(([suffix]) => path.endsWith(suffix));
    if (special) {
      const answer = special[1](body as Record<string, never>);
      return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
    }
    if (path.endsWith('/save')) saved = { ...saved, source: body.source, revision: 'sha256-new' };
    if (path.endsWith('/draft/redraw'))
      return new Response(
        JSON.stringify({ puzzle: body.puzzle, current: shown(0), candidate: shown(body.variant) }),
      );
    if (path.endsWith('/reviews')) return new Response(JSON.stringify(reviews()));
    return new Response(JSON.stringify(path.endsWith('/preview') ? generated : saved));
  });
  history.replaceState(null, '', '/books/garden-demo/edit');
  render(<App />);
  return calls;
}

const source = (body: Record<string, unknown>) => body.source as typeof projectData.source;

test('another grid is shown beside the current one and kept only when chosen', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Try another grid' }));
  const compare = await screen.findByRole('region', {
    name: 'Compare grids for In the Flower Bed',
  });
  const [current, fresh] = within(compare).getAllByRole('table');
  expect(current).toHaveTextContent(flowers.puzzle.grid[0]);
  expect(fresh).toHaveTextContent(reversed[0]);
  expect(within(compare).getByText('Current grid')).toBeVisible();
  expect(within(compare).getByText('New grid')).toBeVisible();
  // What the checks say about each, and how the words run.
  expect(within(compare).getByText(/ROSE/)).toBeVisible();
  expect(within(compare).getAllByText(/right \d+ · down \d+/)).toHaveLength(2);
  expect(calls.at(-1)).toMatchObject({ body: { puzzle: 'flowers', variant: 1 } });
  expect(screen.getByText('Saved source')).toBeVisible();

  await user.click(within(compare).getByRole('button', { name: 'Try another' }));
  await waitFor(() => expect(calls.at(-1)!.body.variant).toBe(2));
  await user.click(await within(compare).findByRole('button', { name: 'Use this grid' }));
  expect(screen.queryByRole('region', { name: /Compare grids/ })).not.toBeInTheDocument();
  expect(screen.getByText('Unsaved changes')).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/save'))).toBe(true));
  const sent = source(calls.find((c) => c.url.endsWith('/save'))!.body);
  expect(sent.word_search.puzzles).toEqual([
    { ...projectData.source.word_search.puzzles[0], variant: 2 },
    projectData.source.word_search.puzzles[1],
  ]);
});

test('keeping the current grid changes nothing', async () => {
  setup();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Try another grid' }));
  await user.click(await screen.findByRole('button', { name: 'Keep the current grid' }));
  expect(screen.queryByRole('region', { name: /Compare grids/ })).not.toBeInTheDocument();
  expect(screen.getByText('Saved source')).toBeVisible();
  // Focus returns to where the comparison was opened.
  expect(screen.getByRole('button', { name: 'Try another grid' })).toHaveFocus();
});

test('a grid that cannot be drawn and a busy engine are said beside the button', async () => {
  let attempt = 0;
  setup({
    '/draft/redraw': (body) =>
      ++attempt === 1
        ? {
            status: 409,
            body: {
              error: {
                code: 'generation_busy',
                message: 'Generation is running. Try again shortly.',
                issues: [],
              },
            },
          }
        : {
            body: {
              puzzle: 'flowers',
              current: shown(0),
              candidate: {
                ...shown(body.variant),
                verification: null,
                solution_cells: {},
                result: {
                  ...flowers,
                  puzzle: null,
                  errors: [
                    {
                      path: 'generation',
                      code: 'search_exhausted',
                      message: 'Could not place it.',
                    },
                  ],
                },
              },
            },
          },
  });
  const user = userEvent.setup();
  const button = await screen.findByRole('button', { name: 'Try another grid' });
  await user.click(button);
  expect(await screen.findByText('Generation is running. Try again shortly.')).toBeVisible();
  await user.click(button);
  const compare = await screen.findByRole('region', { name: /Compare grids/ });
  expect(within(compare).getByText(/Could not place it/)).toBeVisible();
  expect(within(compare).getByRole('button', { name: 'Use this grid' })).toBeDisabled();
});

test('puzzles without an approval are redrawn together after a confirmation', async () => {
  const redrawn = structuredClone(projectData.source) as typeof projectData.source;
  Object.assign(redrawn.word_search.puzzles[1], { variant: 1 });
  const calls = setup({
    '/reviews': () => ({ body: reviews({ flowers: { state: 'reviewed' } }) }),
    '/draft/redraw-others': () => ({
      body: { source: redrawn, redrawn: ['herbs'], kept: ['flowers'] },
    }),
  });
  const user = userEvent.setup();
  await user.click(await screen.findByText('Grids for the whole book'));
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  const button = screen.getByRole('button', { name: 'Redraw puzzles not yet reviewed' });
  await user.click(button);
  expect(confirm.mock.calls[0][0]).toMatch(/1 puzzle .*keep.* 1 reviewed/i);
  expect(calls.some((c) => c.url.endsWith('/redraw-others'))).toBe(false);
  confirm.mockReturnValue(true);
  await user.click(button);
  expect(
    await screen.findByText(/Drew new grids for 1 puzzle; 1 reviewed puzzle kept/),
  ).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/save'))).toBe(true));
  expect(source(calls.find((c) => c.url.endsWith('/save'))!.body)).toEqual(redrawn);
});

test('a change that redraws every grid says how many approvals it outdates', async () => {
  const calls = setup({
    '/reviews': () => ({ body: reviews({ flowers: { state: 'reviewed' } }) }),
  });
  const user = userEvent.setup();
  await user.click(await screen.findByText('Grids for the whole book'));
  const warning = /This draws every grid anew. 1 reviewed puzzle will need another review/;
  expect(screen.queryByText(warning)).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Project seed'), { target: { value: '7' } });
  expect(screen.getByText(warning)).toBeVisible();
  fireEvent.change(screen.getByLabelText('Project seed'), { target: { value: '2026' } });
  expect(screen.queryByText(warning)).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText('Grid rules'), '2');
  expect(screen.getByText(warning)).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/validate'))).toBe(true));
  const sent = source(calls.find((c) => c.url.endsWith('/validate'))!.body).word_search;
  expect(sent).toHaveProperty('generation_version', 2);
  // The choice is dropped, not written as 1, so a book that never chose keeps its source.
  await user.selectOptions(screen.getByLabelText('Grid rules'), '1');
  expect(screen.getByText('Saved source')).toBeVisible();
});

test.each([
  [['grid'], /The grid was drawn anew after your last judgment/],
  [['content'], /words, title, theme or level changed after your last judgment/],
  [['content', 'grid'], /words, title, theme or level changed after your last judgment/],
])('a stale review says what changed: %j', async (changed, message) => {
  setup({ '/reviews': () => ({ body: reviews({ flowers: { state: 'stale', changed } }) }) });
  expect(await screen.findByText(message)).toBeVisible();
});

test('a recorded judgment is confirmed and stays confirmed', async () => {
  const recorded = { puzzle: 'flowers', status: 'reviewed', note: null, reviewer: null };
  setup({
    '/reviews/record': () => ({
      body: reviews({ flowers: { state: 'reviewed', recorded } }),
    }),
  });
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Mark reviewed' }));
  await screen.findByText('1 of 2 reviewed');
  expect(screen.getByText(/Recorded “reviewed” for the saved content/)).toBeVisible();
});

test('reviews that cannot be read are reported with a way to try again', async () => {
  let fail = true;
  setup({
    '/reviews': () =>
      fail
        ? {
            status: 422,
            body: {
              error: { code: 'invalid_review', message: 'reviews.yaml is damaged.', issues: [] },
            },
          }
        : { body: reviews() },
  });
  const user = userEvent.setup();
  expect(await screen.findByText(/reviews.yaml is damaged/)).toBeVisible();
  expect(screen.queryByText(/not in the saved book yet/)).not.toBeInTheDocument();
  fail = false;
  await user.click(screen.getByRole('button', { name: 'Read reviews again' }));
  expect(await screen.findByRole('button', { name: 'Mark reviewed' })).toBeEnabled();
});

test('a puzzle whose grid would change cannot be marked reviewed before saving', async () => {
  setup();
  const user = userEvent.setup();
  expect(await screen.findByRole('button', { name: 'Mark reviewed' })).toBeEnabled();
  await user.click(screen.getByText('Grids for the whole book'));
  fireEvent.change(screen.getByLabelText('Project seed'), { target: { value: '9' } });
  expect(screen.getByRole('button', { name: 'Mark reviewed' })).toBeDisabled();
});

test('what was typed while the others were redrawn is kept', async () => {
  const redrawn = structuredClone(projectData.source);
  Object.assign(redrawn.word_search.puzzles[1], { variant: 1 });
  const calls = setup({
    '/reviews': () => ({ body: reviews({ flowers: { state: 'reviewed' } }) }),
    '/draft/redraw-others': () => {
      fireEvent.change(screen.getByLabelText('Puzzle title'), { target: { value: 'Typed' } });
      return { body: { source: redrawn, redrawn: ['herbs'], kept: ['flowers'] } };
    },
  });
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  const user = userEvent.setup();
  await user.click(await screen.findByText('Grids for the whole book'));
  await user.click(screen.getByRole('button', { name: 'Redraw puzzles not yet reviewed' }));
  await screen.findByText(/Drew new grids for 1 puzzle/);
  expect(screen.getByLabelText('Puzzle title')).toHaveValue('Typed');
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/save'))).toBe(true));
  const [first, second] = source(calls.find((c) => c.url.endsWith('/save'))!.body).word_search
    .puzzles;
  expect(first.title).toBe('Typed');
  expect(second).toMatchObject({ variant: 1 });
});

test('a draft that cannot be redrawn names what to fix', async () => {
  setup({
    '/draft/redraw': () => ({
      status: 422,
      body: {
        error: {
          code: 'invalid_project',
          message: 'Project validation failed.',
          issues: [
            { path: 'word_search.puzzles.0.title', code: 'text', message: 'Write a title.' },
          ],
        },
      },
    }),
  });
  await userEvent.click(await screen.findByRole('button', { name: 'Try another grid' }));
  expect((await screen.findAllByText(/Write a title\./)).length).toBeGreaterThan(0);
  expect(screen.getByRole('link', { name: '1 thing to fix' })).toBeVisible();
});
