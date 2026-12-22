import { test, expect, type Locator } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const api = '/api/projects/redraw-demo';

test('a puzzle is redrawn on request, and its approval covers only the grid that was seen', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/books/redraw-demo/edit');
  await page.getByRole('button', { name: 'Mark reviewed' }).click();
  await expect(page.getByText('1 of 2 reviewed')).toBeVisible();
  await expect(page.getByText(/Recorded “reviewed” for the saved content/)).toBeVisible();

  await page.getByRole('button', { name: 'Try another grid' }).click();
  const compare = page.getByRole('region', { name: 'Compare grids for In the Flower Bed' });
  await expect(compare.getByRole('table')).toHaveCount(2);
  const letters = async (grid: Locator) => (await grid.locator('td').allInnerTexts()).join('');
  const current = await letters(compare.getByRole('table').first());
  const fresh = await letters(compare.getByRole('table').last());
  expect(fresh).not.toBe(current);
  await compare.getByRole('button', { name: 'Show words' }).click();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: '../docs/images/studio/redraw.png' });
  for (const width of [1100, 768, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await compare.getByRole('button', { name: 'Use this grid' }).click();
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Saved and reloaded from source.')).toBeVisible();
  let saved = (await (await request.get(api)).json()).source.word_search.puzzles;
  expect(saved.map((p: { variant?: number }) => p.variant)).toEqual([1, undefined]);
  // The approval was for the old grid.
  await expect(page.getByText(/The grid was drawn anew after your last judgment/)).toBeVisible();
  // What was compared is what the book now prints.
  await page.getByRole('button', { name: 'Preview draft' }).click();
  const printed = page.locator('#draft-preview').getByRole('table');
  await expect(printed).toBeVisible();
  expect(await letters(printed)).toBe(fresh);

  await page.getByRole('button', { name: 'Mark reviewed' }).click();
  await expect(page.getByText('1 of 2 reviewed')).toBeVisible();
  await page.getByText('Grids for the whole book').click();
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Redraw puzzles not yet reviewed' }).click();
  await expect(
    page.getByText(/Drew new grids for 1 puzzle; 1 reviewed puzzle kept its grid/),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Saved and reloaded from source.')).toBeVisible();
  saved = (await (await request.get(api)).json()).source.word_search.puzzles;
  expect(saved.map((p: { variant?: number }) => p.variant)).toEqual([1, 1]);
  await expect(page.getByText('1 of 2 reviewed')).toBeVisible();
  expect(errors).toEqual([]);
});

test('the puzzle list never covers the preview below the fields', async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 700 });
  await page.goto('/books/production-book/edit');
  await expect(page.getByLabel('Puzzle title', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Jump to preview' }).click();
  const onTop = await page.evaluate(() => {
    const preview = document.getElementById('draft-preview')!;
    const box = preview.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + 30, Math.min(box.bottom, innerHeight) - 20);
    return preview.contains(hit);
  });
  expect(onTop).toBe(true);
});
