/**
 * Two pages on one project's notebook, in a real browser against a real server
 * (docs/design-notebook.md §4.5.1, 8 Dec 2026). The page that is only reading
 * catches up as soon as the editing page saves, because the editor announces
 * each write on the project's BroadcastChannel; before, it waited for its next
 * 3-second check. Each line must reach the reader within a second of the save
 * landing: by the check alone that happens about one time in three, so two
 * lines in a row would pass by chance about one run in nine.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const tag = `${Date.now().toString(36)}w`;

async function openEditing(page: Page): Promise<void> {
  await page.goto('/report/notebook/');
  const editHere = page.getByRole('button', { name: 'Edit Here' });
  const doc = page.locator('.bn-nb-doc[contenteditable="true"]');
  await expect(doc.or(editHere)).toBeVisible({ timeout: 15_000 });
  if (await editHere.isVisible()) await editHere.click();
  await expect(doc).toBeVisible({ timeout: 15_000 });
}

const lines = async (page: Page) =>
  (await page.locator('.bn-nb-doc > p').allInnerTexts()).filter((l) => l.endsWith(tag));

const saved = (page: Page) =>
  page.waitForResponse((r) => r.request().method() === 'PUT' && /\/notebook$/.test(new URL(r.url()).pathname) && r.ok());

test('a page that is only reading catches up as soon as the other page saves', async ({ context }) => {
  const writer = await context.newPage();
  await openEditing(writer);
  const reader = await context.newPage();
  await reader.goto('/report/notebook/');
  // The second page opens read-only: the writer holds the notebook.
  await expect(reader.getByRole('button', { name: 'Edit Here' })).toBeVisible({ timeout: 15_000 });

  await writer.bringToFront();
  await writer.locator('.bn-nb-doc > :first-child').click();
  await writer.keyboard.press('End');
  try {
    for (const word of ['One', 'Two']) {
      const line = `${word} ${tag}`;
      const landed = saved(writer);
      await writer.keyboard.press('Enter');
      await writer.keyboard.type(line);
      await landed;
      await expect(reader.locator('.bn-nb-doc > p', { hasText: line })).toBeVisible({ timeout: 1_000 });
    }
    expect(await lines(reader)).toEqual([`One ${tag}`, `Two ${tag}`]);
  } finally {
    try {
      await writer.bringToFront();
      let left = await lines(writer);
      while (left.length) {
        const first = writer.locator('.bn-nb-doc > p', { hasText: new RegExp(`${tag}$`) }).first();
        await first.click({ clickCount: 3 });
        await writer.keyboard.press('Backspace');
        await writer.keyboard.press('Backspace');
        const now = await lines(writer);
        if (now.length >= left.length) break;
        left = now;
      }
      await expect(writer.getByText('Saved')).toBeVisible({ timeout: 10_000 });
    } catch (e) {
      console.warn('notebook-two-windows: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});

test('a page that is only reading shows the other page\'s typing before it is saved', async ({ context }) => {
  const writer = await context.newPage();
  await openEditing(writer);
  const reader = await context.newPage();
  await reader.goto('/report/notebook/');
  await expect(reader.getByRole('button', { name: 'Edit Here' })).toBeVisible({ timeout: 15_000 });

  // Hold the writer's saves for 4 s: anything the reader shows before then came
  // over the channel from the writer's page, not from the server.
  let holding = true;
  await writer.route('**/notebook', async (route) => {
    if (route.request().method() === 'PUT' && holding) await new Promise((r) => setTimeout(r, 4_000));
    await route.continue();
  });
  const line = `Live ${tag}`;
  await writer.bringToFront();
  await writer.locator('.bn-nb-doc > :first-child').click();
  await writer.keyboard.press('End');
  try {
    await writer.keyboard.press('Enter');
    await writer.keyboard.type(line);
    await expect(reader.locator('.bn-nb-doc > p', { hasText: line })).toBeVisible({ timeout: 1_500 });
  } finally {
    holding = false;
    try {
      await writer.bringToFront();
      let left = await lines(writer);
      while (left.length) {
        const first = writer.locator('.bn-nb-doc > p', { hasText: new RegExp(`${tag}$`) }).first();
        await first.click({ clickCount: 3 });
        await writer.keyboard.press('Backspace');
        await writer.keyboard.press('Backspace');
        const now = await lines(writer);
        if (now.length >= left.length) break;
        left = now;
      }
      await expect(writer.getByText('Saved')).toBeVisible({ timeout: 15_000 });
    } catch (e) {
      console.warn('notebook-two-windows: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});
