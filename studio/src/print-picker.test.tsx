import { useState } from 'react';
import { expect, test, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import choices from './fixtures/print-choices.json';
import { MarginFields, PageOutline, PrintPicker } from './print-picker';
import type { Issue, Margins, PlanFinding, PrintChoice } from './types';

// Real choices, exactly as Python sends them (tests/web/test_creation_api.py keeps them so).
const profiles = choices as PrintChoice[];
const profile = (id: string) => profiles.find((p) => p.id === id)!;

function Picker({
  start = '',
  none,
  coloring = false,
  issues = [],
  findings = [],
  onChange,
}: {
  start?: string;
  none?: string;
  coloring?: boolean;
  issues?: Issue[];
  findings?: PlanFinding[];
  onChange: (id: string) => void;
}) {
  const [value, setValue] = useState(start);
  return (
    <PrintPicker
      path="print.profile"
      profiles={profiles}
      value={value}
      none={none}
      coloring={coloring}
      notes={{ issues, findings }}
      onChange={(id) => {
        setValue(id);
        onChange(id);
      }}
    />
  );
}

test('sizes are listed once each, small to large, whatever the paper', async () => {
  render(<Picker start="paperback-8.5x11" onChange={() => {}} />);
  const sizes = within(screen.getByRole('combobox', { name: 'Page size' }))
    .getAllByRole('option')
    .map((o) => o.textContent);
  expect(sizes).toHaveLength(16);
  expect(sizes[0]).toBe('5 × 8 in');
  expect(sizes.slice(-2)).toEqual(['8.5 × 8.5 in', '8.5 × 11 in']);
});

test('a different size keeps the paper, and a different paper keeps the size', async () => {
  const chosen = vi.fn();
  render(<Picker start="paperback-8.5x11-cream" onChange={chosen} />);
  const user = userEvent.setup();
  await user.selectOptions(screen.getByRole('combobox', { name: 'Page size' }), '6 × 9 in');
  expect(chosen).toHaveBeenLastCalledWith('paperback-6x9-cream');
  expect(screen.getByRole('radio', { name: 'Cream' })).toBeChecked();
  await user.click(screen.getByRole('radio', { name: 'White' }));
  expect(chosen).toHaveBeenLastCalledWith('paperback-6x9');
  expect(screen.getByText(/15.24 × 22.86 cm/)).toHaveTextContent(
    'KDP prints 24 to 828 pages at this size on white paper',
  );
});

test('paper is the author’s choice: a first size waits for it', async () => {
  const chosen = vi.fn();
  render(<Picker none="Decide later" onChange={chosen} />);
  const user = userEvent.setup();
  const size = screen.getByRole('combobox', { name: 'Page size' });
  expect(screen.queryByRole('radio')).toBeNull();
  await user.selectOptions(size, '7 × 10 in');
  // Nothing is chosen for the author, and nothing half-chosen is passed on.
  expect(chosen).not.toHaveBeenCalled();
  expect(size).toHaveDisplayValue('7 × 10 in');
  for (const paper of screen.getAllByRole('radio')) {
    expect(paper).not.toBeChecked();
    expect(paper).toBeRequired();
  }
  expect(screen.getByRole('status')).toHaveTextContent('Choose the paper to use this size.');
  await user.click(screen.getByRole('radio', { name: 'Cream' }));
  expect(chosen).toHaveBeenLastCalledWith('paperback-7x10-cream');
  expect(screen.getByRole('status')).toBeEmptyDOMElement();
  await user.selectOptions(size, 'Decide later');
  expect(chosen).toHaveBeenLastCalledWith('');
  expect(screen.queryByRole('radio')).toBeNull();
});

test('full bleed is offered to coloring books and follows size and paper', async () => {
  const chosen = vi.fn();
  const { unmount } = render(<Picker start="paperback-8.5x11" onChange={chosen} />);
  expect(screen.queryByRole('checkbox', { name: /Full bleed/ })).toBeNull();
  unmount();
  render(<Picker start="paperback-8.5x11" coloring onChange={chosen} />);
  const user = userEvent.setup();
  const bleed = screen.getByRole('checkbox', { name: /Full bleed/ });
  await user.click(bleed);
  expect(chosen).toHaveBeenLastCalledWith('paperback-8.5x11-bleed');
  await user.click(screen.getByRole('radio', { name: 'Cream' }));
  expect(chosen).toHaveBeenLastCalledWith('paperback-8.5x11-cream-bleed');
  await user.selectOptions(screen.getByRole('combobox', { name: 'Page size' }), '8 × 10 in');
  expect(chosen).toHaveBeenLastCalledWith('paperback-8x10-cream-bleed');
  await user.click(bleed);
  expect(chosen).toHaveBeenLastCalledWith('paperback-8x10-cream');
});

test('a profile Studio does not know keeps its name and Python’s message', () => {
  const issue = {
    path: 'print.profile',
    code: 'unsupported_profile',
    message: 'Use one of these.',
  };
  render(<Picker start="paperback-9x9" issues={[issue]} onChange={() => {}} />);
  const size = screen.getByRole('combobox', { name: 'Page size' });
  expect(size).toHaveDisplayValue('paperback-9x9');
  expect(size).toHaveAttribute('aria-invalid', 'true');
  expect(size).toHaveAccessibleDescription(/Use one of these/);
});

test('what planning finds about the choice is said beside it', () => {
  const finding = {
    code: 'print_profile_undecided',
    gate: 'plan',
    severity: 'warning',
    path: 'print.profile',
    message: 'The page size and paper are undecided.',
    action: 'Choose them.',
  } as unknown as PlanFinding;
  render(<Picker none="Not chosen yet" findings={[finding]} onChange={() => {}} />);
  expect(screen.getByRole('combobox', { name: 'Page size' })).toHaveAccessibleDescription(
    /undecided. Choose them/,
  );
});

function MarginEditor({
  onChange,
  issues = [],
}: {
  onChange: (m?: Margins) => void;
  issues?: Issue[];
}) {
  const [value, setValue] = useState<Margins>();
  return (
    <MarginFields
      choice={profile('paperback-6x9')}
      value={value}
      issues={issues}
      onChange={(margins) => {
        setValue(margins);
        onChange(margins);
      }}
    />
  );
}

test('margins start as the size’s own and keep only what the author sets', async () => {
  const changed = vi.fn();
  render(<MarginEditor onChange={changed} />);
  const user = userEvent.setup();
  const group = screen.getByRole('group', { name: 'Page margins' });
  const inside = within(group).getByRole('spinbutton', { name: 'Inside' });
  expect(inside).toHaveValue(null);
  expect(inside).toHaveAttribute('placeholder', '0.75');
  expect(within(group).getByRole('spinbutton', { name: 'Top' })).toHaveAttribute(
    'placeholder',
    '0.5',
  );
  expect(within(group).queryByRole('button')).toBeNull();
  await user.type(inside, '1');
  expect(changed).toHaveBeenLastCalledWith({ inside: 1 });
  await user.type(within(group).getByRole('spinbutton', { name: 'Bottom' }), '0.75');
  expect(changed).toHaveBeenLastCalledWith({ inside: 1, bottom: 0.75 });
  // An emptied side goes back to the size's own; the last one removes the setting.
  await user.clear(inside);
  expect(changed).toHaveBeenLastCalledWith({ bottom: 0.75 });
  await user.click(within(group).getByRole('button', { name: "Use this size's own margins" }));
  expect(changed).toHaveBeenLastCalledWith(undefined);
  expect(within(group).getByText(/KDP needs at least 0.375 in inside/)).toHaveTextContent(
    '0.25 in on the other sides',
  );
});

test('a refused margin says so beside its field', () => {
  const issue = {
    path: 'print.margins.outside',
    code: 'margin_too_small',
    message: 'The outside margin is 0.2 in. KDP needs at least 0.25 in.',
  };
  const whole = { path: 'print.margins', code: 'live_area_too_small', message: 'No room left.' };
  render(<MarginEditor issues={[issue, whole]} onChange={() => {}} />);
  expect(screen.getByRole('spinbutton', { name: 'Outside' })).toHaveAccessibleDescription(
    issue.message,
  );
  // What concerns all sides is said once, under the group.
  expect(screen.getAllByText('No room left.')).toHaveLength(1);
  expect(screen.getAllByText(issue.message)).toHaveLength(1);
});

test('the outline shows facing pages with the inside margin at the binding', () => {
  const { container } = render(
    <PageOutline choice={profile('paperback-6x9')} margins={{ inside: 1, top: 0.75 }} />,
  );
  expect(
    screen.getByRole('img', { name: /Facing pages of 6 × 9 in with 4.5 × 7.75 in for content/ }),
  ).toBeVisible();
  const [left, right] = [...container.querySelectorAll('.live')].map((r) => ({
    x: Number(r.getAttribute('x')),
    y: Number(r.getAttribute('y')),
    width: Number(r.getAttribute('width')),
  }));
  expect(left).toEqual({ x: 0.5, y: 0.75, width: 4.5 });
  expect(right).toEqual({ x: 7, y: 0.75, width: 4.5 }); // 6 in of left page, then 1 in inside.
});

test('margins that leave no room draw no content area', () => {
  const { container } = render(
    <PageOutline choice={profile('paperback-5x8')} margins={{ inside: 3, outside: 2 }} />,
  );
  expect(container.querySelectorAll('.live')).toHaveLength(0);
  expect(screen.getByRole('img', { name: /no room for content/ })).toBeVisible();
});
