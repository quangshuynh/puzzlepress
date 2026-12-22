import { useRef, useState, type ReactNode, type Ref } from 'react';
import { addWords, free, nextUnused, renameBank, renameLevel, usesOf } from './content-edits';
import { counted, Field, FieldErrors, matchIssues, move, type Content } from './editor-fields';
import type { Definition, Issue, Profile } from './types';

const directions = [
  'right',
  'left',
  'down',
  'up',
  'down-right',
  'down-left',
  'up-right',
  'up-left',
];

export function ContentEditor({
  content,
  puzzle,
  selected,
  issues,
  shown,
  onChange,
  onPuzzle,
}: {
  content: Content;
  puzzle: Definition;
  selected: number;
  issues: Issue[];
  /** The path of a problem the author asked to see. */
  shown?: string;
  onChange: (content: Content) => void;
  onPuzzle: (patch: Partial<Definition>) => void;
}) {
  // The bank being edited is the one the open puzzle uses, until another is picked.
  const used = `${selected} ${puzzle.bank}`;
  const [following, setFollowing] = useState(used);
  const [picked, setPicked] = useState<number>();
  if (used !== following) {
    setFollowing(used);
    setPicked(undefined);
  }
  const [seen, setSeen] = useState(shown);
  if (shown !== seen) {
    setSeen(shown);
    const [, group, index] = shown?.split('.') ?? [];
    if (group === 'banks') setPicked(Number(index));
  }
  const own = content.banks.findIndex((b) => b.id === puzzle.bank);
  const bankIndex = picked ?? Math.max(0, own);
  const bank = content.banks[own];
  const editingBank = content.banks[bankIndex];
  const profileIndex = content.profiles.findIndex((p) => p.id === puzzle.difficulty);
  const profile = content.profiles[profileIndex];
  const path = `word_search.puzzles.${selected}`;
  const users = content.puzzles.filter((p) => p.bank === editingBank?.id).length;
  const bankName = useRef<HTMLInputElement>(null);
  const profileName = useRef<HTMLInputElement>(null);
  const fill = nextUnused(content, puzzle);
  const missing = bank
    ? puzzle.target_ids.filter((id) => !bank.entries.some((entry) => entry.id === id))
    : [];
  function setEntries(entries: Content['banks'][number]['entries']) {
    onChange({
      ...content,
      banks: content.banks.map((b, i) => (i === bankIndex ? { ...b, entries } : b)),
    });
  }
  function updateProfile(patch: Partial<Profile>) {
    onChange({
      ...content,
      profiles: content.profiles.map((p, i) => (i === profileIndex ? { ...p, ...patch } : p)),
    });
  }
  return (
    <>
      <div className="field-pair">
        <div className="editor-field">
          <label htmlFor={`${path}.bank`}>Word bank</label>
          <select
            id={`${path}.bank`}
            value={puzzle.bank}
            onChange={(e) => onPuzzle({ bank: e.target.value })}
          >
            {!bank && <option value={puzzle.bank}>{puzzle.bank || 'Choose a bank'}</option>}
            {content.banks.map((b, i) => (
              <option key={i} value={b.id}>
                {b.id}
              </option>
            ))}
          </select>
        </div>
        <div className="editor-field">
          <label htmlFor={`${path}.difficulty`}>Difficulty profile</label>
          <select
            id={`${path}.difficulty`}
            value={puzzle.difficulty}
            onChange={(e) => onPuzzle({ difficulty: e.target.value })}
          >
            {!profile && (
              <option value={puzzle.difficulty}>{puzzle.difficulty || 'Choose a profile'}</option>
            )}
            {content.profiles.map((p, i) => (
              <option key={i} value={p.id}>
                {p.id} · {p.width} × {p.height}
              </option>
            ))}
          </select>
        </div>
      </div>
      <FieldErrors
        id={`${path}.bank`}
        issues={issues.filter((i) => i.path === `${path}.bank` || i.path === `${path}.difficulty`)}
      />
      <h3 className="editor-subheading" id={`${path}.target_ids`} tabIndex={-1}>
        Selected targets <span className="muted">({puzzle.target_ids.length})</span>
      </h3>
      <p className="small muted">
        Order is authored. Changing banks keeps your selection so references can be reviewed.
      </p>
      <ol className="target-editor">
        {puzzle.target_ids.map((id, i) => (
          <li key={i}>
            <span>
              {bank?.entries.find((e) => e.id === id)?.display ?? `Missing target: ${id}`}
            </span>
            <button
              type="button"
              aria-label={`Move target ${i + 1} up`}
              disabled={i === 0}
              onClick={() => onPuzzle({ target_ids: move(puzzle.target_ids, i, -1) })}
            >
              Up
            </button>
            <button
              type="button"
              aria-label={`Move target ${i + 1} down`}
              disabled={i === puzzle.target_ids.length - 1}
              onClick={() => onPuzzle({ target_ids: move(puzzle.target_ids, i, 1) })}
            >
              Down
            </button>
            <button
              type="button"
              aria-label={`Remove target ${i + 1}`}
              onClick={() => onPuzzle({ target_ids: puzzle.target_ids.filter((_, j) => i !== j) })}
            >
              Remove
            </button>
          </li>
        ))}
      </ol>
      <FieldErrors
        id={`${path}.target_ids`}
        issues={issues.filter((i) => i.path.startsWith(`${path}.target_ids`))}
      />
      {missing.length > 0 && (
        <button
          type="button"
          className="small-button"
          onClick={() =>
            onPuzzle({ target_ids: puzzle.target_ids.filter((id) => !missing.includes(id)) })
          }
        >
          Remove {counted(missing.length, 'word')} that {puzzle.bank} does not have
        </button>
      )}
      {bank && (
        <WordPicker
          bank={bank}
          number={selected + 1}
          chosen={puzzle.target_ids}
          uses={usesOf(content, bank.id)}
          onChange={(target_ids) => onPuzzle({ target_ids })}
        />
      )}
      {fill.length > 0 && (
        <button
          type="button"
          className="small-button"
          onClick={() => onPuzzle({ target_ids: [...puzzle.target_ids, ...fill] })}
        >
          Add {counted(fill.length, 'unused word')} from {puzzle.bank}
        </button>
      )}
      <details className="editor-settings" open>
        <summary>Word banks · shared content</summary>
        <p className="small muted">
          Changes affect every puzzle referencing an entry. Removing or renaming IDs can leave
          references to repair. Python checks letters, duplicates and normalization.
        </p>
        <div className="editor-field">
          <label htmlFor="editing-bank">Edit bank</label>
          <select
            id="editing-bank"
            value={bankIndex}
            onChange={(e) => setPicked(Number(e.target.value))}
          >
            {content.banks.map((b, i) => (
              <option key={i} value={i}>
                {b.id}
              </option>
            ))}
          </select>
        </div>
        {editingBank && (
          <>
            <NameField
              label="Bank name"
              value={editingBank.id}
              path={`word_search.banks.${bankIndex}.id`}
              issues={issues}
              field={bankName}
              onRename={(name) => {
                const renamed = renameBank(content, editingBank.id, name);
                if (!renamed) return 'Another bank has this name.';
                setPicked(bankIndex);
                onChange(renamed);
              }}
            />
            <AddWords bank={editingBank} onEntries={setEntries} />
            <BankWords key={editingBank.id} count={editingBank.entries.length}>
              <div className="bank-entries">
                {editingBank.entries.map((entry, i) => {
                  const entryPath = `word_search.banks.${bankIndex}.entries.${i}`;
                  const update = (patch: Partial<typeof entry>) =>
                    onChange({
                      ...content,
                      banks: content.banks.map((b, j) =>
                        j === bankIndex
                          ? {
                              ...b,
                              entries: b.entries.map((e, k) => (k === i ? { ...e, ...patch } : e)),
                            }
                          : b,
                      ),
                    });
                  return (
                    <div className="bank-entry" key={i}>
                      <Field
                        label={`Entry ${i + 1} ID`}
                        path={`${entryPath}.id`}
                        value={entry.id}
                        issues={issues}
                        onChange={(id) => update({ id })}
                      />
                      <Field
                        label={`Word ${i + 1}`}
                        path={`${entryPath}.display`}
                        value={entry.display}
                        issues={issues}
                        onChange={(display) => update({ display })}
                      />
                      <button
                        type="button"
                        aria-label={`Remove word ${i + 1}`}
                        onClick={() => {
                          if (
                            window.confirm(
                              `Remove “${entry.display}” from bank ${editingBank.id}? Referencing puzzles will need review.`,
                            )
                          )
                            onChange({
                              ...content,
                              banks: content.banks.map((b, j) =>
                                j === bankIndex
                                  ? { ...b, entries: b.entries.filter((_, k) => k !== i) }
                                  : b,
                              ),
                            });
                        }}
                      >
                        Remove
                      </button>
                    </div>
                  );
                })}
              </div>
              <button
                type="button"
                onClick={() => {
                  let n = 1;
                  while (editingBank.entries.some((e) => e.id === `word-${n}`)) n++;
                  setEntries([...editingBank.entries, { id: `word-${n}`, display: '' }]);
                }}
              >
                Add word
              </button>
            </BankWords>
          </>
        )}
        <div className="button-row">
          <button
            type="button"
            className="small-button"
            onClick={() => {
              const id = free(
                `bank-${content.banks.length + 1}`,
                content.banks.map((b) => b.id),
              );
              onChange({ ...content, banks: [...content.banks, { id, entries: [] }] });
              setPicked(content.banks.length);
              naming(bankName);
            }}
          >
            New bank
          </button>
          {editingBank && (
            <button
              type="button"
              className="small-button"
              disabled={users > 0}
              aria-describedby="bank-users"
              onClick={() => {
                const words = counted(editingBank.entries.length, 'word');
                if (
                  editingBank.entries.length > 0 &&
                  !window.confirm(`Remove the bank “${editingBank.id}” and its ${words}?`)
                )
                  return;
                onChange({ ...content, banks: content.banks.filter((_, i) => i !== bankIndex) });
                setPicked(undefined);
              }}
            >
              Remove bank
            </button>
          )}
          <span className="small muted" id="bank-users">
            {users === 0
              ? 'No puzzle uses this bank.'
              : `${counted(users, 'puzzle')} ${users === 1 ? 'uses' : 'use'} this bank.`}
          </span>
        </div>
      </details>
      {profile && (
        <details className="editor-settings">
          <summary>Profile settings · {profile.id}</summary>
          <p className="small muted">
            Shared by {content.puzzles.filter((p) => p.difficulty === profile.id).length} puzzle(s).
            These are authored settings, not calibrated difficulty scores.
          </p>
          <NameField
            label="Profile name"
            value={profile.id}
            path={`word_search.profiles.${profileIndex}.id`}
            issues={issues}
            field={profileName}
            onRename={(name) => {
              const renamed = renameLevel(content, profile.id, name);
              if (!renamed) return 'Another profile has this name.';
              onChange(renamed);
            }}
          />
          <div className="field-pair">
            {(['width', 'height', 'max_restarts', 'max_attempts'] as const).map((key) => (
              <Field
                key={key}
                label={
                  {
                    width: 'Grid width',
                    height: 'Grid height',
                    max_restarts: 'Maximum restarts',
                    max_attempts: 'Maximum attempts',
                  }[key]
                }
                path={`word_search.profiles.${profileIndex}.${key}`}
                type="number"
                value={profile[key]}
                issues={issues}
                onChange={(value) => updateProfile({ [key]: value === '' ? NaN : Number(value) })}
              />
            ))}
          </div>
          <fieldset
            className="direction-options"
            id={`word_search.profiles.${profileIndex}.directions`}
            tabIndex={-1}
          >
            <legend>Placement directions</legend>
            {directions.map((d) => (
              <label key={d}>
                <input
                  type="checkbox"
                  checked={profile.directions.includes(d)}
                  onChange={(e) =>
                    updateProfile({
                      directions: e.target.checked
                        ? [...profile.directions, d]
                        : profile.directions.filter((v) => v !== d),
                    })
                  }
                />
                {d.replaceAll('-', ' ')}
              </label>
            ))}
          </fieldset>
          <FieldErrors
            id={`word_search.profiles.${profileIndex}.directions`}
            issues={issues.filter((i) =>
              i.path.startsWith(`word_search.profiles.${profileIndex}.directions`),
            )}
          />
          <button
            type="button"
            className="small-button"
            onClick={() => {
              const id = free(
                profile.id,
                content.profiles.map((p) => p.id),
              );
              onChange({
                ...content,
                profiles: [...content.profiles, { ...profile, id }],
                puzzles: content.puzzles.map((p) => (p === puzzle ? { ...p, difficulty: id } : p)),
              });
              naming(profileName);
            }}
          >
            New profile from this one
          </button>
        </details>
      )}
      <details className="editor-settings">
        <summary>Quality policy · shared across the book</summary>
        <Field
          label="Maximum word reuse"
          path="word_search.quality.max_word_reuse"
          value={content.quality.max_word_reuse}
          type="number"
          issues={issues}
          onChange={(value) =>
            onChange({ ...content, quality: { ...content.quality, max_word_reuse: Number(value) } })
          }
        />
        <label htmlFor="word_search.quality.prohibited_words">
          Prohibited words (one per line)
        </label>
        <textarea
          id="word_search.quality.prohibited_words"
          rows={4}
          value={content.quality.prohibited_words.join('\n')}
          onChange={(e) =>
            onChange({
              ...content,
              quality: {
                ...content.quality,
                prohibited_words: e.target.value === '' ? [] : e.target.value.split('\n'),
              },
            })
          }
        />
        <p className="small muted">
          An empty list disables screening. Findings never rewrite content or block saving a valid
          project.
        </p>
        <FieldErrors
          id="word_search.quality.prohibited_words"
          issues={issues.filter((i) => i.path.startsWith('word_search.quality.prohibited_words'))}
        />
      </details>
    </>
  );
}

