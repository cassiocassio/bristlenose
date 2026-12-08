/**
 * The notebook's block menu and picking, in a real browser against a real
 * server (docs/design-notebook-margin-states.md §5 and §9, ruled 7 Dec 2026).
 * The unit tests drive them in jsdom, which lays nothing out: these prove the
 * grip appears in the gutter where the pointer goes, that a right-click on
 * picked blocks draws the page's menu instead of the browser's, that its Move
 * acts, and that ⌘-click (Ctrl-click off the Mac) picks blocks apart and Move
 * gathers them. WebKit is the Mac app's engine.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const pickKey = process.platform === 'darwin' ? 'Meta' : 'Control';

/** This run's own words, so a run that failed earlier and left its lines
 *  behind (the fixture's notebook is kept between runs) never collides. */
const tag = Date.now().toString(36);
const ONE = `One ${tag}`;
const TWO = `Two ${tag}`;
const THREE = `Three ${tag}`;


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

/** This run's paragraphs (of one test: `mark`), top to bottom. */
async function lines(page: Page, mark = tag): Promise<string[]> {
  const all = await page.locator('.bn-nb-doc > p').allInnerTexts();
  return all.filter((l) => l.endsWith(mark));
}

const para = (page: Page, words: string) =>
  page.locator('.bn-nb-doc > p', { hasText: new RegExp(`^${words}$`) });

/** Hover the gutter beside the paragraph reading `words`, and return its grip. */
async function gripOf(page: Page, words: string) {
  const grip = page.locator('.bn-nb-text-grip');
  // In view, below the sticky toolbar (the gutter draws nothing under it), and
  // the pointer moved after the scroll has settled (the gutter rightly hides on
  // a scroll, whose event comes a frame later). Again if the page moved since,
  // as a hand would reach for it again.
  await expect(async () => {
    await para(page, words).evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const box = (await para(page, words).boundingBox())!;
    await page.mouse.move(box.x - 40, box.y + 6);
    await page.mouse.move(box.x - 40, box.y + 8);
    await expect(grip).toBeVisible({ timeout: 500 });
  }).toPass({ timeout: 8_000 });
  return grip;
}

async function rightClick(page: Page, words: string): Promise<void> {
  await para(page, words).click({ button: 'right' });
  await expect(page.locator('.bn-nb-block-menu')).toBeVisible();
}

