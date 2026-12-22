import { useEffect, useState } from 'react';
import { request } from './api';
import { counted } from './editor-fields';
import { Status } from './ui';

// What Studio built of a book and what changed in between. Python keeps one record per
// build beside the build folder and words every change; this lists them.

const FEW = 6; // Builds shown before the earlier ones fold away.

type Kind = 'interior' | 'release';
interface RecordedBuild {
  id: string;
  at: string;
  kind: string; // Kind
  /** Of a release: "ready" or "blocked". */
  outcome: string | null;
  pages: number;
  errors: number;
  warnings: number;
  /** Since the build before; null when there is none. */
  changes: string[] | null;
  same_file: boolean;
  /** Another file from the same source and the same programs: a build must repeat. */
  differs: boolean;
  /** From this build to the saved book. */
  since: string[];
  /** Its file is the one on disk. */
  current: boolean;
}
export interface BuildHistory {
  kept: number;
  /** Files on disk that no record describes. */
  unrecorded: string[];
  builds: RecordedBuild[];
}

export function when(stamp: string | null | undefined) {
  if (!stamp) return '';
  const date = new Date(stamp);
  return Number.isNaN(date.getTime()) ? stamp : date.toLocaleString();
}

/**
 * The history, read once `after` is set and again when it changes. It is an extra: when
 * it cannot be read, the page does without it.
 */
export function useBuilds(key: string, after: unknown) {
  const [history, setHistory] = useState<BuildHistory>();
  useEffect(() => {
    if (!after) return;
    const controller = new AbortController();
    request<BuildHistory>(`/api/projects/${encodeURIComponent(key)}/builds`, controller.signal)
      .then((data) => (Array.isArray(data.builds) ? data : undefined))
      .catch(() => undefined)
      .then((data) => !controller.signal.aborted && setHistory(data));
    return () => controller.abort();
  }, [key, after]);
  return history;
}

/** What changed in the saved book since the file on disk was built. */
export function changedSince(history: BuildHistory | undefined, kind: Kind): string[] {
  return history?.builds.find((build) => build.kind === kind && build.current)?.since ?? [];
}

export function Changes({ list }: { list: string[] }) {
  if (!list.length) return null;
  return (
    <ul className="build-changes">
      {list.map((change) => (
        <li key={change}>{change}</li>
      ))}
    </ul>
  );
}

export function BuildHistorySection({ history, only }: { history?: BuildHistory; only?: Kind }) {
  const builds = history?.builds.filter((build) => !only || build.kind === only) ?? [];
  const elsewhere = history?.unrecorded.filter((kind) => !only || kind === only) ?? [];
  if (!history || builds.length + elsewhere.length === 0) return null;
  const list = (some: RecordedBuild[]) => (
    <ol className="build-list">
      {some.map((build) => (
        <Row key={build.id} build={build} />
      ))}
    </ol>
  );
  return (
    <section className="build-history" aria-labelledby="builds-heading">
      <h3 id="builds-heading">{only === 'release' ? 'Release history' : 'Build history'}</h3>
      <p className="small muted">
        {only === 'release'
          ? 'What changed from one release to the next.'
          : `What Studio built of this book and what changed each time. It keeps the last ${history.kept}.`}
      </p>
      {elsewhere.map((kind) => (
        <p key={kind} className="small">
          The {kind} in use was not built in Studio, so this list cannot say what is in it.
        </p>
      ))}
      {list(builds.slice(0, FEW))}
      {builds.length > FEW && (
        <details>
          <summary>{counted(builds.length - FEW, 'earlier build')}</summary>
          {list(builds.slice(FEW))}
        </details>
      )}
    </section>
  );
}

function Row({ build }: { build: RecordedBuild }) {
  const release = build.kind === 'release';
  return (
    <li className="build">
      <div>
        <p>
          <time dateTime={build.at}>{when(build.at)}</time>
        </p>
        <p className="small muted">
          {release ? 'Release' : 'Interior'} · {counted(build.pages, 'page')}
          {build.errors > 0 && ` · ${counted(build.errors, 'quality error')}`}
          {build.warnings > 0 && ` · ${counted(build.warnings, 'warning')}`}
        </p>
        {build.current && <Status tone="pass">In use</Status>}
        {build.outcome === 'blocked' && <Status tone="review">Blocking findings</Status>}
      </div>
      <div>
        {build.differs ? (
          <p className="build-differs">
            The same source gave another file than before. Build it again; if the files keep
            differing, report it as a fault of PuzzlePress.
          </p>
        ) : build.changes === null ? (
          <p className="muted">The first {release ? 'release' : 'build'} in this history.</p>
        ) : build.changes.length ? (
          <Changes list={build.changes} />
        ) : (
          <p className="muted">
            {build.same_file
              ? 'Nothing changed: the same file again.'
              : 'Another file, but no change in the book was found.'}
          </p>
        )}
        {build.since.length > 0 && (
          <details>
            <summary>Since this build: {counted(build.since.length, 'change')}</summary>
            <Changes list={build.since} />
          </details>
        )}
      </div>
    </li>
  );
}
