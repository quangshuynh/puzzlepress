import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const book = '/books/history-demo';

async function clean(page: Page) {
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
}

test('Studio says what changed between builds, before and after a rebuild', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${book}/print`);
  await expect(page.getByRole('heading', { name: 'No interior has been built.' })).toBeVisible();
  const history = page.getByRole('region', { name: 'Build history' });
  await expect(history).toHaveCount(0);
  await page.getByRole('button', { name: 'Build interior' }).click();
  await expect(history.getByText('The first build in this history.')).toBeVisible();

  // Another grid for the second puzzle, and another heading for the third.
  await page.getByRole('link', { name: 'Puzzles' }).click();
  await page.getByRole('button', { name: /In the Rock Pool/ }).click();
  await page.getByRole('button', { name: 'Try another grid' }).click();
  await page.getByRole('button', { name: 'Use this grid' }).click();
  await page.getByRole('button', { name: /By the Harbour/ }).click();
  await page.getByLabel('Puzzle title', { exact: true }).fill('Harbour Lights');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Saved and reloaded from source.')).toBeVisible();

  await page.getByRole('link', { name: 'Print proof' }).click();
  const notice = page.locator('.stale-banner');
  await expect(notice.getByText('Puzzle 2 has another grid.')).toBeVisible();
  await expect(notice.getByText('Puzzle 3 has another title or theme.')).toBeVisible();
  await clean(page);
  await notice.getByRole('button', { name: 'Rebuild interior' }).click();
  await expect(page.getByText('Interior built and preflight complete.')).toBeVisible();
  await expect(notice).toHaveCount(0);
  const newest = history.getByRole('listitem').first();
  await expect(newest).toContainText('In use');
  await expect(newest).toContainText('Puzzle 2 has another grid.');

  // The same source gives the same file, and Studio says so.
  await page.getByRole('button', { name: 'Rebuild interior' }).click();
  await expect(newest).toContainText('Nothing changed: the same file again.');
  await history.getByText('Since this build: 2 changes').click();
  await clean(page);
  await page.evaluate(() => document.fonts.ready);
  await history.screenshot({ path: '../docs/images/studio/build-history.png' });
  for (const width of [1024, 768, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
  }

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole('link', { name: 'Produce', exact: true }).click();
  await page.getByRole('button', { name: 'Produce', exact: true }).click();
  const releases = page.getByRole('region', { name: 'Release history' });
  await expect(releases.getByText('The first release in this history.')).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByRole('heading', { name: 'Produce', exact: true })).toBeFocused();
  await clean(page);
  expect(errors).toEqual([]);
});
