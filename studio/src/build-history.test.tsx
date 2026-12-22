import { afterEach, expect, test, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from './App';
import type { BuildHistory } from './build-history';
import type { ProduceStatus } from './Produce';
import builds from './fixtures/builds.json';
import composed from './fixtures/composition-project.json';
import interior from './fixtures/interior.json';
import missing from './fixtures/interior-missing.json';
import stale from './fixtures/interior-stale.json';

const recorded = builds as BuildHistory;
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });
const release: ProduceStatus = {
  key: 'composition-demo',
  revision: composed.revision,
  directory: 'composition-demo-release',
  cancellable: true,
  run: null,
  release: { verified: true, problem: null, stale: true, changed: ['book'], files: [] },
};

function open(page: string, history: () => Response, shown: object = interior) {
  const asked: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
    const path = String(url);
    asked.push(path);
    if (path.endsWith('/builds')) return history();
    if (path.endsWith('/interior/build'))
      return json({ build: { success: true }, ...(interior as object) });
    if (path.endsWith('/interior')) return json(shown);
    if (path.endsWith('/produce')) return json(release);
    return json(composed);
  });
  window.history.replaceState(null, '', `/books/composition-demo/${page}`);
  render(<App />);
  return asked;
}

afterEach(() => vi.restoreAllMocks());

test('the print proof lists every build with what changed in it', async () => {
  open('print', () => json(recorded));
  const section = await screen.findByRole('region', { name: 'Build history' });
  const rows = within(section)
    .getAllByRole('listitem')
    .filter((row) => row.classList.contains('build'));
  expect(rows).toHaveLength(6);
  expect(rows[0]).toHaveTextContent('Release · 11 pages');
  expect(rows[0]).toHaveTextContent('Blocking findings');
  expect(rows[0]).toHaveTextContent('3 warnings');
  expect(rows[0]).not.toHaveTextContent('0 blocking'); // The preflight blocks this one.
  expect(within(rows[0]!).getByText('Puzzle 3 has another title or theme.')).toBeVisible();
  expect(rows[1]).toHaveTextContent('Interior · 11 pages');
  expect(rows[1]).toHaveTextContent('Nothing changed: the same file again.');
  expect(within(rows[1]!).getByText('In use')).toBeVisible();
  expect(within(rows[2]!).queryByText('In use')).toBeNull();
  expect(rows[4]).toHaveTextContent('The first release in this history.');
  expect(rows[5]).toHaveTextContent('The first build in this history.');
  expect(section).toHaveTextContent('the last 50');
});

test('an older build is compared with the saved book on request', async () => {
  open('print', () => json(recorded));
  const user = userEvent.setup();
  const section = await screen.findByRole('region', { name: 'Build history' });
  const row = within(section).getAllByRole('listitem').at(-1)!;
  const oldest = row.closest('.build') ?? row;
  const compare = within(oldest as HTMLElement).getByText('Since this build: 3 changes');
  await user.click(compare);
  expect(
    within(oldest as HTMLElement).getByText('Puzzles 2 and 4 have another grid.'),
  ).toBeVisible();
});

test('an outdated interior says what changed since it was built', async () => {
  open('print', () => json(recorded), stale);
  const banner = (await screen.findByText('This interior is out of date.')).closest('div')!;
  expect(await within(banner).findByText('Puzzle 4 has another grid.')).toBeVisible();
  // The general notes would only repeat it.
  expect(within(banner).queryByText(/changed after this interior was built/)).toBeNull();
});

test('without a history the notice keeps its general reasons', async () => {
  open('print', () => json({ ...recorded, builds: [] }), stale);
  const banner = (await screen.findByText('This interior is out of date.')).closest('div')!;
  expect(within(banner).getAllByText(/changed after this interior was built/)).not.toHaveLength(0);
});

test('a rebuild asks for the history again', async () => {
  const asked = open('print', () => json(recorded));
  await screen.findByRole('region', { name: 'Build history' });
  const before = asked.filter((path) => path.endsWith('/builds')).length;
  await userEvent.setup().click(screen.getByRole('button', { name: 'Rebuild interior' }));
  await screen.findByText('Interior built and preflight complete.');
  await vi.waitFor(() =>
    expect(asked.filter((path) => path.endsWith('/builds')).length).toBe(before + 1),
  );
});

test('many builds fold after the newest', async () => {
  const [first] = recorded.builds;
  const many = Array.from({ length: 11 }, (_, i) => ({ ...first!, id: `build-${i}` }));
  open('print', () => json({ ...recorded, builds: many }));
  const section = await screen.findByRole('region', { name: 'Build history' });
  expect(within(section).getByText('5 earlier builds')).toBeVisible();
});

test('another file from the same source is called out', async () => {
  const [first, ...rest] = recorded.builds;
  open('print', () =>
    json({ ...recorded, builds: [{ ...first!, changes: [], differs: true }, ...rest] }),
  );
  const section = await screen.findByRole('region', { name: 'Build history' });
  expect(section).toHaveTextContent('The same source gave another file than before.');
});

test('a history that cannot be read leaves the proof usable', async () => {
  open('print', () => json({ error: { message: 'No.', code: 'server_error', issues: [] } }, 500));
  expect(await screen.findByLabelText('Preflight status')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Build history' })).toBeNull();
});

test('an answer of another shape leaves the proof usable', async () => {
  open('print', () => json({ key: 'composition-demo' }));
  expect(await screen.findByLabelText('Preflight status')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Build history' })).toBeNull();
});

test('a book without builds shows no history', async () => {
  open('print', () => json({ ...recorded, builds: [], unrecorded: [] }), missing);
  await screen.findByText('No interior has been built.');
  expect(screen.queryByRole('region', { name: 'Build history' })).toBeNull();
});

test('an interior that Studio did not build is named as such', async () => {
  open('print', () => json({ ...recorded, builds: [], unrecorded: ['interior'] }));
  const section = await screen.findByRole('region', { name: 'Build history' });
  expect(section).toHaveTextContent('The interior in use was not built in Studio');
});

test('Produce lists releases only and what changed since the one in place', async () => {
  open('produce', () => json(recorded));
  const section = await screen.findByRole('region', { name: 'Release history' });
  expect(section.querySelectorAll('.build')).toHaveLength(2);
  expect(section).not.toHaveTextContent('Interior · 11 pages');
  const place = screen.getByRole('region', { name: 'Release' });
  expect(await within(place).findByText('Puzzle 4 has another grid.')).toBeVisible();
});
