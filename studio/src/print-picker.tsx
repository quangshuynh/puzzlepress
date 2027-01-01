import { useState } from 'react';
import { FieldErrors, NumberField } from './editor-fields';
import { described, FieldNotes, invalid, type Notes } from './planning-fields';
import { inches, trimLabel } from './print-profiles';
import type { Issue, Margins, PrintChoice } from './types';

// Page size, paper, bleed and margins, for every page that asks for them. Python lists the
// profiles with their margins and limits (`print_choice`) and validates the answer; this
// only finds the listed profile that matches what is picked. It never picks paper for the
// author: a first size waits until one is chosen.

const sizeOf = (p: PrintChoice) => `${p.trim.width}x${p.trim.height}`;
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The same page and paper without bleed, for a book that may not print to the edge. */
export function withoutBleed(profiles: PrintChoice[], id: string): string {
  const chosen = profiles.find((p) => p.id === id);
  if (!chosen?.bleed) return id;
  const same = (p: PrintChoice) => sizeOf(p) === sizeOf(chosen) && p.paper === chosen.paper;
  return profiles.find((p) => same(p) && !p.bleed)?.id ?? '';
}

export function PrintPicker({
  path,
  profiles,
  value,
  none,
  coloring,
  notes,
  disabled = false,
  compact = false,
  hint,
  onChange,
}: {
  /** Where Python reports problems with this choice; also names the field. */
  path: string;
  profiles: PrintChoice[];
  /** A profile ID, or empty when nothing is chosen. */
  value: string;
  /** What choosing nothing is called; without it there is always a choice. */
  none?: string;
  /** Coloring books may print past the page edge. */
  coloring: boolean;
  notes: Notes;
  disabled?: boolean;
  /** In one line beside a button; what it explains is then read, not seen. */
  compact?: boolean;
  hint?: string;
  onChange: (id: string) => void;
}) {
  const [waiting, setWaiting] = useState('');
  const current = profiles.find((p) => p.id === value);
  const size = current ? sizeOf(current) : value ? '' : waiting;
  const sizes = [...new Map(profiles.map((p) => [sizeOf(p), p])).values()].sort(
    (a, b) => a.trim.width - b.trim.width || a.trim.height - b.trim.height,
  );
  const listed = profiles.filter((p) => sizeOf(p) === size);
  const papers = [...new Set(listed.map((p) => p.paper))];
  const pick = (want: { size?: string; paper?: string; bleed?: boolean }) => {
    const paper = want.paper ?? current?.paper;
    const bleed = want.bleed ?? current?.bleed ?? false;
    const at = profiles.filter((p) => sizeOf(p) === (want.size ?? size) && p.paper === paper);
    return at.find((p) => Boolean(p.bleed) === bleed) ?? at.find((p) => !p.bleed);
  };
  const choose = (found: PrintChoice | undefined) => {
    if (!found) return;
    setWaiting('');
    onChange(found.id);
  };
  const explained = compact ? 'sr-only' : 'small muted';
  const facts = current ?? listed[0];
  const description = [described(path, notes, hint), facts && `${path}-facts`];
  return (
    <div className={`print-picker${compact ? ' compact' : ''}`}>
      <div className="editor-field">
        <label htmlFor={path}>Page size</label>
        <select
          id={path}
          value={size || value}
          disabled={disabled}
          aria-invalid={invalid(path, notes)}
          aria-describedby={description.filter(Boolean).join(' ') || undefined}
          onChange={(event) => {
            const next = event.target.value;
            if (!next) {
              setWaiting('');
              if (value) onChange('');
            } else if (current) choose(pick({ size: next }));
            else setWaiting(next);
          }}
        >
          {none !== undefined && <option value="">{none}</option>}
          {value && !current && <option value={value}>{value}</option>}
          {sizes.map((p) => (
            <option key={sizeOf(p)} value={sizeOf(p)}>
              {trimLabel(p.trim)}
            </option>
          ))}
        </select>
      </div>
      {size && (
        <fieldset className="choice-group choice-row" disabled={disabled}>
          <legend>Paper</legend>
          <div>
            {papers.map((paper) => (
              <label key={paper}>
                <input
                  type="radio"
                  name={`${path}-paper`}
                  required
                  checked={current?.paper === paper}
                  onChange={() => choose(pick({ paper }))}
                />
                <span>{capital(paper)}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {current && coloring && listed.some((p) => p.bleed) && (
        <label className="check">
          <input
            type="checkbox"
            checked={Boolean(current.bleed)}
            disabled={disabled}
            onChange={(event) => choose(pick({ bleed: event.target.checked }))}
          />
          <span>Full bleed: drawings may run past the page edge</span>
        </label>
      )}
      <p className="small print-waiting" role="status">
        {waiting && !value ? 'Choose the paper to use this size.' : ''}
      </p>
      {facts && (
        <p className={explained} id={`${path}-facts`}>
          {inches(facts.trim.width, 2.54)} × {inches(facts.trim.height, 2.54)} cm.
          {current &&
            ` KDP prints ${current.pages.min} to ${current.pages.max} pages at this size on ${current.paper} paper.`}
        </p>
      )}
      {hint && (
        <p className={explained} id={`${path}-hint`}>
          {hint}
        </p>
      )}
      <FieldNotes id={path} notes={notes} />
    </div>
  );
}

const SIDES = [
  ['inside', 'Inside'],
  ['outside', 'Outside'],
  ['top', 'Top'],
  ['bottom', 'Bottom'],
] as const;

export function MarginFields({
  choice,
  value,
  issues,
  onChange,
}: {
  choice: PrintChoice;
  value: Margins | undefined;
  issues: Issue[];
  onChange: (value: Margins | undefined) => void;
}) {
  const least = choice.least_margins;
  const set = (side: keyof Margins, inches: number | undefined) => {
    const next = { ...value };
    if (inches === undefined) delete next[side];
    else next[side] = inches;
    onChange(Object.keys(next).length ? next : undefined);
  };
  return (
    <fieldset className="choice-group margin-fields">
      <legend>Page margins</legend>
      <p className="small muted">
        Inside is the binding edge. An empty side uses this size&apos;s own margin. KDP needs at
        least {least.inside} in inside, more in a book of over 150 pages, and {least.outside} in on
        the other sides.
      </p>
      <div className="margin-sides">
        {SIDES.map(([side, label]) => (
          <NumberField
            key={side}
            id={`margin-${side}`}
            label={label}
            path={`print.margins.${side}`}
            value={value?.[side]}
            placeholder={String(choice.margins[side])}
            min={least[side]}
            max={
              (side === 'top' || side === 'bottom' ? choice.trim.height : choice.trim.width) / 72
            }
            step={0.025}
            unit="in"
            issues={issues}
            onChange={(inches) => set(side, inches)}
          />
        ))}
      </div>
      <FieldErrors id="print.margins" issues={issues.filter((i) => i.path === 'print.margins')} />
      {value && (
        <button type="button" className="small-button" onClick={() => onChange(undefined)}>
          Use this size&apos;s own margins
        </button>
      )}
    </fieldset>
  );
}

const tidy = (value: number) => Number(value.toFixed(3));

/** Two facing pages to scale, so inside and outside are seen and not read about. */
export function PageOutline({ choice, margins }: { choice: PrintChoice; margins?: Margins }) {
  const width = tidy(choice.trim.width / 72);
  const height = tidy(choice.trim.height / 72);
  const m = { ...choice.margins, ...margins };
  const across = tidy(width - m.inside - m.outside);
  const down = tidy(height - m.top - m.bottom);
  const room = across > 0 && down > 0;
  const content = room ? `${across} × ${down} in for content` : 'no room for content';
  return (
    <figure className="page-outline">
      <svg
        viewBox={`-0.1 -0.1 ${2 * width + 0.2} ${height + 0.2}`}
        role="img"
        aria-label={`Facing pages of ${trimLabel(choice.trim)} with ${content}`}
      >
        {[0, width].map((x) => (
          <rect key={x} className="sheet" x={x} y={0} width={width} height={height} />
        ))}
        {room &&
          [m.outside, tidy(width + m.inside)].map((x) => (
            <rect key={x} className="live" x={x} y={m.top} width={across} height={down} />
          ))}
      </svg>
      <figcaption className="small muted">
        {room ? `${across} × ${down} in of each page is for content.` : 'No room for content.'}
      </figcaption>
    </figure>
  );
}
