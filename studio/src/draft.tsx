import { useEffect, useRef, useState } from 'react';
import { ApiError, request } from './api';
import type { Source } from './editor-fields';
import type { Generation, Issue, PlanResult, Project } from './types';
import { placeOf } from './issue-places';

export type DraftAction = 'validate' | 'preview' | 'plan' | 'save' | 'reload';

// One whole-project draft shared by puzzle authoring and book composition, so both
// views use a single revision and the same Python validation/save transaction.
export interface Draft {
  key: string;
  saved: Project;
  draft: Source;
  dirty: boolean;
  busy: boolean;
  issues: Issue[];
  error?: Error;
  message: string;
  preview?: Generation;
  plan?: PlanResult;
  epoch: number;
  /** A new draft, or what to do to the draft as it is when a slow answer arrives. */
  change: (next: Source | ((current: Source) => Source)) => void;
  /** An answer that refused the draft: its problems are listed like those of a validation. */
  refuse: (error: Error) => void;
  /** The place of a problem the author asked to see; the page that has it goes there. */
  shown?: { path: string };
  show: (path: string | undefined) => void;
  run: (action: DraftAction, done?: string) => Promise<void>;
  revert: () => void;
}

const running: Partial<Record<DraftAction, string>> = {
  preview: 'Generating and checking the draft…',
  plan: 'Generating puzzles and planning the book…',
};

