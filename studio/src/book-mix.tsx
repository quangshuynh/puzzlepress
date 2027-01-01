import { useState } from 'react';
import { gatherThemes, moveTheme, orderLevels, themeRows } from './content-edits';
import { counted, type Content } from './editor-fields';
import type { Definition } from './types';

/** How many puzzles each theme has at each level, and the order of the themes. */
export function BookMix({
  content,
  onList,
  onArrange,
}: {
  content: Content;
  /** List the puzzles of a theme, a level or both; an empty name stands for all. */
  onList: (theme: string, level: string) => void;
  onArrange: (puzzles: Definition[]) => void;
}) {
  const { puzzles } = content;
  const rows = themeRows(puzzles);
  const used = new Set(puzzles.map((puzzle) => puzzle.difficulty));
  const levels = [
    ...content.profiles.map((profile) => profile.id).filter((id) => used.delete(id)),
    ...used, // Levels that a puzzle names but the book does not define.
  ];
  const size = new Map(content.profiles.map((p) => [p.id, `${p.width} × ${p.height}`]));
  const split = rows.filter((row) => row.places > 1);
  const ordered = orderLevels(puzzles, levels);
  const unordered = !split.length && ordered.some((puzzle, index) => puzzle !== puzzles[index]);
  const movable = !split.length && rows.length > 1;

  const cell = (count: number, theme: string | undefined, level: string) => {
    if (!count) return <span className="muted">0</span>;
    if (theme === undefined) return count; // The list cannot show only puzzles without one.
    const of = [level, count === 1 ? 'puzzle' : 'puzzles'].filter(Boolean).join(' ');
    return (
      <button
        type="button"
        aria-label={`List ${count} ${of}${theme ? ` of ${theme}` : ''}`}
        onClick={() => onList(theme, level)}
      >
        {count}
      </button>
    );
  };
  return (
    <details className="book-mix">
      <summary>
        Themes and levels · {counted(rows.length, 'theme')}, {counted(levels.length, 'level')}
      </summary>
      <p className="small muted">
        Choose a number to list those puzzles. Themes stand in the order of the book.
      </p>
      <div className="mix-scroll">
        <table className="mix-table" aria-label="Puzzles by theme and level">
          <thead>
            <tr>
              <th scope="col">Theme</th>
              {levels.map((level) => (
                <th key={level} scope="col">
                  {level}
                  {size.has(level) && <small>{size.get(level)}</small>}
                </th>
              ))}
              <th scope="col">All</th>
              {movable && (
                <th scope="col">
                  <span className="sr-only">Order</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.theme}>
                <th scope="row">{row.theme || 'No theme'}</th>
                {levels.map((level) => (
                  <td key={level}>{cell(row.levels[level] ?? 0, row.theme || undefined, level)}</td>
                ))}
                <td>{cell(row.count, row.theme || undefined, '')}</td>
                {movable && (
                  <td className="mix-order">
                    {([-1, 1] as const).map((by) => (
                      <button
                        key={by}
                        type="button"
                        aria-label={`Move ${row.theme || 'puzzles without a theme'} ${by < 0 ? 'up' : 'down'}`}
                        disabled={!rows[index + by]}
                        onClick={() => onArrange(moveTheme(puzzles, row.theme, by))}
                      >
                        {by < 0 ? '↑' : '↓'}
                      </button>
                    ))}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">All themes</th>
              {levels.map((level) => (
                <td key={level}>
                  {cell(
                    rows.reduce((sum, row) => sum + (row.levels[level] ?? 0), 0),
                    '',
                    level,
                  )}
                </td>
              ))}
              <td>{cell(puzzles.length, '', '')}</td>
              {movable && <td />}
            </tr>
          </tfoot>
        </table>
      </div>
      {split.length > 0 && (
        <div className="mix-advice">
          <p className="small">
            {split.length < 4
              ? split
                  .map((row) => row.theme || 'Puzzles without a theme')
                  .join(', ')
                  .replace(/, ([^,]*)$/, ' and $1')
              : `${split.length} themes`}{' '}
            {split.length === 1 ? 'stands' : 'stand'} in more than one place. That is fine in a
            mixed book; theme pages and a contents page need each theme together.
          </p>
          <button
            type="button"
            className="small-button"
            onClick={() => onArrange(gatherThemes(puzzles))}
          >
            Put each theme together
          </button>
        </div>
      )}
      {unordered && (
        <div className="mix-advice">
          <p className="small">Inside a theme, the levels are not in the order of this table.</p>
          <button type="button" className="small-button" onClick={() => onArrange(ordered)}>
            Order each theme from {levels[0]} to {levels.at(-1)}
          </button>
        </div>
      )}
      {movable && <p className="small muted">Another order changes page numbers, never a grid.</p>}
    </details>
  );
}

/** One change to every puzzle the list shows. */
export function ChangeListed({
  listed,
  themes,
  levels,
  onChange,
}: {
  listed: Definition[];
  themes: string[];
  levels: string[];
  onChange: (patch: Partial<Definition>) => void;
}) {
  const [theme, setTheme] = useState('');
  const [level, setLevel] = useState('');
  const [message, setMessage] = useState('');
  const puzzles = counted(listed.length, 'puzzle');
  return (
    <>
      <details className="change-listed">
        <summary>Change the {listed.length} listed</summary>
        <label htmlFor="new-theme">New theme</label>
        <input
          id="new-theme"
          list="book-themes"
          placeholder="Keep"
          value={theme}
          onChange={(event) => setTheme(event.target.value)}
        />
        <datalist id="book-themes">
          {themes.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        <label htmlFor="new-level">New level</label>
        <select id="new-level" value={level} onChange={(event) => setLevel(event.target.value)}>
          <option value="">Keep</option>
          {levels.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="small-button"
          disabled={!listed.length || !(theme.trim() || level)}
          onClick={() => {
            onChange({
              ...(theme.trim() && { theme: theme.trim() }),
              ...(level && { difficulty: level }),
            });
            setTheme('');
            setLevel('');
            setMessage(`Changed ${puzzles}.`);
          }}
        >
          Change {puzzles}
        </button>
      </details>
      <p role="status" className="small navigator-status">
        {message}
      </p>
    </>
  );
}
