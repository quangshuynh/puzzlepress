import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { App } from './App';
import type { Source } from './editor-fields';
import projectData from './fixtures/project.json';

// Four puzzles in two themes; the second Flowers puzzle stands apart from the first.
const project = structuredClone(projectData);
const words = project.source.word_search;
words.puzzles.push(
  { ...words.puzzles[0]!, id: 'borders', title: 'Along the Border', difficulty: 'varied' },
  { ...words.puzzles[1]!, id: 'pots', title: 'Pots and Pans', target_ids: ['mint', 'sage'] },
);

function setup(book = project) {
  let sent: Source | undefined;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    if (String(url).endsWith('/draft/validate')) {
      sent = JSON.parse(String(options?.body)).source;
      return new Response(JSON.stringify({ source: sent, identity: 'sha256-x' }));
    }
    return new Response(JSON.stringify(book));
  });
  history.replaceState(null, '', '/books/garden-demo/edit');
  render(<App />);
  return {
    user: userEvent.setup(),
    /** The word-search part of the draft, as it would be sent to Python. */
    draft: async () => {
      sent = undefined;
      fireEvent.click(screen.getByRole('button', { name: 'Validate draft' }));
      await waitFor(() => expect(sent).toBeDefined());
      return sent!.word_search!;
    },
  };
}
const listed = () =>
  within(screen.getByRole('list', { name: 'Puzzle definitions' }))
    .getAllByRole('button')
    .map((button) => button.textContent);
const mix = async (summary = '2 themes, 2 levels') => {
  fireEvent.click(await screen.findByText(`Themes and levels · ${summary}`));
  return within(screen.getByRole('table', { name: 'Puzzles by theme and level' }));
};

test('the table counts puzzles by theme and level, and a count lists those puzzles', async () => {
  const { user } = setup();
  const table = await mix();
  const cells = table
    .getAllByRole('row')
    .map((row) => [...row.querySelectorAll('th, td')].slice(0, 4).map((cell) => cell.textContent));
  expect(cells[0]!.map((text) => text!.replace(/\d.*/, ''))).toEqual([
    'Theme',
    'gentle',
    'varied',
    'All',
  ]);
  expect(cells.slice(1)).toEqual([
    ['Flowers', '1', '1', '2'],
    ['Herbs', '0', '2', '2'],
    ['All themes', '1', '3', '4'],
  ]);
  await user.click(table.getByRole('button', { name: 'List 2 varied puzzles of Herbs' }));
  expect(listed()).toHaveLength(2);
  expect(screen.getByLabelText('Filter by theme')).toHaveValue('Herbs');
  expect(screen.getByLabelText('Filter by difficulty')).toHaveValue('varied');
});

test('a theme in two places is pointed out and put together, and themes change places', async () => {
  const { user, draft } = setup();
  await mix();
  expect(screen.getByText(/Flowers and Herbs stand in more than one place/)).toBeVisible();
  // Until then there is no order of themes to change.
  expect(screen.queryByRole('button', { name: /^Move Herbs/ })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Put each theme together' }));
  expect((await draft()).puzzles.map((p) => p.id)).toEqual(['flowers', 'borders', 'herbs', 'pots']);
  expect(screen.queryByText(/in more than one place/)).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Move Flowers up' })).toBeDisabled();
  await user.click(screen.getByRole('button', { name: 'Move Herbs up' }));
  expect((await draft()).puzzles.map((p) => p.id)).toEqual(['herbs', 'pots', 'flowers', 'borders']);
  // The puzzle that was open stays open, wherever it moved.
  expect(screen.getByLabelText('Puzzle ID')).toHaveValue('flowers');
  expect(screen.getByRole('heading', { name: /Puzzle 3 of 4/ })).toBeVisible();
});

test('levels out of order inside a theme can be put in order', async () => {
  const mixed = structuredClone(projectData);
  const { puzzles } = mixed.source.word_search;
  for (const puzzle of puzzles) puzzle.theme = 'Garden';
  puzzles.reverse(); // The varied puzzle first, then the gentle one.
  const { user, draft } = setup(mixed);
  await mix('1 theme, 2 levels');
  const order = screen.getByRole('button', { name: 'Order each theme from gentle to varied' });
  await user.click(order);
  expect((await draft()).puzzles.map((p) => p.difficulty)).toEqual(['gentle', 'varied']);
  expect(order).not.toBeInTheDocument();
});

test('one change is made to every puzzle listed', async () => {
  const { user, draft } = setup();
  await user.selectOptions(await screen.findByLabelText('Filter by theme'), 'Flowers');
  await user.click(screen.getByText('Change the 2 listed'));
  await user.type(screen.getByLabelText('New theme'), 'Blossoms');
  await user.selectOptions(screen.getByLabelText('New level'), 'varied');
  await user.click(screen.getByRole('button', { name: 'Change 2 puzzles' }));
  const { puzzles } = await draft();
  expect(puzzles.map((p) => `${p.theme} ${p.difficulty}`)).toEqual([
    'Blossoms varied',
    'Herbs varied',
    'Blossoms varied',
    'Herbs varied',
  ]);
  // The list follows its theme to the new name instead of going empty.
  expect(screen.getByLabelText('Filter by theme')).toHaveValue('Blossoms');
  expect(screen.getByText('Changed 2 puzzles.')).toBeVisible();
});

test('a list of words is pasted into a bank at once', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByText('Add several words'));
  const box = screen.getByLabelText('Words, one per line');
  await user.click(box);
  await user.paste('Basil\nLemon balm\nrose');
  await user.click(screen.getByRole('button', { name: 'Add these words' }));
  expect(screen.getByText('Added 2 words. Already in this bank: rose.')).toBeVisible();
  expect(box).toHaveValue('');
  expect((await draft()).banks[0]!.entries.slice(-2)).toEqual([
    { id: 'basil', display: 'Basil' },
    { id: 'lemon-balm', display: 'Lemon balm' },
  ]);
});

