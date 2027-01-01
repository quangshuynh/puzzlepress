import type { Source } from './editor-fields';

// Python names a problem by its place in book.yaml. This turns that path into the words the
// author sees in Studio and the page where it can be fixed. It judges nothing: a path it does
// not know keeps its own text.
export interface Place {
  label: string;
  /** The project section to open; undefined when Studio has no field for it. */
  section: string | undefined;
}

const FIELDS: Record<string, string> = {
  id: 'ID',
  title: 'title',
  theme: 'theme',
  bank: 'word bank',
  difficulty: 'difficulty profile',
  variant: 'grid variant',
  target_ids: 'words',
  width: 'grid width',
  height: 'grid height',
  directions: 'directions',
  max_restarts: 'maximum restarts',
  max_attempts: 'maximum attempts',
  text: 'text',
  front_matter: 'front matter',
  back_matter: 'back matter',
  puzzles: 'puzzle pages',
  solutions: 'solutions',
  page_numbers: 'page numbers',
  running_heads: 'running heads',
  left: 'left-hand pages',
  right: 'right-hand pages',
};
const BOOK: Record<string, string> = {
  title: 'Book title',
  subtitle: 'Subtitle',
  author: 'Author',
  imprint: 'Imprint',
  language: 'Language',
  description: 'Book description',
  id: 'Book ID',
};
const PAGES: Record<string, [string, string]> = {
  interior: ['Interior design', 'interior'],
  cover: ['Cover design', 'cover'],
  publishing: ['Publishing details', 'publishing'],
  catalog: ['Catalog', 'settings'],
  print: ['Page size and paper', 'settings'],
};

// Parts of the composition that are edited on the Interior page, beside what they print.
const ON_INTERIOR: [string, string][] = [
  ['composition.puzzles.dividers', 'Theme dividers'],
  ['composition.puzzles.layout', 'Puzzle page layout'],
  ['composition.solutions.per_page', 'Solutions per page'],
];

const field = (name: string | undefined) => (name ? (FIELDS[name] ?? name) : '');
const detail = (label: string, rest: string) => (rest ? `${label}: ${rest}` : label);
const isIndex = (part: string | undefined) => part !== undefined && /^\d+$/.test(part);

export function placeOf(path: string, source: Source): Place {
  const [top, ...parts] = path.split('.');
  if (top === 'book') return { label: BOOK[parts[0]] ?? 'Book details', section: 'settings' };
  if (path === 'build.seed') return { label: 'Project seed', section: 'edit' };
  if (top === 'print' && parts[0] === 'margins')
    return { label: detail('Page margins', field(parts[1])), section: 'settings' };
  if (top === 'word_search') return { label: wordSearch(parts, source), section: 'edit' };
  if (top === 'coloring') {
    const [group, index, ...rest] = parts;
    const last = field(rest.at(-1) ?? (isIndex(index) ? undefined : index));
    if (group === 'artwork')
      return {
        label: detail(isIndex(index) ? `Drawing ${Number(index) + 1}` : 'Artwork', last),
        section: 'artwork',
      };
    return {
      label: detail(
        group === 'pages' && isIndex(index)
          ? `Coloring page entry ${Number(index) + 1}`
          : `Coloring ${group ?? 'book'}`,
        last,
      ),
      section: 'pages',
    };
  }
  if (top === 'composition') {
    const own = ON_INTERIOR.find(([start]) => path === start || path.startsWith(`${start}.`));
    const rest = own ? path.slice(own[0].length + 1).split('.') : parts.slice(1);
    const index = rest.find(isIndex);
    const last = rest.at(-1);
    const part = own ? own[1] : detail('Book', field(parts[0]));
    return {
      label: detail(
        part + (index ? `, item ${Number(index) + 1}` : ''),
        isIndex(last) ? '' : field(last),
      ),
      section: source.coloring ? 'pages' : own ? 'interior' : 'book',
    };
  }
  const page = PAGES[top];
  return page ? { label: page[0], section: page[1] } : { label: path, section: undefined };
}

function wordSearch([group, index, name, item, part]: string[], source: Source): string {
  const content = source.word_search;
  const at = Number(index);
  if (group === 'puzzles' && index) {
    const puzzle = content?.puzzles[at];
    const label = `Puzzle ${at + 1}${puzzle?.title ? `, “${puzzle.title}”` : ''}`;
    const word = name === 'target_ids' && item ? `word ${Number(item) + 1}` : field(name);
    return detail(label, word);
  }
  if (group === 'banks' && index) {
    const word = item ? `${part === 'id' ? 'ID of ' : ''}word ${Number(item) + 1}` : '';
    return detail(
      `Word bank ${content?.banks[at]?.id || at + 1}`,
      word || (name === 'entries' ? 'words' : field(name)),
    );
  }
  if (group === 'profiles' && index)
    return detail(`Difficulty profile ${content?.profiles[at]?.id || at + 1}`, field(name));
  if (group === 'quality')
    return detail(
      'Quality policy',
      index === 'prohibited_words' && name
        ? `prohibited word ${Number(name) + 1}`
        : (index ?? '').replaceAll('_', ' '),
    );
  if (group === 'generation_version') return 'Grid rules';
  return { puzzles: 'Puzzles', banks: 'Word banks', profiles: 'Difficulty profiles' }[group] ?? '';
}