/** Put the cursor in a name that was just made up, so the author can replace it. */
function naming(field: { current: HTMLInputElement | null }) {
  requestAnimationFrame(() => {
    field.current?.focus();
    field.current?.select();
  });
}

/** A name that other parts of the draft refer to. It changes when the field is left, so a
 *  half-typed name never meets another one on the way. `onRename` returns what is wrong. */
function NameField({
  label,
  value,
  path,
  issues,
  field,
  onRename,
}: {
  label: string;
  value: string;
  path: string;
  issues: Issue[];
  field: Ref<HTMLInputElement>;
  onRename: (name: string) => string | undefined;
}) {
  const [text, setText] = useState(value);
  const [seen, setSeen] = useState(value);
  const [problem, setProblem] = useState('');
  if (value !== seen) {
    setSeen(value);
    setText(value);
    setProblem('');
  }
  function commit() {
    const name = text.trim();
    if (name === value) setProblem('');
    else setProblem((name ? onRename(name) : 'Write a name.') ?? '');
  }
  const matching = [
    ...(problem ? [{ path, code: 'name', message: problem }] : []),
    ...matchIssues(issues, path),
  ];
  return (
    <div className="editor-field">
      <label htmlFor={path}>{label}</label>
      <input
        id={path}
        ref={field}
        value={text}
        aria-invalid={matching.length ? true : undefined}
        aria-describedby={matching.length ? `${path}-issues` : undefined}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') commit();
        }}
      />
      <FieldErrors id={path} issues={matching} />
    </div>
  );
}

