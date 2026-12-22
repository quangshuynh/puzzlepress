import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { test, expect, vi } from 'vitest';
import { App } from './App';
import type { QualityReport } from './types';
import composed from './fixtures/composition-project.json';
import interior from './fixtures/interior.json';
import missing from './fixtures/interior-missing.json';
import quality from './fixtures/interior-quality.json';
import stale from './fixtures/interior-stale.json';

const REDRAW = 'Draw another grid for this puzzle.';
type Quality = { state: string; report: QualityReport | null };

/** The recorded report of the small demo book, with problems on its puzzle pages. */
function report(): QualityReport {
  const copy = structuredClone(quality.report) as QualityReport;
  const check = (id: string) => copy.checks.find((c) => c.id === id)!;
  Object.assign(check('one_solution'), {
    outcome: 'warning',
    problems: [
      { message: 'CRAB can be found 2 times in puzzle 1.', page: 5, puzzle: 'shoreline' },
      { message: 'KELP can be found 2 times in puzzle 2.', page: 6, puzzle: 'rockpool' },
    ].map((p) => ({ ...p, remedy: REDRAW, severity: 'warning' })),
  });
  Object.assign(check('printed_text'), {
    outcome: 'failed',
    problems: [
      {
        message: '“How to Play” is not printed here.',
        remedy: 'Build the book again.',
        severity: 'error',
        page: 3,
        puzzle: null,
      },
    ],
  });
  const pdf = { ...copy.pdf, sha256: interior.preview.pdf_sha256 };
  return { ...copy, pdf, verdict: 'failed', errors: 1, warnings: 5 };
}

function setup(state: object, checked?: object) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    const path = String(url);
    calls.push({ url: path, body: options?.body ? JSON.parse(String(options.body)) : {} });
    if (path.endsWith('/interior/quality'))
      return checked
        ? new Response(JSON.stringify(checked))
        : new Response(
            JSON.stringify({ error: { code: 'preview_stale', message: 'Reload.', issues: [] } }),
            { status: 409 },
          );
    if (path.endsWith('/interior')) return new Response(JSON.stringify(state));
    return new Response(JSON.stringify(composed));
  });
  history.replaceState(null, '', '/books/composition-demo/print');
  render(<App />);
  return calls;
}
const having = (state: Quality, base: object = interior) => ({ ...base, quality: state });
const section = () => screen.findByRole('region', { name: 'Quality report' });

test('the verdict of the quality report stands beside the preflight results', async () => {
  setup(having({ state: 'current', report: report() }));
  const verdict = await screen.findByLabelText('Preflight status');
  expect(within(verdict).getByRole('link', { name: '1 blocking · 5 warnings' })).toHaveAttribute(
    'href',
    '#print-quality',
  );
});

test('problems come first, errors before warnings, with each instruction once', async () => {
  setup(having({ state: 'current', report: report() }));
  const area = within(await section());
  const titles = area.getAllByRole('heading', { level: 5 }).map((title) => title.textContent);
  expect(titles).toEqual([
    'Printed text',
    'Page count',
    'Finished text',
    'One place for each word',
    'Unwanted words',
  ]);
  expect(area.getAllByText(REDRAW)).toHaveLength(1);
  expect(area.getByText('CRAB can be found 2 times in puzzle 1.')).toBeVisible();
  expect(area.getByText('KELP can be found 2 times in puzzle 2.')).toBeVisible();
  // What was not looked at is said, never counted as passed.
  expect(area.getByText('Not evaluated (1)')).toBeInTheDocument();
  expect(area.getByText('Passed checks (23)')).toBeInTheDocument();
});

test('a problem turns the preview to its page and leads to its puzzle', async () => {
  setup(having({ state: 'current', report: report() }));
  const user = userEvent.setup();
  const area = within(await section());
  // On a phone the preview is above the report: the page shown must come into view.
  const seen: Element[] = [];
  Element.prototype.scrollIntoView = function (this: Element) {
    seen.push(this);
  };
  await user.click(area.getByRole('button', { name: 'Show page 6' }));
  expect(document.querySelector('.print-current')).toHaveTextContent(/^Page 6 ·/);
  expect(seen).toContain(screen.getByLabelText(/Rendered pages/));
  expect(area.getByRole('link', { name: 'Edit puzzle shoreline' })).toHaveAttribute(
    'href',
    '/books/composition-demo/edit?puzzle=shoreline',
  );
  // The page strip marks the pages to look at, too.
  expect(screen.getByRole('button', { name: /^Page 5 .*, 1 warning$/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /^Page 3 .*, 1 blocking$/ })).toBeInTheDocument();
});

test('a report that finds nothing says so in one line', async () => {
  const clean = structuredClone(quality.report) as QualityReport;
  clean.checks = clean.checks.filter((c) => c.outcome === 'passed');
  Object.assign(clean, { verdict: 'passed', complete: true, errors: 0, warnings: 0 });
  setup(having({ state: 'current', report: clean }));
  expect(within(await section()).getByText('No findings')).toBeVisible();
  expect(
    within(screen.getByLabelText('Preflight status')).getByRole('link', { name: 'Passed' }),
  ).toHaveAttribute('href', '#print-quality');
});

test('an interior built before reports existed can be checked', async () => {
  const calls = setup(
    having({ state: 'missing', report: null }),
    having({ state: 'current', report: report() }),
  );
  const user = userEvent.setup();
  const area = within(await section());
  expect(area.getByText(/has not been checked/)).toBeVisible();
  await user.click(area.getByRole('button', { name: 'Check every page' }));
  expect(await screen.findByText('“How to Play” is not printed here.')).toBeVisible();
  const sent = calls.find((c) => c.url.endsWith('/interior/quality'));
  expect(sent?.body).toEqual({ pdf: interior.preview.pdf_sha256 });
});

test('a check that cannot run says why and can be tried again', async () => {
  setup(having({ state: 'missing', report: null }));
  const user = userEvent.setup();
  const button = within(await section()).getByRole('button', { name: 'Check every page' });
  await user.click(button);
  expect(await screen.findByText('Reload.')).toBeVisible();
  await waitFor(() => expect(button).toBeEnabled());
});

test('the report of an outdated interior is marked, and only a new build renews it', async () => {
  setup(having({ state: 'stale', report: report() }, stale));
  const area = within(await section());
  expect(area.getByText(/describes the interior as it was/)).toBeVisible();
  expect(area.queryByRole('button', { name: 'Check every page' })).not.toBeInTheDocument();
});

test('the report can be downloaded as a page to read', async () => {
  setup(having({ state: 'current', report: report() }));
  const link = within(await section()).getByRole('link', { name: 'Download the report' });
  expect(link).toHaveAttribute('href', '/api/projects/composition-demo/interior/quality/page');
  expect(link).toHaveAttribute('download', 'quality-report.md');
});

test('without an interior there is no report to show', async () => {
  setup(having({ state: 'missing', report: null }, missing));
  expect(await screen.findByText('No interior has been built.')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Quality report' })).not.toBeInTheDocument();
});
