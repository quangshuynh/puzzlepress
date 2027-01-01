import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { test, expect, vi } from 'vitest';
import { App } from './App';
import composed from './fixtures/composition-project.json';
import planData from './fixtures/plan.json';
import legacy from './fixtures/project.json';
import type { PlanResult } from './types';

type Call = { url: string; body: Record<string, unknown> };

function setup(project: object = composed, fail?: string, plan: object = planData) {
  let saved = structuredClone(project) as typeof composed;
  const calls: Call[] = [];
  const error = (status: number, code: string, message: string, issues: object[] = []) =>
    new Response(JSON.stringify({ error: { code, message, issues } }), { status });
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    const path = String(url);
    const body = options?.body ? JSON.parse(String(options.body)) : {};
    calls.push({ url: path, body });
    const source = body.source as typeof composed.source | undefined;
    if (path.endsWith('/validate') && source?.composition?.solutions.title === '')
      return error(422, 'invalid_project', 'Project validation failed.', [
        {
          path: 'composition.solutions.title',
          code: 'text',
          message: 'Expected 1..200 characters.',
        },
      ]);
    if (path.endsWith('/save')) {
      if (fail === 'source_changed') return error(409, fail, 'Source changed. Reload to review.');
      if (fail) return error(503, fail, 'Save failed. The source was not replaced.');
      saved = { ...saved, source: source!, revision: 'sha256-new' };
    }
    if (path.endsWith('/plan')) return new Response(JSON.stringify(plan));
    return new Response(JSON.stringify(saved));
  });
  history.replaceState(null, '', `/books/${(project as { key: string }).key}/book`);
  render(<App />);
  return calls;
}

const composer = () => document.querySelector('.composer') as HTMLElement;
const status = (text: string) =>
  waitFor(() =>
    expect(document.querySelector('.composer [role="status"]')).toHaveTextContent(text),
  );
const planCalls = (calls: Call[]) => calls.filter((c) => c.url.endsWith('/draft/plan'));

test('opens the saved book plan with sections, numbering, blanks and statistics', async () => {
  const calls = setup();
  await status('Publication plan ready. Source has not changed.');
  expect(planCalls(calls)).toHaveLength(1);
  for (const name of ['Front matter', 'Puzzles', 'Solutions', 'Back matter', 'Page numbers'])
    expect(screen.getByRole('heading', { name, level: 3 })).toBeVisible();
  const table = screen.getByRole('table', { name: 'Logical pages in reading order' });
  for (const name of ['Front matter', 'Puzzles', 'Solutions', 'Back matter'])
    expect(within(table).getByRole('rowheader', { name })).toBeVisible();
  expect(within(table).getByText('Intentional blank')).toBeVisible();
  expect(within(table).getByText('section_recto_start')).toBeVisible();
  expect(within(table).getByText(/^\(iv\)/)).toHaveTextContent('(iv) not printed');
  expect(within(table).getByText('Puzzle 1: Along the Shoreline')).toBeVisible();
  expect(within(table).getAllByText(/solution on page 5/, { selector: 'small' })).toHaveLength(2);
  expect(screen.getByText('Plan independently verified')).toBeVisible();
  expect(screen.getByText('logical page 9')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Book', current: 'page' })).toBeVisible();
});

test('a section takes several pages of text, each with a name of its own', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  await user.click(screen.getByRole('button', { name: 'Add text page' }));
  await user.click(screen.getByRole('button', { name: 'Add another text page' }));
  // The second one gets no heading, so that a contents page never lists two alike.
  expect(screen.getByLabelText('Text page 1 heading')).toHaveValue('About');
  expect(screen.getByLabelText('Text page 2 heading')).toHaveValue('');
  await user.type(screen.getByLabelText('Text page 2 heading'), 'Glossary');
  await user.click(screen.getByRole('button', { name: 'Move Text page 2 up' }));
  await user.click(screen.getByRole('button', { name: 'Add another page of instructions' }));
  expect(screen.queryByRole('button', { name: 'Add notes page' })).not.toBeInTheDocument();

  await user.click(screen.getByRole('button', { name: 'Preview plan' }));
  expect(await screen.findByRole('heading', { name: 'Unsaved draft plan' })).toBeVisible();
  const draft = planCalls(calls).at(-1)!.body.source as typeof composed.source;
  expect(draft.composition.back_matter.map((page) => page.title)).toEqual([
    'Notes',
    'Glossary',
    'About',
  ]);
  expect(draft.composition.front_matter.map((page) => page.kind)).toEqual([
    'title_page',
    'copyright_page',
    'instructions',
    'instructions',
  ]);
});

