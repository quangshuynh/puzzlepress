import { Fragment, type ReactNode } from 'react';
import { round } from './cover-model';
import type { Issue, Project } from './types';

export type Source = NonNullable<Project['source']>;
export type Content = NonNullable<Source['word_search']>;

/** "1 puzzle", "2 puzzles". */
export const counted = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`;

export function matchIssues(issues: Issue[], path: string) {
  return issues.filter((i) => i.path === path || i.path.startsWith(path + '.'));
}

export function FieldErrors({ id, issues }: { id: string; issues: Issue[] }) {
  return issues.length > 0 ? (
    <ul className="field-errors issue-list" id={`${id}-issues`} tabIndex={-1}>
      {issues.map((issue, i) => (
        <li key={i}>{issue.message}</li>
      ))}
    </ul>
  ) : null;
}

export function Field({
  label,
  path,
  value,
  issues,
  onChange,
  type = 'text',
  id = path,
  multiline = false,
  hint,
}: {
  label: string;
  path: string;
  value: string | number;
  issues: Issue[];
  onChange: (value: string) => void;
  type?: string;
  id?: string;
  multiline?: boolean;
  hint?: string;
}) {
  const matching = matchIssues(issues, path);
  const described = [hint ? `${id}-hint` : '', matching.length ? `${id}-issues` : '']
    .filter(Boolean)
    .join(' ');
  const props = {
    id,
    value: typeof value === 'number' && Number.isNaN(value) ? '' : value,
    'aria-invalid': matching.length ? true : undefined,
    'aria-describedby': described || undefined,
  };
  return (
    <div className="editor-field">
      <label htmlFor={id}>{label}</label>
      {multiline ? (
        <textarea {...props} rows={4} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <input {...props} type={type} onChange={(e) => onChange(e.target.value)} />
      )}
      {hint && (
        <p className="small muted field-hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      <FieldErrors id={id} issues={matching} />
    </div>
  );
}

export function SelectField({
  label,
  path,
  value,
  options,
  issues,
  onChange,
}: {
  label: string;
  path: string;
  value: string;
  options: [string, string][];
  issues: Issue[];
  onChange: (value: string) => void;
}) {
  const matching = matchIssues(issues, path);
  return (
    <div className="editor-field">
      <label htmlFor={path}>{label}</label>
      <select
        id={path}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={matching.length ? true : undefined}
        aria-describedby={matching.length ? `${path}-issues` : undefined}
      >
        {!options.some(([v]) => v === value) && <option value={value}>{value}</option>}
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
      <FieldErrors id={path} issues={matching} />
    </div>
  );
}

/** A measure in its own unit; an emptied field is undefined, so the default applies. */
export function NumberField({
  id,
  label,
  value,
  placeholder,
  min,
  max,
  step,
  unit,
  onChange,
  issues,
  path,
}: {
  id: string;
  label: string;
  value: number | undefined;
  placeholder?: string;
  min: number;
  max: number;
  step: number;
  unit?: string;
  onChange: (value: number | undefined) => void;
  issues: Issue[];
  path: string;
}) {
  const matching = matchIssues(issues, path);
  return (
    <div className="editor-field number-field">
      <label htmlFor={id}>{label}</label>
      <div>
        <input
          id={id}
          type="number"
          inputMode="decimal"
          min={min}
          max={max}
          step={step}
          value={value ?? ''}
          placeholder={placeholder}
          aria-invalid={matching.length ? true : undefined}
          aria-describedby={matching.length ? `${path}-issues` : undefined}
          onChange={(event) => {
            const text = event.target.value;
            onChange(text === '' ? undefined : Number(text));
          }}
        />
        {unit && <span className="unit">{unit}</span>}
      </div>
      <FieldErrors id={path} issues={matching} />
    </div>
  );
}

export function Check({
  label,
  hint,
  path,
  checked,
  issues,
  onChange,
}: {
  label: ReactNode;
  hint?: string;
  path: string;
  checked: boolean;
  issues: Issue[];
  onChange: (checked: boolean) => void;
}) {
  const matching = matchIssues(issues, path);
  return (
    <>
      <label className="check">
        <input
          type="checkbox"
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          aria-invalid={matching.length ? true : undefined}
          aria-describedby={matching.length ? `${path}-issues` : undefined}
        />
        <span>
          {label}
          {hint && <small>{hint}</small>}
        </span>
      </label>
      <FieldErrors id={path} issues={matching} />
    </>
  );
}

export interface PageNumbers {
  scheme: string;
  show_front_matter: boolean;
  /** Absent: like the rest of the front matter. */
  show_title_pages?: boolean;
  show_back_matter: boolean;
}

/** Which pages print their number. Python decides what the numbers are. */
export function NumberedPages<T extends PageNumbers>({
  legend,
  note,
  value,
  choices,
  path,
  issues,
  onChange,
}: {
  legend: string;
  note: string;
  value: T;
  choices: [keyof T & string, string][];
  path: string;
  issues: Issue[];
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="choice-group">
      <legend>{legend}</legend>
      {choices.map(([key, label]) => (
        <Fragment key={key}>
          <Check
            label={label}
            path={`${path}.${key}`}
            checked={value[key] === true}
            issues={issues}
            onChange={(on) => onChange({ ...value, [key]: on })}
          />
          {key === 'show_front_matter' && value.show_front_matter && (
            <div className="nested-choice">
              <Check
                label="Title and copyright pages too"
                hint="Most printed books count these pages but print no number on them."
                path={`${path}.show_title_pages`}
                checked={value.show_title_pages !== false}
                issues={issues}
                onChange={(on) => onChange({ ...value, show_title_pages: on ? undefined : false })}
              />
            </div>
          )}
        </Fragment>
      ))}
      <p className="small muted">{note}</p>
    </fieldset>
  );
}

export function Slider({
  id,
  label,
  value,
  min,
  max,
  step,
  display,
  onChange,
  issues,
  path,
}: {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  display: string;
  onChange: (value: number) => void;
  issues: Issue[];
  path: string;
}) {
  const matching = matchIssues(issues, path);
  return (
    <div className="editor-field cover-slider">
      <div className="cover-slider-label">
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id} aria-hidden="true">
          {display}
        </output>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={display}
        aria-invalid={matching.length ? true : undefined}
        aria-describedby={matching.length ? `${path}-issues` : undefined}
        onChange={(e) => onChange(round(Number(e.target.value)))}
      />
      <FieldErrors id={path} issues={matching} />
    </div>
  );
}

export function move<T>(items: T[], index: number, direction: number): T[] {
  const copy = [...items];
  const next = index + direction;
  if (next < 0 || next >= copy.length) return copy;
  [copy[index], copy[next]] = [copy[next], copy[index]];
  return copy;
}
