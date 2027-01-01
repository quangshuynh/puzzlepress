import { test, expect } from 'vitest';
import {
  addWords,
  gatherThemes,
  moveTheme,
  nextUnused,
  orderLevels,
  renameBank,
  renameLevel,
  themeRows,
  unusedWords,
  usesOf,
  withPuzzles,
} from './content-edits';
import type { Content, Source } from './editor-fields';
import type { Definition } from './types';

const puzzle = (id: string, theme: string, difficulty: string, ...target_ids: string[]) =>
  ({ id, title: id, theme, difficulty, bank: 'sea', target_ids }) as Definition;
const ids = (puzzles: Definition[]) => puzzles.map((p) => p.id).join(' ');

const PUZZLES = [
  puzzle('a', 'Shore', 'easy', 'crab', 'tide'),
  puzzle('b', 'Harbour', 'easy', 'crab'),
  puzzle('c', 'Shore', 'hard'),
  puzzle('d', '', 'hard'),
  puzzle('e', 'Harbour', 'easy'),
];

const CONTENT = {
  banks: [
    {
      id: 'sea',
      entries: ['Crab', 'Tide', 'Kelp', 'Gull'].map((w) => ({ id: w.toLowerCase(), display: w })),
    },
    { id: 'land', entries: [] },
  ],
  profiles: [{ id: 'easy' }, { id: 'hard' }],
  puzzles: PUZZLES,
} as unknown as Content;

test('themes are listed in book order with their levels and the places they stand in', () => {
  expect(themeRows(PUZZLES)).toEqual([
    { theme: 'Shore', count: 2, places: 2, levels: { easy: 1, hard: 1 } },
    { theme: 'Harbour', count: 2, places: 2, levels: { easy: 2 } },
    { theme: '', count: 1, places: 1, levels: { hard: 1 } },
  ]);
});

test('gathering puts each theme together where it first appears and keeps the order inside it', () => {
  const gathered = gatherThemes(PUZZLES);
  expect(ids(gathered)).toBe('a c b e d');
  expect(themeRows(gathered).every((row) => row.places === 1)).toBe(true);
});

test('a theme moves past its neighbour as a whole', () => {
  const together = gatherThemes(PUZZLES);
  expect(ids(moveTheme(together, 'Harbour', -1))).toBe('b e a c d');
  expect(ids(moveTheme(together, 'Shore', 1))).toBe('b e a c d');
  // Already first or last: nothing to pass.
  expect(moveTheme(together, 'Shore', -1)).toEqual(together);
  expect(moveTheme(together, '', 1)).toEqual(together);
});

test('levels are put in their own order inside each theme', () => {
  const together = gatherThemes(PUZZLES);
  expect(ids(orderLevels(together, ['hard', 'easy']))).toBe('c a b e d');
  // A level that is not in the list comes last instead of being lost.
  expect(ids(orderLevels(together, ['hard']))).toBe('c a b e d');
});

test('pasted words become entries with readable IDs of their own', () => {
  const bank = { id: 'sea', entries: [{ id: 'crab', display: 'Crab' }] };
  const { entries, present } = addWords(
    bank,
    'Tide pool\n\n  gull , crab;KELP\nTide-pool\nÉcume\t',
  );
  expect(entries).toEqual([
    { id: 'crab', display: 'Crab' },
    { id: 'tide-pool', display: 'Tide pool' },
    { id: 'gull', display: 'gull' },
    { id: 'kelp', display: 'KELP' },
    { id: 'ecume', display: 'Écume' },
  ]);
  // The bank holds these already, whatever their spelling of spaces and capitals.
  expect(present).toEqual(['crab', 'Tide-pool']);
});

test('an ID that is taken gets a number, and one without letters gets a plain one', () => {
  const bank = { id: 'sea', entries: [{ id: 'gull', display: 'Seagull' }] };
  expect(addWords(bank, 'Gull\n???').entries.slice(1)).toEqual([
    { id: 'gull-2', display: 'Gull' },
    { id: 'word', display: '???' },
  ]);
});

test('renaming a bank or a level takes the puzzles that use it along', () => {
  const bank = renameBank(CONTENT, 'sea', 'ocean')!;
  expect(bank.banks[0]!.id).toBe('ocean');
  expect(bank.puzzles.every((p) => p.bank === 'ocean')).toBe(true);
  const level = renameLevel(CONTENT, 'hard', 'expert')!;
  expect(level.profiles.map((p) => p.id)).toEqual(['easy', 'expert']);
  expect(level.puzzles.map((p) => p.difficulty)).toEqual([
    'easy',
    'easy',
    'expert',
    'expert',
    'easy',
  ]);
  // Two banks of one name could not be told apart again.
  expect(renameBank(CONTENT, 'sea', 'land')).toBeNull();
  expect(renameLevel(CONTENT, 'hard', 'easy')).toBeNull();
});

test('uses and unused words are counted over the whole book', () => {
  expect(usesOf(CONTENT, 'sea')).toEqual(
    new Map([
      ['crab', [1, 2]],
      ['tide', [1]],
    ]),
  );
  expect(unusedWords(CONTENT, 'sea')).toEqual(['kelp', 'gull']);
});

test('a puzzle is filled up to what its level usually holds, never with a word twice', () => {
  // The other puzzles of level "easy" hold 1 and 2 words: the lower middle counts.
  expect(nextUnused(CONTENT, CONTENT.puzzles[4]!)).toEqual(['kelp']);
  expect(nextUnused(CONTENT, CONTENT.puzzles[0]!)).toEqual([]);
  // No other puzzle to go by: up to twelve.
  const alone = { ...CONTENT, puzzles: [CONTENT.puzzles[0]!] };
  expect(nextUnused(alone, alone.puzzles[0]!)).toEqual(['kelp', 'gull']);
});

test('a theme page follows its theme to a new name, and only then', () => {
  const source = {
    word_search: CONTENT,
    composition: {
      puzzles: { dividers: { start: 'any', themes: [{ theme: 'Shore', title: 'By the sea' }] } },
    },
  } as unknown as Source;
  const pages = (rename: (p: Definition, i: number) => string) =>
    withPuzzles(
      source,
      PUZZLES.map((p, i) => ({ ...p, theme: rename(p, i) })),
    ).composition!.puzzles.dividers!.themes;
  expect(pages((p) => (p.theme === 'Shore' ? 'Coast' : p.theme))).toEqual([
    { theme: 'Coast', title: 'By the sea' },
  ]);
  // One puzzle moved, or the theme split in two: the page stays what the author wrote.
  expect(pages((p, i) => (i === 0 ? 'Coast' : p.theme))[0]!.theme).toBe('Shore');
  expect(pages((p, i) => (p.theme === 'Shore' ? `Coast ${i}` : p.theme))[0]!.theme).toBe('Shore');
});
