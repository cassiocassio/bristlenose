/**
 * Two pages on one project's notebook, in a real browser against a real server
 * (docs/design-notebook.md §4.5.1, 8 Dec 2026). The page that is only reading
 * catches up as soon as the editing page saves, because the editor announces
 * each write on the project's BroadcastChannel; before, it waited for its next
 * 3-second check. Each line must reach the reader within a second of the save
 * landing: by the check alone that happens about one time in three, so two
 * lines in a row would pass by chance about one run in nine.
 *
 * The pen (phase 2) moves to the page you click in; no banner says so.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const tag = `${Date.now().toString(36)}w`;

async function openEditing(page: Page): Promise<void> {
  await page.goto('/report/notebook/');
  // The pen follows where you work (§4.5.1): a click in the page takes it.
  await expect(page.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await takePen(page);
}

/** Click in the page, as a researcher would to write there, and wait until it edits. */
async function takePen(page: Page): Promise<void> {
  await page.bringToFront();
  await expect(async () => {
    await page.locator('.bn-nb-doc > :first-child').click();
    await expect(page.locator('.bn-nb-doc[contenteditable="true"]')).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}


/** The words the server holds for the notebook, read from the page (which
 *  carries the token). A clean-up waits on this, not on "Saved": the line may
 *  still show the last save, and the page then closes before the deletion's own. */
async function savedText(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const token = (window as unknown as { __BRISTLENOSE_AUTH_TOKEN__?: string }).__BRISTLENOSE_AUTH_TOKEN__;
    const r = await fetch('/api/projects/1/notebook?client=e2e-probe', {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    return JSON.stringify((await r.json()).doc);
  });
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
  await expect(reader.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  // The writer works: it holds the pen, and the reader only reads.
  await takePen(writer);
  await expect(reader.locator('.bn-nb-doc[contenteditable="false"]')).toBeVisible({ timeout: 5_000 });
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
      await expect.poll(() => savedText(writer), { timeout: 15_000 }).not.toContain(tag);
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
  await expect(reader.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await takePen(writer);
  await expect(reader.locator('.bn-nb-doc[contenteditable="false"]')).toBeVisible({ timeout: 5_000 });

  // Hold the writer's saves for 4 s: anything the reader shows before then came
  // over the channel from the writer's page, not from the server.
  let holding = true;
  await writer.route('**/notebook', async (route) => {
    if (route.request().method() === 'PUT' && holding) await new Promise((r) => setTimeout(r, 4_000));
    await route.continue();
  });
  const line = `Live ${tag}`;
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
      await expect.poll(() => savedText(writer), { timeout: 15_000 }).not.toContain(tag);
    } catch (e) {
      console.warn('notebook-two-windows: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});

test('the pen moves to the page you click in, and back, with no banner', async ({ context }) => {
  const one = await context.newPage();
  await openEditing(one);
  const two = await context.newPage();
  await two.goto('/report/notebook/');
  await expect(two.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await takePen(one);
  const a = `Pen one ${tag}`;
  const b = `Pen two ${tag}`;
  try {
    await one.keyboard.press('End');
    await one.keyboard.press('Enter');
    await one.keyboard.type(a);
    await expect(two.locator('.bn-nb-doc > p', { hasText: a })).toBeVisible({ timeout: 2_000 });

    // A click in the other page: it edits, the first only reads.
    await takePen(two);
    await expect(one.locator('.bn-nb-doc[contenteditable="false"]')).toBeVisible({ timeout: 5_000 });
    await expect(two.getByText('Being edited in another window.')).toHaveCount(0);
    await expect(one.getByText('Being edited in another window.')).toHaveCount(0);
    await two.locator('.bn-nb-doc > p', { hasText: a }).click();
    await two.keyboard.press('End');
    await two.keyboard.press('Enter');
    await two.keyboard.type(b);
    await expect(one.locator('.bn-nb-doc > p', { hasText: b })).toBeVisible({ timeout: 2_000 });
    expect(await lines(two)).toEqual([a, b]);

    // And back.
    await takePen(one);
    await expect(two.locator('.bn-nb-doc[contenteditable="false"]')).toBeVisible({ timeout: 5_000 });
    expect(await lines(one)).toEqual([a, b]);
    await page_screenshot(one);
  } finally {
    try {
      await takePen(one);
      let left = await lines(one);
      while (left.length) {
        const first = one.locator('.bn-nb-doc > p', { hasText: new RegExp(`${tag}$`) }).first();
        await first.click({ clickCount: 3 });
        await one.keyboard.press('Backspace');
        await one.keyboard.press('Backspace');
        const now = await lines(one);
        if (now.length >= left.length) break;
        left = now;
      }
      await expect.poll(() => savedText(one), { timeout: 15_000 }).not.toContain(tag);
    } catch (e) {
      console.warn('notebook-two-windows: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});

async function page_screenshot(page: Page): Promise<void> {
  await page.screenshot({ path: test.info().outputPath('pen-back.png') });
}

// The outcome, not the mechanism: both engines here anchor scrolling themselves,
// and this passes with the page's own correction (dispatchKeepingPlace) turned
// off (checked 8 Dec 2026). It guards against a change that makes the page jump,
// and shows the correction does not double the engine's.
test('a reader keeps its place when the other page writes above it', async ({ context }) => {
  const writer = await context.newPage();
  await openEditing(writer);
  const reader = await context.newPage();
  await reader.goto('/report/notebook/');
  await expect(reader.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await takePen(writer);
  const mark = `${tag}p`;
  const linesOf = async (page: Page) =>
    (await page.locator('.bn-nb-doc > p').allInnerTexts()).filter((l) => l.endsWith(mark));
  try {
    // A notebook long enough to scroll: forty lines.
    await writer.keyboard.press('End');
    for (let i = 1; i <= 40; i++) {
      await writer.keyboard.press('Enter');
      await writer.keyboard.type(`Line ${i} ${mark}`);
    }
    await expect(reader.locator('.bn-nb-doc > p', { hasText: `Line 40 ${mark}` })).toBeVisible({ timeout: 5_000 });
    // The reader reads line 30, near the top of its view.
    const target = reader.locator('.bn-nb-doc > p', { hasText: new RegExp(`^Line 30 ${mark}$`) });
    await target.evaluate((el) => el.scrollIntoView({ block: 'start' }));
    await reader.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const before = (await target.boundingBox())!.y;
    // The writer adds three lines near the top of the notebook, far above it.
    await writer.locator('.bn-nb-doc > p', { hasText: new RegExp(`^Line 1 ${mark}$`) }).click();
    await writer.keyboard.press('End');
    for (const w of ['Above A', 'Above B', 'Above C']) {
      await writer.keyboard.press('Enter');
      await writer.keyboard.type(`${w} ${mark}`);
    }
    await expect(reader.locator('.bn-nb-doc > p', { hasText: `Above C ${mark}` })).toHaveCount(1, { timeout: 5_000 });
    await reader.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const after = (await target.boundingBox())!.y;
    // Within a couple of pixels of where it was: the page did not jump.
    expect(Math.abs(after - before)).toBeLessThan(3);
  } finally {
    try {
      await takePen(writer);
      let left = await linesOf(writer);
      while (left.length) {
        const first = writer.locator('.bn-nb-doc > p', { hasText: new RegExp(`${mark}$`) }).first();
        await first.click({ clickCount: 3 });
        await writer.keyboard.press('Backspace');
        await writer.keyboard.press('Backspace');
        const now = await linesOf(writer);
        if (now.length >= left.length) break;
        left = now;
      }
      await expect.poll(() => savedText(writer), { timeout: 15_000 }).not.toContain(mark);
    } catch (e) {
      console.warn('notebook-two-windows: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});
