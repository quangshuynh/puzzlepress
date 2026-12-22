import { useState } from 'react';
import { ApiError, request } from './api';
import type { InteriorStatus, QualityCheck, QualityProblem, QualityReport } from './types';
import { Status } from './ui';

// What an independent reading of the finished PDF found: Python's quality report, saved
// beside the interior. This groups its problems and leads to the pages; it judges nothing.

const FEW = 6; // Problems of one kind shown before the rest fold away.

export const counts = (errors: number, warnings: number) =>
  `${errors} blocking · ${warnings} ${warnings === 1 ? 'warning' : 'warnings'}`;

/** How many problems the report names on each page of the PDF shown. */
export function pageProblems(status: InteriorStatus) {
  const pages = new Map<number, { error: number; warning: number }>();
  const report = status.quality?.report;
  if (!report || report.pdf.sha256 !== status.preview?.pdf_sha256) return pages;
  for (const problem of report.checks.flatMap((check) => check.problems)) {
    if (problem.page === null) continue;
    const page = pages.get(problem.page) ?? { error: 0, warning: 0 };
    page[problem.severity] += 1;
    pages.set(problem.page, page);
  }
  return pages;
}

export function QualityVerdict({ quality }: { quality: NonNullable<InteriorStatus['quality']> }) {
  const { state, report } = quality;
  return (
    <div>
      <dt>Quality report</dt>
      <dd>
        <a href="#print-quality">
          {!report
            ? 'Not checked yet'
            : state === 'stale'
              ? 'Out of date'
              : report.verdict === 'passed'
                ? 'Passed'
                : counts(report.errors, report.warnings)}
        </a>
      </dd>
    </div>
  );
}

interface Group {
  check: QualityCheck;
  remedy: string;
  problems: QualityProblem[];
}

/** Problems of one severity, those with the same check and the same advice together. */
function grouped(report: QualityReport, severity: QualityProblem['severity']): Group[] {
  const groups: Group[] = [];
  for (const check of report.checks)
    for (const problem of check.problems) {
      if (problem.severity !== severity) continue;
      const same = groups.find((g) => g.check === check && g.remedy === problem.remedy);
      if (same) same.problems.push(problem);
      else groups.push({ check, remedy: problem.remedy, problems: [problem] });
    }
  return groups;
}

export function QualitySection({
  status,
  onPage,
  onChecked,
}: {
  status: InteriorStatus;
  onPage?: (page: number) => void;
  onChecked: (status: InteriorStatus) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState('');
  if (!status.quality) return null;
  const { state, report } = status.quality;
  const base = `/api/projects/${encodeURIComponent(status.key)}/interior/quality`;
  const pdf = status.preview?.pdf_sha256;
  const check = async () => {
    setBusy(true);
    setFailed('');
    try {
      onChecked(await request<InteriorStatus>(base, new AbortController().signal, { pdf }));
    } catch (error) {
      setFailed(error instanceof ApiError ? error.message : 'The pages could not be checked.');
    } finally {
      setBusy(false);
    }
  };
  const list = (outcome: QualityCheck['outcome']) =>
    report?.checks.filter((c) => c.outcome === outcome) ?? [];
  return (
    <section
      className="print-findings"
      id="print-quality"
      tabIndex={-1}
      aria-labelledby="quality-heading"
    >
      <h3 id="quality-heading">Quality report</h3>
      <p className="small muted">
        A second program opens the finished PDF, reads every page and compares it with the
        book&apos;s source.
      </p>
      {state === 'missing' && <p>This interior has not been checked that way yet.</p>}
      {state === 'stale' && (
        <p className="print-state">
          This report describes the interior as it was before the last change.
          {status.state !== 'current' && ' Rebuild the interior to check it again.'}
        </p>
      )}
      {state !== 'current' && status.state === 'current' && pdf && (
        <button type="button" disabled={busy} onClick={() => void check()}>
          Check every page
        </button>
      )}
      <p role="status" className="small">
        {busy ? 'Reading every page…' : failed}
      </p>
      {report && (
        <>
          {report.errors + report.warnings === 0 && (
            <p>
              <Status tone="pass">No findings</Status> Every check of the finished pages passed or
              does not apply.
            </p>
          )}
          {(
            [
              ['Blocking', 'error', report.errors],
              ['Warnings', 'warning', report.warnings],
            ] as const
          ).map(
            ([heading, severity, total]) =>
              total > 0 && (
                <div key={severity}>
                  <h4>
                    {heading} ({total})
                  </h4>
                  <ul className="finding-list">
                    {grouped(report, severity).map((group) => (
                      <Problem
                        key={`${group.check.id} ${group.remedy}`}
                        group={group}
                        editor={`/books/${encodeURIComponent(status.key)}/edit`}
                        onPage={onPage}
                      />
                    ))}
                  </ul>
                </div>
              ),
          )}
          <CheckList title="Passed checks" checks={list('passed')} />
          <CheckList title="Not applicable" checks={list('not_applicable')} />
          <CheckList title="Not evaluated" checks={list('not_evaluated')} />
          <p className="small">
            <a href={`${base}/page`} download="quality-report.md">
              Download the report
            </a>
          </p>
        </>
      )}
    </section>
  );
}

function Problem({
  group,
  editor,
  onPage,
}: {
  group: Group;
  editor: string;
  onPage?: (page: number) => void;
}) {
  const { check, problems, remedy } = group;
  const lines = (some: QualityProblem[]) => (
    <ul className="quality-problems">
      {some.map((problem, index) => (
        <li key={index}>
          <p>{problem.message}</p>
          {(problem.page !== null || problem.puzzle) && (
            <p className="quality-places">
              {problem.page !== null && onPage && (
                <button type="button" onClick={() => onPage(problem.page!)}>
                  Show page {problem.page}
                </button>
              )}
              {problem.puzzle && (
                <a href={`${editor}?puzzle=${encodeURIComponent(problem.puzzle)}`}>
                  Edit puzzle<span className="sr-only"> {problem.puzzle}</span>
                </a>
              )}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
  return (
    <li>
      <h5>{check.title}</h5>
      {lines(problems.slice(0, FEW))}
      {problems.length > FEW && (
        <details className="quality-more">
          <summary>{problems.length - FEW} more</summary>
          {lines(problems.slice(FEW))}
        </details>
      )}
      {check.omitted > 0 && (
        <p className="small muted">And {check.omitted} more of the same kind.</p>
      )}
      <p className="quality-remedy">{remedy}</p>
    </li>
  );
}

function CheckList({ title, checks }: { title: string; checks: QualityCheck[] }) {
  if (!checks.length) return null;
  return (
    <details className="details rule-list">
      <summary>
        {title} ({checks.length})
      </summary>
      <ul>
        {checks.map((check) => (
          <li key={check.id}>
            <strong>{check.title}</strong>
            <p>{check.summary}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}
