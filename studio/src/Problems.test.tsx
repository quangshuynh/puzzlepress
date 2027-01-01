import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from './App';
import coloringData from './fixtures/coloring-project.json';
import projectData from './fixtures/project.json';
import { placeOf } from './issue-places';
import type { Source } from './editor-fields';
import type { Issue } from './types';

// Two word banks, so "the bank this puzzle uses" and "the first bank" differ.
const project = structuredClone(projectData);
project.source.word_search.banks.push({
  id: 'kitchen',
  entries: [
    { id: 'thyme', display: 'THYME' },
    { id: 'basil', display: 'BASIL' },
  ],
});
project.source.word_search.puzzles[1].bank = 'kitchen';
project.source.word_search.puzzles[1].target_ids = ['thyme', 'basil'];
const source = project.source as unknown as Source;

function setup(issues: Issue[], page = 'edit', code = 'invalid_project') {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
    const path = String(url);
    if (path.endsWith('/validate') || path.endsWith('/save'))
      return new Response(
        JSON.stringify({ error: { code, message: 'Project validation failed.', issues } }),
        { status: code === 'invalid_project' ? 422 : 409 },
      );
    if (path.endsWith('/project-types'))
      return new Response(JSON.stringify({ types: [], profiles: [] }));
    return new Response(JSON.stringify(project));
  });
  history.replaceState(null, '', `/books/garden-demo/${page}`);
  render(<App />);
}

test.each([
  ['word_search.puzzles.1.title', 'Puzzle 2, “The Herb Garden”: title', 'edit'],
  ['word_search.puzzles.1.target_ids.0', 'Puzzle 2, “The Herb Garden”: word 1', 'edit'],
  ['word_search.puzzles.1', 'Puzzle 2, “The Herb Garden”', 'edit'],
  ['word_search.puzzles', 'Puzzles', 'edit'],
  ['word_search.banks.1.entries.0.display', 'Word bank kitchen: word 1', 'edit'],
  ['word_search.banks.1.entries.0.id', 'Word bank kitchen: ID of word 1', 'edit'],
  ['word_search.profiles.0.width', 'Difficulty profile gentle: grid width', 'edit'],
  ['word_search.quality.prohibited_words.4', 'Quality policy: prohibited word 5', 'edit'],
  ['build.seed', 'Project seed', 'edit'],
  ['book.title', 'Book title', 'settings'],
  ['catalog.subject', 'Catalog', 'settings'],
  ['print.profile', 'Page size and paper', 'settings'],
  ['print.margins.inside', 'Page margins: inside', 'settings'],
  ['print.margins', 'Page margins', 'settings'],
  ['composition.front_matter.0.title', 'Book: front matter, item 1: title', 'book'],
  ['composition.puzzles.dividers', 'Theme dividers', 'interior'],
  ['composition.puzzles.dividers.themes.1.title', 'Theme dividers, item 2: title', 'interior'],
  ['composition.puzzles.layout', 'Puzzle page layout', 'interior'],
  ['composition.solutions.per_page', 'Solutions per page', 'interior'],
  ['composition.solutions.title', 'Book: solutions: title', 'book'],
  ['composition.running_heads.left', 'Book: running heads: left-hand pages', 'book'],
  ['interior.style', 'Interior design', 'interior'],
  ['cover.elements.2.text', 'Cover design', 'cover'],
  ['publishing.keywords.1', 'Publishing details', 'publishing'],
  ['output.directory', 'output.directory', undefined],
])('%s is shown as %s', (path, label, section) => {
  expect(placeOf(path, source)).toEqual({ label, section });
});

test('each problem leads to its puzzle and field', async () => {
  setup([
    {
      path: 'word_search.puzzles.1.title',
      code: 'text',
      message: 'This cannot be empty.',
    },
    { path: 'build.seed', code: 'seed', message: 'Use a whole number.' },
  ]);
  const user = userEvent.setup();
  const scrolled = vi.fn();
  Element.prototype.scrollIntoView = scrolled;
  expect(await screen.findByLabelText('Puzzle title')).toHaveValue('In the Flower Bed');
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  const alert = await screen.findByRole('alert');
  // The list comes into view, and the bar, which stays in view, leads back to it.
  expect(scrolled.mock.contexts).toEqual([alert]);
  expect(screen.getByRole('link', { name: '2 things to fix' })).toHaveAttribute(
    'href',
    '#draft-problems',
  );
  expect(within(alert).getByRole('heading', { name: '2 things to fix' })).toBeVisible();
  expect(alert).not.toHaveTextContent('word_search');
  await user.click(within(alert).getByRole('link', { name: 'Puzzle 2, “The Herb Garden”: title' }));
  await waitFor(() => expect(screen.getByLabelText('Puzzle title')).toHaveFocus());
  expect(screen.getByLabelText('Puzzle title')).toHaveValue('The Herb Garden');
  await user.click(within(alert).getByRole('link', { name: 'Project seed' }));
  // The seed sits in a closed section, which opens.
  await waitFor(() => expect(screen.getByLabelText('Project seed')).toHaveFocus());
  expect(screen.getByLabelText('Project seed')).toBeVisible();
});