export function useDraft(
  project: Project,
  onSaved: (project: Project) => void,
  onDirty: (dirty: boolean) => void,
): Draft {
  const [saved, setSaved] = useState(project);
  const [draft, setDraft] = useState<Source>(() => structuredClone(project.source!));
  const [issues, setIssues] = useState<Issue[]>([]);
  const [error, setError] = useState<Error>();
  const [message, setMessage] = useState('Ready to edit. Source has not changed.');
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<Generation>();
  const [plan, setPlan] = useState<PlanResult>();
  const [epoch, setEpoch] = useState(0);
  const [shown, setShown] = useState<{ path: string }>();
  const version = useRef(0);
  const latest = useRef(draft);
  const active = useRef<AbortController | null>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved.source);
  useEffect(() => {
    onDirty(dirty);
  }, [dirty, onDirty]);
  useEffect(
    () => () => {
      active.current?.abort();
      onDirty(false);
    },
    [onDirty],
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function reset(next: Source, text: string) {
    version.current++;
    latest.current = next;
    setDraft(next);
    setPreview(undefined);
    setPlan(undefined);
    setIssues([]);
    setError(undefined);
    setMessage(text);
  }
  function refuse(err: Error) {
    setError(err);
    setIssues(err instanceof ApiError ? err.issues : []);
    setMessage('The operation did not complete. Your draft is retained.');
  }
  function accept(next: Project, kept: boolean) {
    if (!next.source || !next.revision || !next.validation?.valid)
      throw new ApiError(
        'Studio received an incomplete saved project. Reload to review.',
        'malformed_response',
      );
    setSaved(next);
    if (!kept) {
      reset(structuredClone(next.source), '');
      setEpoch((n) => n + 1);
    }
    onSaved(next);
  }
  async function run(action: DraftAction, done?: string) {
    if (busy) return;
    const controller = new AbortController();
    active.current = controller;
    const current = version.current;
    setBusy(true);
    setError(undefined);
    setIssues([]);
    setMessage(running[action] ?? 'Checking project…');
    try {
      const url = `/api/projects/${encodeURIComponent(project.key)}`;
      const data = await request<Project | Generation | PlanResult>(
        action === 'reload' ? url : `${url}/draft/${action}`,
        controller.signal,
        action === 'reload'
          ? undefined
          : { source: draft, ...(action === 'save' ? { revision: saved.revision } : {}) },
      );
      if (controller.signal.aborted) return;
      if (version.current !== current) {
        // The file was written: the newer draft goes on from it, or it could never be saved.
        if (action === 'save') {
          accept(data as Project, true);
          setMessage('Saved. What you changed since is not saved yet.');
        }
        return;
      }
      if (action === 'preview') {
        const result = data as Generation;
        if (!result.report?.puzzles || !result.solution_cells || !result.verification)
          throw new ApiError(
            'Studio received an incomplete preview. Retry preview.',
            'malformed_response',
          );
        setPreview(result);
        setMessage('Draft preview ready. Source has not changed.');
      } else if (action === 'plan') {
        const result = data as PlanResult;
        if (!result.plan?.pages || !result.plan.statistics || !result.verification)
          throw new ApiError(
            'Studio received an incomplete publication plan. Retry the plan preview.',
            'malformed_response',
          );
        setPlan(result);
        setMessage(done ?? 'Publication plan ready. Source has not changed.');
      } else if (action === 'validate') {
        if (!(data as Project).validation?.valid)
          throw new ApiError(
            'Studio received an incomplete validation result.',
            'malformed_response',
          );
        setMessage('Draft is valid. Python accepted the proposed project.');
      } else {
        accept(data as Project, false);
        setMessage(
          action === 'save' ? 'Saved and reloaded from source.' : 'Saved source reloaded.',
        );
      }
    } catch (err) {
      if (!controller.signal.aborted && version.current === current) {
        refuse(err as Error);
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return {
    key: project.key,
    saved,
    draft,
    dirty,
    busy,
    issues,
    error,
    message,
    preview,
    plan,
    epoch,
    shown,
    show: (path) => setShown(path === undefined ? undefined : { path }),
    change: (next) =>
      reset(
        typeof next === 'function' ? next(latest.current) : next,
        'Draft changed. Validate or preview to check these edits.',
      ),
    refuse,
    run,
    revert: () => {
      if (window.confirm('Discard unsaved edits and return to the source you opened?')) {
        reset(structuredClone(saved.source!), 'Draft reverted to the saved source you opened.');
        setEpoch((n) => n + 1);
      }
    },
  };
}

// Take the author to the field a problem names, once its page shows it. Fields use their path
// as ID and a group of choices lists its problems beside it; for a path with neither, the
// nearest one above it is used.
export function useShownProblem(d: Draft, section: string) {
  useEffect(() => {
    if (!d.shown) return;
    const { path } = d.shown;
    const frame = requestAnimationFrame(() => {
      for (let id = path; id; id = id.slice(0, Math.max(0, id.lastIndexOf('.')))) {
        const element = document.getElementById(id) ?? document.getElementById(`${id}-issues`);
        if (!element || element.closest('[hidden]')) continue;
        for (
          let closed = element.closest<HTMLDetailsElement>('details:not([open])');
          closed;
          closed = element.closest<HTMLDetailsElement>('details:not([open])')
        )
          closed.open = true;
        element.focus();
        break;
      }
      // Taken there once; the author goes on from here.
      if (placeOf(path, d.draft).section === section) d.show(undefined);
    });
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d.shown, section]);
}

function Problems({ d }: { d: Draft }) {
  const base = `/books/${encodeURIComponent(d.key)}`;
  return (
    <ul className="issue-list">
      {d.issues.map((issue, i) => {
        const place = placeOf(issue.path, d.draft);
        return (
          <li key={i}>
            {place.section ? (
              <a href={`${base}/${place.section}`} onClick={() => d.show(issue.path)}>
                {place.label}
              </a>
            ) : (
              <strong>{place.label}</strong>
            )}
            : {issue.message}
          </li>
        );
      })}
    </ul>
  );
}

const RELOAD = ['source_changed', 'save_unconfirmed', 'malformed_response'];

export function DraftToolbar({
  d,
  title,
  preview,
  previewLabel,
  previewDisabled,
  jump,
}: {
  d: Draft;
  title: string;
  preview?: 'preview' | 'plan';
  previewLabel?: string;
  previewDisabled?: boolean;
  jump: { href: string; label: string };
}) {
  const code = d.error instanceof ApiError ? d.error.code : '';
  const problems = `${d.issues.length} thing${d.issues.length === 1 ? '' : 's'} to fix`;
  const alert = useRef<HTMLDivElement>(null);
  // The bar stays in view while the page scrolls; what it reports should too.
  useEffect(() => {
    if (d.error) alert.current?.scrollIntoView?.({ block: 'nearest' });
  }, [d.error]);
  return (
    <>
      <div className="editor-toolbar">
        <div className="toolbar-title">
          <h2>{title}</h2>
          <p className={d.dirty ? 'draft-status' : 'muted'}>
            <span aria-hidden="true" className="status-mark" />
            {d.dirty ? 'Unsaved changes' : 'Saved source'}
          </p>
          <p role="status" aria-live="polite" className="toolbar-message">
            {d.message} {d.issues.length > 0 && <a href="#draft-problems">{problems}</a>}
          </p>
        </div>
        <div className="editor-actions">
          <a className="jump-link" href={jump.href}>
            {jump.label}
          </a>
          <button type="button" disabled={d.busy} onClick={() => void d.run('validate')}>
            Validate draft
          </button>
          {preview && (
            <button
              type="button"
              disabled={d.busy || previewDisabled}
              onClick={() => void d.run(preview)}
            >
              {previewLabel}
            </button>
          )}
          <button type="button" disabled={d.busy || !d.dirty} onClick={d.revert}>
            Revert draft
          </button>
          <button
            type="button"
            className="primary"
            disabled={d.busy || !d.dirty}
            onClick={() => void d.run('save')}
            aria-describedby="yaml-note"
          >
            Save changes
          </button>
        </div>
        <p className="small muted yaml-note" id="yaml-note">
          Save writes normalized YAML. Comments, quoting and original formatting are not preserved.
        </p>
      </div>
      {d.error && (
        <div role="alert" className="notice error" id="draft-problems" tabIndex={-1} ref={alert}>
          <h3>
            {d.issues.length
              ? problems
              : code === 'source_changed'
                ? 'Saved source has changed'
                : 'Could not complete the request'}
          </h3>
          {d.issues.length ? <Problems d={d} /> : <p>{d.error.message}</p>}
          {RELOAD.includes(code) && (
            <button
              type="button"
              disabled={d.busy}
              onClick={() => {
                if (
                  window.confirm(
                    'Reload the latest saved source and discard this draft? Copy any edits you want to keep first.',
                  )
                )
                  void d.run('reload');
              }}
            >
              Reload saved source
            </button>
          )}
        </div>
      )}
    </>
  );
}