const FEW_WORDS = 12;

/** The fields of a bank's words; those of a long bank open on request. */
function BankWords({ count, children }: { count: number; children: ReactNode }) {
  const [long] = useState(count > FEW_WORDS);
  if (!long) return children;
  return (
    <details className="add-words">
      <summary>Edit the {count} words one by one</summary>
      {children}
    </details>
  );
}

function AddWords({
  bank,
  onEntries,
}: {
  bank: Content['banks'][number];
  onEntries: (entries: Content['banks'][number]['entries']) => void;
}) {
  const [text, setText] = useState('');
  const [message, setMessage] = useState('');
  return (
    <details className="add-words">
      <summary>Add several words</summary>
      <div className="editor-field">
        <label htmlFor="several-words">Words, one per line</label>
        <textarea
          id="several-words"
          rows={5}
          value={text}
          aria-describedby="several-words-hint"
          onChange={(event) => setText(event.target.value)}
        />
        <p className="small muted field-hint" id="several-words-hint">
          Commas work too. Each word gets an ID made from its letters.
        </p>
      </div>
      <button
        type="button"
        className="small-button"
        disabled={!text.trim()}
        onClick={() => {
          const { entries, present } = addWords(bank, text);
          const added = entries.length - bank.entries.length;
          if (added) onEntries(entries);
          const known = present.length ? ` Already in this bank: ${present.join(', ')}.` : '';
          setMessage(`${added ? `Added ${counted(added, 'word')}.` : 'Nothing added.'}${known}`);
          setText('');
        }}
      >
        Add these words
      </button>
      <p role="status" className="small">
        {message}
      </p>
    </details>
  );
}

