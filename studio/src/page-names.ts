// What people call each kind of page. Python decides which page is which.
const PAGE_NAMES: Record<string, string> = {
  title_page: 'Title page',
  copyright_page: 'Copyright page',
  contents: 'Contents page',
  instructions: 'Instructions',
  about: 'About page',
  notes: 'Notes page',
  divider: 'Divider',
  puzzle: 'Puzzle',
  puzzle_words: 'Word list',
  solutions: 'Solutions',
  coloring: 'Coloring page',
  blank: 'Intentional blank',
};

export const pageName = (kind: string) => PAGE_NAMES[kind] ?? kind;
