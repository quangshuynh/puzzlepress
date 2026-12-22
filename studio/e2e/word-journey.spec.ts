import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// The whole word-search journey without YAML: create, words, puzzles, themes and levels,
// save, build, and the quality report of the finished pages.
const shot = (name: string) => `../docs/images/studio/${name}.png`;
const HERBS = `Basil Borage Chervil Chives Dill Fennel Hyssop Lovage Marjoram Mint Oregano Parsley
  Rosemary Sage Savory Sorrel Tansy Tarragon Thyme Verbena`;
const ROOTS = `Beetroot Carrot Celeriac Daikon Ginger Horseradish Jicama Kohlrabi Mooli Parsnip
  Potato Radish Rutabaga Salsify Shallot Skirret Swede Taro Turnip Yam`;
const lines = (words: string) => words.trim().split(/\s+/).join('\n');

test.use({ actionTimeout: 60000 });

async function nameIt(page: Page, label: string, name: string) {
  await page.getByLabel(label, { exact: true }).fill(name);
  await page.getByLabel(label, { exact: true }).press('Enter');
}

async function bank(page: Page, name: string, words: string) {
  await page.getByRole('button', { name: 'New bank' }).click();
  await expect(page.getByLabel('Bank name')).toBeFocused();
  await nameIt(page, 'Bank name', name);
  const several = page.getByLabel('Words, one per line');
  if (!(await several.isVisible())) await page.getByText('Add several words').click();
  await several.fill(lines(words));
  await page.getByRole('button', { name: 'Add these words' }).click();
  await expect(page.getByText('Added 20 words.')).toBeVisible();
}

test('a word-search book from New book to a checked proof, without YAML', async ({ page }) => {
  test.setTimeout(300000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/create');
  await page.getByRole('radio', { name: /Word Search/ }).check();
  await page.getByRole('textbox', { name: 'Book title' }).fill('Kitchen Garden Words');
  await page.getByRole('textbox', { name: 'Author or pen name (optional)' }).fill('A. Gardener');
  await page.getByRole('button', { name: 'Create book' }).click();
  await expect(page).toHaveURL(/\/books\/kitchen-garden-words\/edit$/);

  // The words of two themes, pasted at once. The starter bank goes when nothing uses it.
  await expect(page.getByLabel('Puzzle title')).toBeVisible();
  await bank(page, 'roots', ROOTS);
  await bank(page, 'herbs', HERBS);
  await page.getByLabel('Word bank', { exact: true }).selectOption('herbs');
  await page.getByRole('button', { name: 'Remove 4 words that herbs does not have' }).click();
  await page.getByLabel('Edit bank').selectOption('starter-words');
  page.once('dialog', (dialog) => void dialog.accept());
  await page.getByRole('button', { name: 'Remove bank' }).click();

  // The level: a name of its own and a grid the words fit.
  await page.getByText(/^Profile settings/).click();
  await nameIt(page, 'Profile name', 'gentle');
  await page.getByLabel('Grid width').fill('13');
  await page.getByLabel('Grid height').fill('13');
  await page.getByRole('checkbox', { name: 'down right' }).check();

  // The first puzzle, filled with words no puzzle uses yet.
  await page.getByLabel('Puzzle title').fill('In the Herb Bed');
  await page.getByLabel('Puzzle ID').fill('herb-bed');
  await page.getByLabel('Theme', { exact: true }).fill('Herbs');
  await page.getByRole('button', { name: 'Add 12 unused words from herbs' }).click();

  // The next puzzles continue its theme, bank and level.
  const add = async (title: string, id: string) => {
    await page.getByRole('button', { name: 'Add puzzle' }).click();
    await page.getByLabel('Puzzle title').fill(title);
    await page.getByLabel('Puzzle ID').fill(id);
  };
  await add('On the Windowsill', 'windowsill');
  await page.getByRole('button', { name: 'Add 8 unused words from herbs' }).click();
  await add('Under the Soil', 'under-the-soil');
  await page.getByLabel('Theme', { exact: true }).fill('Roots');
  await page.getByLabel('Word bank', { exact: true }).selectOption('roots');
  await page.getByText('Choose words from roots').click();
  for (const word of ['Beetroot', 'Carrot', 'Parsnip', 'Radish', 'Turnip'])
    await page.getByRole('checkbox', { name: word, exact: true }).check();
  await page.locator('.word-picker').evaluate((picker) => {
    window.scrollTo(0, picker.getBoundingClientRect().top + window.scrollY - 420);
  });
  await page.screenshot({ path: shot('word-picker') });
  // The harder level starts as a copy of this one.
  await page.getByRole('button', { name: 'New profile from this one' }).click();
  await expect(page.getByLabel('Profile name')).toBeFocused();
  await nameIt(page, 'Profile name', 'varied');
  await page.getByRole('checkbox', { name: 'up right' }).check();

  // Themes and levels at a glance; a number lists its puzzles, and themes change places.
  await page.getByText('Themes and levels · 2 themes, 2 levels').click();
  const mix = page.getByRole('table', { name: 'Puzzles by theme and level' });
  await mix.getByRole('button', { name: 'List 2 gentle puzzles of Herbs' }).click();
  const list = page.getByRole('list', { name: 'Puzzle definitions' });
  await expect(list.getByRole('button')).toHaveCount(2);
  await mix.getByRole('button', { name: 'List 3 puzzles', exact: true }).click();
  await mix.getByRole('button', { name: 'Move Roots up' }).click();
  await expect(list.getByRole('button').first()).toContainText('Under the Soil');
  await page.locator('.book-fields').scrollIntoViewIfNeeded();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: shot('themes-and-levels') });
  for (const width of [1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
  }
  await page.setViewportSize({ width: 1440, height: 1000 });

  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Saved and reloaded from source.').first()).toBeVisible();

  // The finished pages: nothing blocks, and the report says what is left for the author.
  await page.goto('/books/kitchen-garden-words/print');
  await page.getByRole('button', { name: 'Build interior' }).click();
  const report = page.getByRole('region', { name: 'Quality report' });
  await expect(report.getByText(/^Warnings \(\d+\)$/)).toBeVisible({ timeout: 120000 });
  await expect(report.getByText(/^Blocking/)).toHaveCount(0);
  await expect(report.getByRole('heading', { level: 5 })).toHaveText([
    'Page count',
    'Unwanted words',
  ]);
});