test('a new bank is named, and a rename takes its puzzles along', async () => {
  const { user, draft } = setup();
  const name = await screen.findByLabelText('Bank name');
  await user.clear(name);
  await user.type(name, 'plants');
  // Nothing changes while the name is half typed.
  expect(screen.getByLabelText('Word bank')).toHaveValue('garden');
  await user.tab();
  expect(screen.getByLabelText('Word bank')).toHaveValue('plants');

  await user.click(screen.getByRole('button', { name: 'New bank' }));
  expect(screen.getByLabelText('Edit bank')).toHaveDisplayValue('bank-2');
  await waitFor(() => expect(name).toHaveFocus());
  await user.clear(name);
  await user.type(name, 'plants{Enter}');
  expect(screen.getByText('Another bank has this name.')).toBeVisible();
  const { banks, puzzles } = await draft();
  expect(banks.map((bank) => bank.id)).toEqual(['plants', 'bank-2']);
  expect(new Set(puzzles.map((p) => p.bank))).toEqual(new Set(['plants']));

  // Only a bank no puzzle uses can go.
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  await user.click(screen.getByRole('button', { name: 'Remove bank' }));
  expect((await draft()).banks.map((bank) => bank.id)).toEqual(['plants']);
  expect(screen.getByRole('button', { name: 'Remove bank' })).toBeDisabled();
  expect(screen.getByText('4 puzzles use this bank.')).toBeInTheDocument();
});

test('a new profile starts as a copy for the open puzzle and can be renamed', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByText(/^Profile settings/));
  await user.click(screen.getByRole('button', { name: 'New profile from this one' }));
  const name = screen.getByLabelText('Profile name');
  expect(name).toHaveValue('gentle-2');
  await user.clear(name);
  await user.type(name, 'expert{Enter}');
  const { profiles, puzzles } = await draft();
  expect(profiles.map((p) => p.id)).toEqual(['gentle', 'varied', 'expert']);
  expect(profiles[2]).toEqual({ ...profiles[0], id: 'expert' });
  expect(puzzles.map((p) => p.difficulty)).toEqual(['expert', 'varied', 'varied', 'varied']);
});

test('a long bank shows its words one by one only when asked', async () => {
  const long = structuredClone(projectData);
  const [bank] = long.source.word_search.banks;
  for (let n = 1; n <= 20; n++) bank!.entries.push({ id: `extra-${n}`, display: `WORD ${n}` });
  const { user } = setup(long);
  const summary = await screen.findByText('Edit the 26 words one by one');
  expect(screen.getByLabelText('Word 26')).not.toBeVisible();
  await user.click(summary);
  expect(screen.getByLabelText('Word 26')).toBeVisible();
});

test('words are picked from a list that shows where each is used', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByText('Choose words from garden'));
  const picker = within(screen.getByRole('group', { name: 'Words in garden' }));
  expect(picker.getByRole('checkbox', { name: 'ROSE also in puzzle 3' })).toBeChecked();
  expect(picker.getByRole('checkbox', { name: 'MINT also in puzzles 2, 4' })).not.toBeChecked();
  await user.click(picker.getByRole('checkbox', { name: 'MINT also in puzzles 2, 4' }));
  await user.click(picker.getByRole('checkbox', { name: 'ROSE also in puzzle 3' }));
  expect((await draft()).puzzles[0]!.target_ids).toEqual(['lily', 'iris', 'mint']);
});

test('words the new bank does not have can be removed together', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByRole('button', { name: 'New bank' }));
  await user.selectOptions(screen.getByLabelText('Word bank'), 'bank-2');
  // The selection is kept until the author decides.
  expect(screen.getByText('Missing target: rose')).toBeVisible();
  await user.click(
    screen.getByRole('button', { name: 'Remove 3 words that bank-2 does not have' }),
  );
  expect((await draft()).puzzles[0]!.target_ids).toEqual([]);
  expect(screen.queryByRole('button', { name: /does not have/ })).not.toBeInTheDocument();
});

test('words no puzzle uses yet are added in one step', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByText('Add several words'));
  await user.type(screen.getByLabelText('Words, one per line'), 'basil{Enter}dill');
  expect(screen.queryByRole('button', { name: /unused word/ })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Add these words' }));
  await user.click(screen.getByRole('button', { name: 'Add 2 unused words from garden' }));
  expect((await draft()).puzzles[0]!.target_ids).toEqual(['rose', 'lily', 'iris', 'basil', 'dill']);
});

test('a puzzle is added after the open one, with its theme, bank and level', async () => {
  const { user, draft } = setup();
  await user.click(await screen.findByRole('button', { name: /The Herb Garden/ }));
  await user.click(screen.getByRole('button', { name: 'Add puzzle' }));
  const { puzzles } = await draft();
  expect(puzzles.map((p) => p.id)).toEqual(['flowers', 'herbs', 'puzzle-1', 'borders', 'pots']);
  expect(puzzles[2]).toMatchObject({ theme: 'Herbs', bank: 'garden', difficulty: 'varied' });
  expect(screen.getByLabelText('Puzzle ID')).toHaveValue('puzzle-1');
});