/** Click in the page, as a researcher would to write there, and wait until it edits. */
async function takePen(page: Page): Promise<void> {
  await expect(page.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await expect(async () => {
    await page.locator('.bn-nb-doc > :first-child').click();
    await expect(page.locator('.bn-nb-doc[contenteditable="true"]')).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

const shown = (rows: import('@playwright/test').Locator) =>
  rows.evaluateAll((els) => els.filter((el) => getComputedStyle(el).backgroundColor !== 'rgba(0, 0, 0, 0)').length);

test('picks blocks by their grip, apart too, and the block menu moves them', async ({ page }) => {
  await page.goto('/report/notebook/');
  // A page from an earlier run (the other browser's) may still hold the
  // notebook: a click in the page takes it over (§4.5.1).
  await takePen(page);
  const rows = page.locator('.bn-nb-block-menu [role^="menuitem"]');

  // Three lines of writing below the title.
  await page.locator('.bn-nb-doc > :first-child').click();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await page.keyboard.type(ONE);
  await page.keyboard.press('Enter');
  await page.keyboard.type(TWO);
  await page.keyboard.press('Enter');
  await page.keyboard.type(THREE);
  try {
    await expect.poll(() => lines(page)).toEqual([ONE, TWO, THREE]);

    // A click on a paragraph's grip picks it: one frame.
    await (await gripOf(page, ONE)).click();
    await expect(page.locator('.bn-block-frame')).toHaveCount(1);

    // A right-click on the picked block draws the page's menu, not the browser's.
    await rightClick(page, ONE);
    await expect(rows.filter({ hasText: 'Move Block Down' })).toHaveCount(1);
    await expect(rows.filter({ hasText: 'Delete' })).toHaveCount(1);
    // Opened with the mouse, no row shows chosen (as the Mac's menu does).
    expect(await shown(rows)).toBe(0);
    await page.screenshot({ path: test.info().outputPath('block-menu.png') });
    // The arrow keys show the row they reach; Escape closes it, choosing nothing.
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('.bn-nb-block-menu'))).toBe(true);
    await page.keyboard.press('ArrowDown');
    await expect.poll(() => shown(rows)).toBe(1);
    await page.keyboard.press('Escape');
    await expect(page.locator('.bn-nb-block-menu')).toHaveCount(0);

    await rightClick(page, ONE);
    await rows.filter({ hasText: 'Move Block Down' }).click();
    await expect.poll(() => lines(page)).toEqual([TWO, ONE, THREE]);

    // Picked apart: Two, then Three with the pick key. Two frames, not joined.
    await (await gripOf(page, TWO)).click();
    await (await gripOf(page, THREE)).click({ modifiers: [pickKey] });
    await expect(page.locator('.bn-block-frame')).toHaveCount(2);
    await expect(page.locator('.bn-block-frame[data-joined-end]')).toHaveCount(0);

    // Move gathers them (§9 #5 (a)): above the block before the first.
    await rightClick(page, THREE);
    await rows.filter({ hasText: 'Move Blocks Up' }).click();
    await expect.poll(() => lines(page)).toEqual([TWO, THREE, ONE]);
    await page.screenshot({ path: test.info().outputPath('gathered.png') });
  } finally {
    // Put the notebook back: pick this run's lines and Delete from the menu.
    // A clean-up that fails says so without hiding the failure before it.
    try {
      await page.keyboard.press('Escape');
      const left = await lines(page);
      if (left.length) {
        await (await gripOf(page, left[0])).click();
        for (const words of left.slice(1)) await (await gripOf(page, words)).click({ modifiers: [pickKey] });
        await rightClick(page, left[0]);
        await rows.filter({ hasText: 'Delete' }).click();
        await expect.poll(() => lines(page)).toEqual([]);
        await expect.poll(() => savedText(page), { timeout: 15_000 }).not.toContain(tag);
      }
    } catch (e) {
      console.warn('notebook-block-menu: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});

test('Copy, Cut and Paste from the menu go through the real clipboard, Paste after the block', async ({ page, context, browserName }) => {
  // Chromium lets a test grant the clipboard; WebKit asks a person (Safari's
  // Paste prompt), which is checked by hand.
  test.skip(browserName !== 'chromium', 'clipboard permission is grantable in Chromium only');
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/report/notebook/');
  await takePen(page);
  const rows = page.locator('.bn-nb-block-menu [role^="menuitem"]');
  const mark = `${tag}c`;
  const [ONE, TWO, THREE] = ['One', 'Two', 'Three'].map((w) => `${w} ${mark}`);

  await page.locator('.bn-nb-doc > :first-child').click();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await page.keyboard.type(ONE);
  await page.keyboard.press('Enter');
  await page.keyboard.type(TWO);
  await page.keyboard.press('Enter');
  await page.keyboard.type(THREE);
  try {
    await expect.poll(() => lines(page, mark)).toEqual([ONE, TWO, THREE]);

    // Copy One: the clipboard holds its words (and its HTML, for a paste back).
    await (await gripOf(page, ONE)).click();
    await rightClick(page, ONE);
    await rows.filter({ hasText: /^Copy$/ }).click();
    await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(ONE);
    const html = await page.evaluate(async () => {
      const [item] = await navigator.clipboard.read();
      return item.types.includes('text/html') ? (await item.getType('text/html')).text() : '';
    });
    expect(html).toContain(ONE);

    // Paste on Three: it lands after Three, never over it.
    await (await gripOf(page, THREE)).click();
    await rightClick(page, THREE);
    await rows.filter({ hasText: /^Paste$/ }).click();
    await expect.poll(() => lines(page, mark)).toEqual([ONE, TWO, THREE, ONE]);

    // Cut Two: it leaves the page once the clipboard holds it.
    await (await gripOf(page, TWO)).click();
    await rightClick(page, TWO);
    await rows.filter({ hasText: /^Cut$/ }).click();
    await expect.poll(() => lines(page, mark)).toEqual([ONE, THREE, ONE]);
    await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(TWO);
  } finally {
    try {
      await page.keyboard.press('Escape');
      let left = await lines(page, mark);
      while (left.length) {
        // One at a time: two lines may read the same.
        const first = page.locator('.bn-nb-doc > p', { hasText: new RegExp(`${mark}$`) }).first();
        await first.evaluate((el) => el.scrollIntoView({ block: 'center' }));
        await first.click({ button: 'right' });
        await page.keyboard.press('Escape');
        await first.click({ clickCount: 3 });
        await page.keyboard.press('Backspace');
        await page.keyboard.press('Backspace');
        const now = await lines(page, mark);
        if (now.length >= left.length) break;
        left = now;
      }
      await expect.poll(() => savedText(page), { timeout: 15_000 }).not.toContain(mark);
    } catch (e) {
      console.warn('notebook-block-menu: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});
