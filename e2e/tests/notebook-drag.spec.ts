/**
 * Dragging blocks by the grip, as the owner set it in the grip lab (8 Dec 2026,
 * "Sortable: page makes room"; frontend/src/islands/notebook/carryLook.ts), in a
 * real browser against a real server. jsdom lays nothing out and has no Web
 * Animations, so this is where the drag is seen to close up where the block
 * was, open room under the pointer, and land where the room was. WebKit is the
 * Mac app's engine. The drag picture itself is the operating system's and
 * cannot be seen from here.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const pickKey = process.platform === 'darwin' ? 'Meta' : 'Control';
const tag = `d${Date.now().toString(36)}`;
const ONE = `One ${tag}`;
const TWO = `Two ${tag}`;
const THREE = `Three ${tag}`;

async function savedText(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const token = (window as unknown as { __BRISTLENOSE_AUTH_TOKEN__?: string }).__BRISTLENOSE_AUTH_TOKEN__;
    const r = await fetch('/api/projects/1/notebook?client=e2e-probe', {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    return JSON.stringify((await r.json()).doc);
  });
}

async function lines(page: Page): Promise<string[]> {
  const all = await page.locator('.bn-nb-doc > p').allInnerTexts();
  return all.filter((l) => l.endsWith(tag));
}

const para = (page: Page, words: string) =>
  page.locator('.bn-nb-doc > p', { hasText: new RegExp(`^${words}$`) });

/** Hover the gutter beside the paragraph reading `words`, and return its grip. */
async function gripOf(page: Page, words: string) {
  const grip = page.locator('.bn-nb-text-grip');
  await expect(async () => {
    await para(page, words).evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const box = (await para(page, words).boundingBox())!;
    await page.mouse.move(box.x - 20, box.y + 6);
    await page.mouse.move(box.x - 20, box.y + 8);
    await expect(grip).toBeVisible({ timeout: 500 });
  }).toPass({ timeout: 8_000 });
  return grip;
}

async function takePen(page: Page): Promise<void> {
  await expect(page.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await expect(async () => {
    await page.locator('.bn-nb-doc > :first-child').click();
    await expect(page.locator('.bn-nb-doc[contenteditable="true"]')).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

/** The block's vertical translation now (the room is a Web Animation). */
const shiftOf = (page: Page, words: string) =>
  para(page, words).evaluate((el) => {
    const t = getComputedStyle(el).transform;
    return t === 'none' ? 0 : new DOMMatrixReadOnly(t).m42;
  });

test('a block closes up where it was, the page makes room under the pointer, and it lands there', async ({ page }) => {
  await page.goto('/report/notebook/');
  await takePen(page);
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
    const grip = await gripOf(page, ONE);
    const g = (await grip.boundingBox())!;
    const oneHeight = (await para(page, ONE).boundingBox())!.height;
    await page.mouse.move(g.x + g.width / 2, g.y + 4);
    await page.mouse.down();
    await page.mouse.move(g.x + g.width / 2, g.y + 12, { steps: 3 });
    // Where it was closes up: the block is drawn as nothing.
    await expect(para(page, ONE)).toHaveClass(/bn-nb-carried/);
    expect(await para(page, ONE).evaluate((el) => getComputedStyle(el).display)).toBe('none');
    // Into the top half of Three, as the page stands closed up: Three's box
    // less the room open above it now (wait for it to settle first). The room
    // then opens above Three, which moves down by about One's height and its gap.
    await page.waitForTimeout(300);
    const three = (await para(page, THREE).boundingBox())!;
    const top = three.y - (await shiftOf(page, THREE));
    await page.mouse.move(g.x + g.width / 2, top + three.height / 4, { steps: 8 });
    await expect.poll(() => shiftOf(page, THREE)).toBeGreaterThan(oneHeight * 0.9);
    await expect.poll(() => shiftOf(page, TWO)).toBe(0);
    await expect(page.locator('.bn-nb-drop-line')).toHaveCount(0); // the room, not the line
    await page.screenshot({ path: test.info().outputPath('room-open.png') });
    // Let go where the pointer is: it lands in the room, and nothing is left drawn.
    await page.mouse.up();
    await expect.poll(() => lines(page)).toEqual([TWO, ONE, THREE]);
    await expect(page.locator('.bn-nb-carried')).toHaveCount(0);
    expect(await page.locator('.bn-nb-doc').evaluate((el) => el.style.minBlockSize)).toBe('');
    await expect.poll(() => shiftOf(page, THREE)).toBe(0);
  } finally {
    try {
      await page.mouse.up().catch(() => {});
      await page.keyboard.press('Escape');
      const left = await lines(page);
      if (left.length) {
        await (await gripOf(page, left[0])).click();
        for (const words of left.slice(1)) await (await gripOf(page, words)).click({ modifiers: [pickKey] });
        await para(page, left[0]).click({ button: 'right' });
        await page.locator('.bn-nb-block-menu [role^="menuitem"]').filter({ hasText: 'Delete' }).click();
        await expect.poll(() => lines(page)).toEqual([]);
        await expect.poll(() => savedText(page), { timeout: 15_000 }).not.toContain(tag);
      }
    } catch (e) {
      console.warn('notebook-drag: clean-up failed, this run left its lines:', String(e).split('\n')[0]);
    }
  }
});
