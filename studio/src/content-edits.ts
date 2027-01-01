/** Edits of a word-search draft that touch more than one field. Python checks the result. */
import type { Content, Source } from './editor-fields';
import type { Definition } from './types';

type Bank = Content['banks'][number];

export interface ThemeRow {
  theme: string;
  count: number;
  /** In how many separate runs its puzzles stand; more than one splits the section. */
  places: number;
  levels: Record<string, number>;
}

/** The themes in the order the book reaches them. */
export function themeRows(puzzles: Definition[]): ThemeRow[] {
  const rows = new Map<string, ThemeRow>();
  puzzles.forEach((puzzle, index) => {
    const { theme, difficulty } = puzzle;
    const row = rows.get(theme) ?? { theme, count: 0, places: 0, levels: {} };
    row.count += 1;
    if (puzzles[index - 1]?.theme !== theme) row.places += 1;
    row.levels[difficulty] = (row.levels[difficulty] ?? 0) + 1;
    rows.set(theme, row);
  });
  return [...rows.values()];
}

function inOrder(puzzles: Definition[], themes: string[]): Definition[] {
  return themes.flatMap((theme) => puzzles.filter((puzzle) => puzzle.theme === theme));
}

/** Every theme in one place, at the place of its first puzzle. */
export function gatherThemes(puzzles: Definition[]): Definition[] {
  return inOrder(
    puzzles,
    themeRows(puzzles).map((row) => row.theme),
  );
}

/** The puzzles with one whole theme moved past its neighbour. */
export function moveTheme(puzzles: Definition[], theme: string, by: 1 | -1): Definition[] {
  const themes = themeRows(puzzles).map((row) => row.theme);
  const from = themes.indexOf(theme);
  const to = from + by;
  if (from < 0 || to < 0 || to >= themes.length) return puzzles;
  [themes[from], themes[to]] = [themes[to]!, themes[from]!];
  return inOrder(puzzles, themes);
}

/** The puzzles with the levels of each theme in the given order; the rest keeps its order. */
export function orderLevels(puzzles: Definition[], levels: string[]): Definition[] {
  const rank = (puzzle: Definition) => {
    const at = levels.indexOf(puzzle.difficulty);
    return at < 0 ? levels.length : at;
  };
  return themeRows(puzzles).flatMap(({ theme }) =>
    puzzles.filter((puzzle) => puzzle.theme === theme).sort((a, b) => rank(a) - rank(b)),
  );
}

const letters = (word: string) =>
  word
    .normalize('NFD')
    .replace(/[^\p{L}\p{N}]/gu, '')
    .toLowerCase();

/** Words from pasted text, one a line or separated by commas, each with an ID of its own. */
export function addWords(
  bank: Bank,
  text: string,
): { entries: Bank['entries']; present: string[] } {
  const entries = [...bank.entries];
  const present: string[] = [];
  for (const line of text.split(/[\n,;\t]/)) {
    const display = line.trim().replace(/\s+/g, ' ');
    if (!display) continue;
    const same = letters(display);
    if (same && entries.some((entry) => letters(entry.display) === same)) {
      present.push(display);
      continue;
    }
    entries.push({
      id: free(
        wordId(display),
        entries.map((entry) => entry.id),
      ),
      display,
    });
  }
  return { entries, present };
}

function wordId(word: string): string {
  const plain = word
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60);
  return plain || 'word';
}

/** The ID itself, or with the first number that makes it one of a kind. */
export function free(id: string, taken: string[]): string {
  let n = 1;
  let next = id;
  while (taken.includes(next)) next = `${id}-${++n}`;
  return next;
}

/** The content with a bank renamed everywhere, or null when the name is taken. */
export function renameBank(content: Content, from: string, to: string): Content | null {
  if (content.banks.some((bank) => bank.id === to)) return null;
  return {
    ...content,
    banks: content.banks.map((bank) => (bank.id === from ? { ...bank, id: to } : bank)),
    puzzles: content.puzzles.map((p) => (p.bank === from ? { ...p, bank: to } : p)),
  };
}

/** The content with a level renamed everywhere, or null when the name is taken. */
export function renameLevel(content: Content, from: string, to: string): Content | null {
  if (content.profiles.some((profile) => profile.id === to)) return null;
  return {
    ...content,
    profiles: content.profiles.map((p) => (p.id === from ? { ...p, id: to } : p)),
    puzzles: content.puzzles.map((p) => (p.difficulty === from ? { ...p, difficulty: to } : p)),
  };
}

/** Which puzzles, by their number, use each word of a bank. */
export function usesOf(content: Content, bank: string): Map<string, number[]> {
  const uses = new Map<string, number[]>();
  content.puzzles.forEach((puzzle, index) => {
    if (puzzle.bank !== bank) return;
    for (const id of puzzle.target_ids) uses.set(id, [...(uses.get(id) ?? []), index + 1]);
  });
  return uses;
}

/** The words of a bank that no puzzle uses, in the bank's order. */
export function unusedWords(content: Content, bank: string): string[] {
  const uses = usesOf(content, bank);
  const entries = content.banks.find((b) => b.id === bank)?.entries ?? [];
  return entries.map((entry) => entry.id).filter((id) => !uses.has(id));
}

const WORDS = 12;

/** Unused words that bring a puzzle up to what the other puzzles of its level hold. */
export function nextUnused(content: Content, puzzle: Definition): string[] {
  const others = content.puzzles
    .filter((p) => p !== puzzle && p.difficulty === puzzle.difficulty && p.target_ids.length)
    .map((p) => p.target_ids.length)
    .sort((a, b) => a - b);
  const usual = others[Math.floor((others.length - 1) / 2)] ?? WORDS;
  const room = Math.max(0, usual - puzzle.target_ids.length);
  return unusedWords(content, puzzle.bank).slice(0, room);
}

/** The book with changed puzzles. A theme page follows its theme to a new name: without this,
    renaming a theme would leave a page for a theme that no puzzle has, which cannot be saved. */
export function withPuzzles(source: Source, puzzles: Definition[]): Source {
  const before = source.word_search?.puzzles ?? [];
  const next = {
    ...source,
    ...(source.word_search && { word_search: { ...source.word_search, puzzles } }),
  };
  const dividers = source.composition?.puzzles.dividers;
  if (!dividers || before.length !== puzzles.length) return next;
  const left = new Set(puzzles.map((puzzle) => puzzle.theme));
  const taken = new Set(dividers.themes.map((page) => page.theme));
  const themes = dividers.themes.map((page) => {
    if (left.has(page.theme)) return page;
    const names = new Set(
      puzzles.filter((_, i) => before[i]!.theme === page.theme).map((puzzle) => puzzle.theme),
    );
    const [name] = names;
    return names.size === 1 && name && !taken.has(name) ? { ...page, theme: name } : page;
  });
  return {
    ...next,
    composition: {
      ...source.composition!,
      puzzles: { ...source.composition!.puzzles, dividers: { ...dividers, themes } },
    },
  };
}