test('edits matter, policies and keyboard order, then previews and saves the draft', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  fireEvent.change(screen.getByLabelText('Copyright notice'), {
    target: { value: 'Copyright 2026 Example Author.' },
  });
  // The title page prints the book details; they are edited in Settings, not here.
  expect(screen.getByRole('link', { name: 'Edit book details in Settings' })).toHaveAttribute(
    'href',
    '/books/composition-demo/settings',
  );
  expect(within(composer()).getByText('Unsaved changes')).toBeVisible();
  expect(screen.getByText(/Your draft changed\. Choose Preview plan/)).toBeVisible();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();

  const up = screen.getByRole('button', { name: 'Move By the Harbour up' });
  up.focus();
  await user.keyboard('{Enter}');
  expect(screen.getByRole('button', { name: 'Move By the Harbour up' })).toHaveFocus();
  await user.keyboard('{Enter}');
  // At the top, Up is disabled; focus stays on the moved puzzle's other control.
  expect(screen.getByRole('button', { name: 'Move By the Harbour down' })).toHaveFocus();
  const order = screen.getByRole('list', { name: 'Puzzle publication order' });
  expect(within(order).getAllByRole('listitem')[0]).toHaveTextContent('By the Harbour');

  await user.selectOptions(screen.getByLabelText('Puzzle section starts on'), 'any');
  await user.click(screen.getByRole('radio', { name: /^Continuous/ }));
  await user.click(screen.getByRole('checkbox', { name: 'Front matter pages' }));
  await user.click(screen.getByRole('button', { name: 'Remove Notes page' }));
  await user.click(screen.getByRole('button', { name: 'Add text page' }));
  expect(screen.getByLabelText('Text page text')).toHaveValue('');

  await user.click(screen.getByRole('button', { name: 'Preview plan' }));
  expect(await screen.findByRole('heading', { name: 'Unsaved draft plan' })).toBeVisible();
  const draft = planCalls(calls).at(-1)!.body.source as typeof composed.source;
  expect(draft.word_search!.puzzles.map((p) => p.id)).toEqual([
    'harbour',
    'shoreline',
    'rockpool',
    'dunes',
  ]);
  expect(draft.book).toEqual(composed.source.book);
  expect(draft.composition).toEqual({
    ...composed.source.composition,
    front_matter: [
      { kind: 'title_page' },
      { kind: 'copyright_page', text: 'Copyright 2026 Example Author.' },
      composed.source.composition.front_matter[2],
    ],
    puzzles: { start: 'any' },
    solutions: composed.source.composition.solutions,
    back_matter: [{ kind: 'about', title: 'About', text: '' }],
    page_numbers: {
      scheme: 'continuous',
      show_front_matter: true,
      show_solutions: true,
      show_back_matter: true,
    },
  });

  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await status('Saved and reloaded from source. Publication plan refreshed.');
  const save = calls.find((c) => c.url.endsWith('/save'))!;
  expect(save.body.revision).toBe(composed.revision);
  expect(save.body.source).toEqual(draft);
  expect(within(composer()).queryByText('Unsaved changes')).not.toBeInTheDocument();
  expect(planCalls(calls)).toHaveLength(3);
});