/** Every word of the bank, ticked when this puzzle has it, with the other puzzles that do. */
function WordPicker({
  bank,
  number,
  chosen,
  uses,
  onChange,
}: {
  bank: Content['banks'][number];
  number: number;
  chosen: string[];
  uses: Map<string, number[]>;
  onChange: (ids: string[]) => void;
}) {
  return (
    <details className="word-picker">
      <summary>Choose words from {bank.id}</summary>
      <fieldset>
        <legend className="sr-only">Words in {bank.id}</legend>
        {bank.entries.map((entry, index) => {
          const others = (uses.get(entry.id) ?? []).filter((puzzle) => puzzle !== number);
          return (
            <label key={index}>
              <input
                type="checkbox"
                checked={chosen.includes(entry.id)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...chosen, entry.id]
                      : chosen.filter((id) => id !== entry.id),
                  )
                }
              />
              <span>{entry.display || entry.id}</span>{' '}
              {others.length > 0 && (
                <small>
                  also in {others.length === 1 ? 'puzzle' : 'puzzles'}{' '}
                  {others.slice(0, 4).join(', ')}
                  {others.length > 4 ? ` and ${others.length - 4} more` : ''}
                </small>
              )}
            </label>
          );
        })}
      </fieldset>
    </details>
  );
}
