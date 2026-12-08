/**
 * Copy from the notebook (docs/design-notebook.md §9.4), in a real browser
 * against a real server: ⌘C puts the export's rich HTML (with the references a
 * paste into a notebook reads back) and plain text with each quote as Copy
 * Quotes writes it on the clipboard, from the browser's own copy event, which
 * the Mac app's Edit ▸ Copy sends too. Then a card cut with ⌘X comes back,
 * live, with ⌘V. The writers' rules are pinned in vitest and pytest against
 * one contract; this proves the browser's clipboard carries them, in WebKit
 * (the Mac app's engine) as in Chromium.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const tag = `k${Date.now().toString(36)}`;
const LEAD = `Lead ${tag}`;
const mod = process.platform === 'darwin' ? 'Meta' : 'Control';

interface Row {
  blockId: string;
  status: string;
  attached: boolean;
  quote?: { participant: string; text: string };
}

/** The notebook as the server holds it, read from the page (which carries the token). */
async function saved(page: Page): Promise<{ doc: string; blocks: Row[] }> {
  return page.evaluate(async () => {
    const token = (window as unknown as { __BRISTLENOSE_AUTH_TOKEN__?: string }).__BRISTLENOSE_AUTH_TOKEN__;
    const r = await fetch('/api/projects/1/notebook?client=e2e-probe', {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const body = await r.json();
    return { doc: JSON.stringify(body.doc), blocks: body.blocks };
  });
}

const inDoc = async (page: Page, id: string) => (await saved(page)).doc.includes(`"${id}"`);

async function takePen(page: Page): Promise<void> {
  await expect(page.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await expect(async () => {
    await page.locator('.bn-nb-doc > :first-child').click();
    await expect(page.locator('.bn-nb-doc[contenteditable="true"]')).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

/** What the page put on the clipboard at its next copy or cut, read inside the
 *  event, after the page's own handler (the listener is the window's). */
async function watchClipboard(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __copied?: Record<string, string> };
    delete w.__copied;
    const read = (e: ClipboardEvent) => {
      const d = e.clipboardData;
      if (d) w.__copied = { html: d.getData('text/html'), text: d.getData('text/plain'), types: d.types.join(',') };
    };
    window.addEventListener('copy', read, { once: true });
    window.addEventListener('cut', read, { once: true });
  });
}

const copied = (page: Page) =>
  page.evaluate(() => (window as unknown as { __copied?: Record<string, string> }).__copied ?? null);

test('⌘C writes the export’s HTML, the references and Copy Quotes’ text; ⌘X and ⌘V bring a card back live', async ({ page }) => {
  // A quote into the notebook, from the Quotes lens's own button.
  await page.goto('/report/quotes/');
  const before = new Set((await saved(page)).blocks.filter((b) => b.attached).map((b) => b.blockId));
  const add = page.locator('.notebook-btn:not(.in-notebook)').first();
  await add.scrollIntoViewIfNeeded();
  await add.click({ force: true });
  let row: Row | undefined;
  await expect
    .poll(async () => {
      row = (await saved(page)).blocks.find((b) => b.attached && b.status === 'ok' && b.quote && !before.has(b.blockId));
      return row?.blockId ?? null;
    }, { timeout: 15_000 })
    .not.toBeNull();
  const id = row!.blockId;
  const quote = row!.quote!;

  await page.goto('/report/notebook/');
  await takePen(page);
  await page.locator('.bn-nb-doc > :first-child').click();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await page.keyboard.type(LEAD);
  try {
    await expect.poll(() => saved(page).then((s) => s.doc.includes(LEAD)), { timeout: 15_000 }).toBe(true);

    // ⌘A then ⌘C: the whole page, as the browser's copy event carries it.
    await watchClipboard(page);
    await page.keyboard.press(`${mod}+a`);
    await page.keyboard.press(`${mod}+c`);
    await expect.poll(() => copied(page)).not.toBeNull();
    const out = (await copied(page))!;
    // Rich HTML, as the export writes it: the quote in a blockquote, its speaker after.
    expect(out.html).toContain(`<p>${LEAD}</p>`);
    expect(out.html).toMatch(/<blockquote><p>“[^<]+”<\/p><p>— p\d+/);
    expect(out.html).toContain(`— ${quote.participant}`);
    // The reference a paste into a notebook reads back.
    expect(out.html).toContain(`data-bn-evidence="${id}"`);
    // Plain text: the writing, and the quote as Copy Quotes' line (words, code, …).
    expect(out.text).toContain(LEAD);
    const words = quote.text.replace(/\s+/g, ' ').trim().slice(0, 24);
    expect(out.text).toContain(words);
    expect(out.text).toMatch(new RegExp(`\\t${quote.participant}\\t[^\\n]*\\t\\d{2}:\\d{2}`));
    expect(out.text).not.toContain('<blockquote>');

    // ⌘X on the card alone, then ⌘V after the lead line: the card comes back,
    // the same block, drawn live (never its words as prose).
    const theCard = page.locator('.bn-nb-doc .node-evidence').last();
    await theCard.scrollIntoViewIfNeeded();
    await theCard.locator('[data-drag-handle]').first().click({ force: true });
    await watchClipboard(page);
    await page.keyboard.press(`${mod}+x`);
    await expect.poll(() => inDoc(page, id), { timeout: 15_000 }).toBe(false);
    const cut = (await copied(page))!;
    expect(cut.html).toContain(`data-bn-evidence="${id}"`);
    await page.locator('.bn-nb-doc > p', { hasText: LEAD }).click();
    await page.keyboard.press('End');
    await page.keyboard.press(`${mod}+v`);
    await expect.poll(() => inDoc(page, id), { timeout: 15_000 }).toBe(true);
    expect(await page.locator('.bn-nb-doc > p', { hasText: words }).count()).toBe(0);
    await page.screenshot({ path: test.info().outputPath('pasted-back.png') });
  } finally {
    try {
      // The card out of the notebook (`n` on it), and the lead line.
      if (await inDoc(page, id)) {
        const theCard = page.locator('.bn-nb-doc .node-evidence').last();
        await theCard.scrollIntoViewIfNeeded();
        await theCard.locator('[data-drag-handle]').first().click({ force: true });
        await page.keyboard.press('n');
        await expect.poll(() => inDoc(page, id), { timeout: 15_000 }).toBe(false);
      }
      const lead = page.locator('.bn-nb-doc > p', { hasText: LEAD });
      if (await lead.count()) {
        await lead.first().click({ clickCount: 3 });
        await page.keyboard.press('Backspace');
        await page.keyboard.press('Backspace');
      }
      await expect.poll(() => saved(page).then((s) => s.doc.includes(tag)), { timeout: 15_000 }).toBe(false);
    } catch (e) {
      console.warn('notebook-copy: clean-up failed, this run left its writing:', String(e).split('\n')[0]);
    }
  }
});

test('the block menu’s Copy as Markdown writes the export’s Markdown', async ({ page, context, browserName }) => {
  // Chromium lets a test read the clipboard back; WebKit asks a person.
  test.skip(browserName !== 'chromium', 'clipboard permission is grantable in Chromium only');
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/report/notebook/');
  await takePen(page);
  const mark = `${tag}m`;
  const line = `Why they *stall* ${mark}`;
  await page.locator('.bn-nb-doc > :first-child').click();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await page.keyboard.type(line);
  const para = page.locator('.bn-nb-doc > p', { hasText: mark });
  try {
    await expect(para).toHaveCount(1);
    // Pick the line by its grip, then the page's own menu.
    const grip = page.locator('.bn-nb-text-grip');
    await expect(async () => {
      await para.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      const box = (await para.boundingBox())!;
      await page.mouse.move(box.x - 40, box.y + 6);
      await page.mouse.move(box.x - 40, box.y + 8);
      await expect(grip).toBeVisible({ timeout: 500 });
    }).toPass({ timeout: 8_000 });
    await grip.click();
    await para.click({ button: 'right' });
    await page.locator('.bn-nb-block-menu [role^="menuitem"]', { hasText: /^Copy as Markdown$/ }).click();
    // Typing *stall* made it italic (the editor's own shortcut): the Markdown says so.
    await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(`Why they *stall* ${mark}\n`);
  } finally {
    try {
      await page.keyboard.press('Escape');
      if (await para.count()) {
        await para.first().click({ clickCount: 3 });
        await page.keyboard.press('Backspace');
        await page.keyboard.press('Backspace');
      }
      await expect.poll(() => saved(page).then((s) => s.doc.includes(mark)), { timeout: 15_000 }).toBe(false);
    } catch (e) {
      console.warn('notebook-copy: clean-up failed, this run left its line:', String(e).split('\n')[0]);
    }
  }
});