test('a contents page takes its usual place and the plan shows what it lists', async () => {
  const plan = structuredClone(planData) as unknown as PlanResult;
  plan.plan.pages[2] = {
    ...plan.plan.pages[2],
    kind: 'contents',
    matter: { title: 'In This Book', subtitle: null, author: null, imprint: null, text: null },
    contents: [
      { title: 'Shoreline', page: 5 },
      { title: 'Solutions', page: 9 },
    ],
  };
  const calls = setup(composed, undefined, plan);
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  const table = screen.getByRole('table', { name: 'Logical pages in reading order' });
  const row = within(table).getByText('Contents page: In This Book').closest('td')!;
  expect(row).toHaveTextContent('Shoreline (page 1), Solutions (page 5)');

  await user.click(screen.getByRole('button', { name: 'Add contents page' }));
  expect(screen.getByLabelText('Contents page heading')).toHaveValue('Contents');
  expect(
    screen.getByText(/lists the titled pages, puzzle themes and answers that follow/i),
  ).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Add contents page' })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Preview plan' }));
  await screen.findByRole('heading', { name: 'Unsaved draft plan' });
  const draft = planCalls(calls).at(-1)!.body.source as typeof composed.source;
  expect(draft.composition.front_matter).toEqual([
    ...composed.source.composition.front_matter.slice(0, 2),
    { kind: 'contents', title: 'Contents' },
    ...composed.source.composition.front_matter.slice(2),
  ]);
});

test('running heads start with the usual pair and can be changed or taken away', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  const section = screen.getByRole('region', { name: 'Running heads' });
  const drafted = async () => {
    await user.click(screen.getByRole('button', { name: 'Preview plan' }));
    await screen.findByRole('heading', { name: 'Unsaved draft plan' });
    const source = planCalls(calls).at(-1)!.body.source as typeof composed.source;
    return source.composition as Record<string, unknown>;
  };
  const print = within(section).getByRole('checkbox', { name: 'Print running heads' });
  expect(print).not.toBeChecked();
  expect(within(section).queryByRole('combobox')).not.toBeInTheDocument();

  await user.click(print);
  const left = within(section).getByRole('combobox', { name: 'Left-hand pages name' });
  expect(left).toHaveValue('book_title');
  expect(within(section).getByRole('combobox', { name: 'Right-hand pages name' })).toHaveValue(
    'section',
  );
  // Puzzle pages already print their theme: say where to turn one of the two off.
  expect(section).toHaveTextContent('Puzzle pages also print their theme under the title.');
  expect(within(section).getByRole('link', { name: 'Interior' })).toHaveAttribute(
    'href',
    '/books/composition-demo/interior',
  );
  await user.selectOptions(left, 'section');
  expect((await drafted()).running_heads).toEqual({ left: 'section', right: 'section' });

  await user.click(print);
  await user.click(screen.getByRole('checkbox', { name: 'Front matter pages' }));
  expect(await drafted()).not.toHaveProperty('running_heads');
});

test('the title and copyright pages can count without a printed number', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  const numbered = screen.getByRole('group', { name: 'Print numbers on' });
  const titles = () =>
    within(numbered).queryByRole('checkbox', { name: /^Title and copyright pages/ });
  const drafted = async () => {
    await user.click(screen.getByRole('button', { name: 'Preview plan' }));
    await screen.findByRole('heading', { name: 'Unsaved draft plan' });
    const source = planCalls(calls).at(-1)!.body.source as typeof composed.source;
    return source.composition.page_numbers as Record<string, unknown>;
  };
  // Only a choice once the pages around them print their numbers.
  expect(titles()).not.toBeInTheDocument();
  await user.click(within(numbered).getByRole('checkbox', { name: 'Front matter pages' }));
  expect(titles()).toBeChecked();

  await user.click(titles()!);
  expect(await drafted()).toEqual({
    ...composed.source.composition.page_numbers,
    show_front_matter: true,
    show_title_pages: false,
  });
  await user.click(titles()!);
  expect(titles()).toBeChecked();
  await user.click(within(numbered).getByRole('checkbox', { name: 'Solution pages' }));
  expect(await drafted()).not.toHaveProperty('show_title_pages');
});

test('running heads that never name the theme repeat nothing', async () => {
  const project = structuredClone(composed);
  Object.assign(project.source.composition, {
    running_heads: { left: 'book_title', right: 'book_title' },
  });
  setup(project);
  await status('Publication plan ready. Source has not changed.');
  const section = screen.getByRole('region', { name: 'Running heads' });
  expect(within(section).getByRole('checkbox', { name: 'Print running heads' })).toBeChecked();
  expect(section).not.toHaveTextContent('also print their theme');
});