test('a problem on another page opens that page at the field', async () => {
  setup([{ path: 'book.title', code: 'text', message: 'This cannot be empty.' }]);
  const user = userEvent.setup();
  await screen.findByLabelText('Puzzle title');
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  await user.click(await screen.findByRole('link', { name: 'Book title' }));
  expect(location.pathname).toBe('/books/garden-demo/settings');
  await waitFor(() => expect(screen.getByLabelText('Book title')).toHaveFocus());
});

test('beside a field only the message is shown', async () => {
  setup([{ path: 'word_search.puzzles.0.title', code: 'text', message: 'This cannot be empty.' }]);
  const user = userEvent.setup();
  const title = await screen.findByLabelText('Puzzle title');
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  await waitFor(() => expect(title).toHaveAttribute('aria-invalid', 'true'));
  expect(title).toHaveAccessibleDescription('This cannot be empty.');
});

test('reloading is offered when the saved book changed, not for mistakes in the draft', async () => {
  setup([{ path: 'build.seed', code: 'seed', message: 'Use a whole number.' }]);
  const user = userEvent.setup();
  await screen.findByLabelText('Puzzle title');
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  await screen.findByRole('alert');
  expect(screen.queryByRole('button', { name: 'Reload saved source' })).not.toBeInTheDocument();
});

test('the shared word list shown is the one the open puzzle uses', async () => {
  setup([]);
  const user = userEvent.setup();
  expect(await screen.findByLabelText('Edit bank')).toHaveDisplayValue('garden');
  await user.click(screen.getByRole('button', { name: 'Next →' }));
  expect(screen.getByLabelText('Edit bank')).toHaveDisplayValue('kitchen');
  expect(screen.getByLabelText('Word 1')).toHaveValue('THYME');
  // Another bank can still be opened, and following resumes with the next puzzle.
  await user.selectOptions(screen.getByLabelText('Edit bank'), 'garden');
  expect(screen.getByLabelText('Word 1')).toHaveValue('ROSE');
  await user.selectOptions(screen.getByLabelText('Word bank'), 'garden');
  expect(screen.getByLabelText('Edit bank')).toHaveDisplayValue('garden');
  await user.selectOptions(screen.getByLabelText('Word bank'), 'kitchen');
  expect(screen.getByLabelText('Edit bank')).toHaveDisplayValue('kitchen');
});

test('saving keeps the puzzle that was open', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    const body = options?.body ? JSON.parse(String(options.body)) : {};
    const saved = String(url).endsWith('/save') ? { ...project, source: body.source } : project;
    return new Response(JSON.stringify(saved));
  });
  history.replaceState(null, '', '/books/garden-demo/edit');
  render(<App />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Next →' }));
  fireEvent.change(screen.getByLabelText('Puzzle title'), { target: { value: 'Kitchen Herbs' } });
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await screen.findByText('Saved and reloaded from source.');
  expect(screen.getByLabelText('Puzzle title')).toHaveValue('Kitchen Herbs');
});

test.each([
  ['composition.front_matter.0.title', 'Book: front matter, item 1: title', 'pages'],
  ['coloring.pages.2.artwork', 'Coloring page entry 3: artwork', 'pages'],
  ['coloring.artwork.1.title', 'Drawing 2: title', 'artwork'],
  ['coloring.layout.margin', 'Coloring layout: margin', 'pages'],
  ['book.title', 'Book title', 'settings'],
])('in a coloring book, %s is shown as %s', (path, label, section) => {
  expect(placeOf(path, coloringData.source as unknown as Source)).toEqual({ label, section });
});

test('saving keeps what was typed meanwhile, ready to be saved next', async () => {
  const revisions: string[] = [];
  let release = () => {};
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    if (!String(url).endsWith('/save')) return new Response(JSON.stringify(project));
    const body = JSON.parse(String(options!.body));
    revisions.push(body.revision);
    if (revisions.length === 1) await new Promise<void>((done) => (release = done));
    return new Response(
      JSON.stringify({ ...project, source: body.source, revision: `sha256-${revisions.length}` }),
    );
  });
  history.replaceState(null, '', '/books/garden-demo/edit');
  render(<App />);
  const title = await screen.findByLabelText('Puzzle title');
  fireEvent.change(title, { target: { value: 'First' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(revisions).toHaveLength(1));
  fireEvent.change(title, { target: { value: 'Second' } });
  release();
  expect(await screen.findByText(/changed since is not saved yet/)).toBeVisible();
  expect(screen.getByLabelText('Puzzle title')).toHaveValue('Second');
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(revisions).toEqual([project.revision, 'sha256-1']));
});