test('omitting solutions removes solution-only settings from the draft', async () => {
  const calls = setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  await user.click(screen.getByRole('radio', { name: /^Omit solutions/ }));
  expect(screen.queryByText(/solutions on each printed page/)).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  await status('Draft is valid. Python accepted the proposed project.');
  const source = calls.at(-1)!.body.source as typeof composed.source;
  expect(source.composition.solutions).toEqual({ placement: 'omit' });
});

test('Python validation errors attach to composer fields; edits clear them', async () => {
  setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  const heading = screen.getByLabelText('Section heading');
  fireEvent.change(heading, { target: { value: '' } });
  await user.click(screen.getByRole('button', { name: 'Validate draft' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('1 thing to fix');
  expect(heading).toHaveAttribute('aria-invalid', 'true');
  expect(heading).toHaveAccessibleDescription(/Expected 1\.\.200 characters/);
  fireEvent.change(heading, { target: { value: 'Answers' } });
  expect(heading).not.toHaveAttribute('aria-invalid');
});

test.each(['save_failed', 'source_changed'])(
  'retains the composition draft after %s and reverts only on confirmation',
  async (code) => {
    setup(composed, code);
    const user = userEvent.setup();
    await status('Publication plan ready. Source has not changed.');
    fireEvent.change(screen.getByLabelText('Section heading'), { target: { value: 'Keep me' } });
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      code === 'source_changed' ? 'Saved source has changed' : 'Save failed',
    );
    expect(screen.getByLabelText('Section heading')).toHaveValue('Keep me');
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await user.click(screen.getByRole('button', { name: 'Revert draft' }));
    expect(screen.getByLabelText('Section heading')).toHaveValue('Keep me');
    confirm.mockReturnValue(true);
    await user.click(screen.getByRole('button', { name: 'Revert draft' }));
    expect(screen.getByLabelText('Section heading')).toHaveValue('Solutions');
  },
);

test('composition draft is shared with the authoring desk and survives tabs', async () => {
  setup();
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  await user.click(screen.getByRole('button', { name: 'Move In the Rock Pool up' }));
  const projectNav = screen.getByRole('navigation', { name: 'Project' });
  await user.click(within(projectNav).getByRole('link', { name: /^Puzzles/ }));
  expect(screen.getByRole('button', { name: /^1\. In the Rock Pool/ })).toBeVisible();
  expect(screen.getByText('Unsaved changes')).toBeVisible();
  await user.click(within(projectNav).getByRole('link', { name: 'Book' }));
  const order = screen.getByRole('list', { name: 'Puzzle publication order' });
  expect(within(order).getAllByRole('listitem')[0]).toHaveTextContent('In the Rock Pool');
});

test('projects without composition start one explicitly, with no invented legal text', async () => {
  const calls = setup(legacy);
  const user = userEvent.setup();
  await screen.findByRole('heading', { name: 'This project has no book composition yet' });
  expect(screen.getByRole('button', { name: 'Preview plan' })).toBeDisabled();
  expect(planCalls(calls)).toHaveLength(0);
  await user.click(screen.getByRole('button', { name: 'Start book composition' }));
  expect(within(composer()).getByText('Unsaved changes')).toBeVisible();
  expect(screen.queryByLabelText('Copyright notice')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Add copyright page' }));
  expect(screen.getByLabelText('Copyright notice')).toHaveValue('');
  expect(screen.getByLabelText('Copyright notice')).toHaveAccessibleDescription(
    /does not supply legal text/,
  );
  await waitFor(() => expect(planCalls(calls)).toHaveLength(0));
});

test('choosing where puzzles start keeps spreads and theme dividers', async () => {
  const project = structuredClone(composed);
  const authored = {
    start: 'recto',
    layout: 'spread',
    dividers: { start: 'recto', themes: [{ theme: 'The beach', title: 'On the Sand' }] },
  };
  Object.assign(project.source.composition.puzzles, authored);
  const calls = setup(project);
  const user = userEvent.setup();
  await status('Publication plan ready. Source has not changed.');
  await user.selectOptions(screen.getByLabelText('Puzzle section starts on'), 'any');
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/save'))).toBe(true));
  const sent = calls.find((c) => c.url.endsWith('/save'))!.body.source as typeof composed.source;
  expect(sent.composition.puzzles).toEqual({ ...authored, start: 'any' });
});
