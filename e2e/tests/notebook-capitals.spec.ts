/**
 * Capitals at a sentence's start, typed in a real browser (owner, 8 Dec 2026;
 * frontend/src/islands/notebook/autoCapital.ts). The unit tests offer text the
 * way the editor library says a browser does; this is where a browser does,
 * WebKit (the Mac app's engine) included, with its own spaces and keys.
 *
 * This spec WRITES to the fixture's notebook, so it removes what it wrote.
 */
import { test, expect, Page } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

const tag = `c${Date.now().toString(36)}`;

async function takePen(page: Page): Promise<void> {
  await expect(page.locator('.bn-nb-doc')).toBeVisible({ timeout: 15_000 });
  await expect(async () => {
    await page.locator('.bn-nb-doc > :first-child').click();
    await expect(page.locator('.bn-nb-doc[contenteditable="true"]')).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

const mine = (page: Page) => page.locator('.bn-nb-doc > p', { hasText: tag });

test('a sentence starts with a capital as it is typed, and ⌘Z puts the small letter back', async ({ page }) => {
  await page.goto('/report/notebook/');
  await takePen(page);
  await page.locator('.bn-nb-doc > :first-child').click();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  try {
    await page.keyboard.type(`it broke. then e.g. this, ${tag} `);
    await expect(mine(page)).toHaveText(`It broke. Then e.g. this, ${tag}`);
    // ⌘Z straight after a capital undoes the capital alone.
    await page.keyboard.type('done. next ');
    await expect(mine(page)).toHaveText(`It broke. Then e.g. this, ${tag} done. Next`);
    await page.keyboard.press(process.platform === 'darwin' ? 'Meta+z' : 'Control+z');
    await expect(mine(page)).toHaveText(`It broke. Then e.g. this, ${tag} done. next`);
  } finally {
    try {
      await page.keyboard.press('Escape');
      const p = mine(page);
      if (await p.count()) {
        await p.click({ clickCount: 3 });
        await page.keyboard.press('Backspace');
        await page.keyboard.press('Backspace');
        await expect(mine(page)).toHaveCount(0);
      }
    } catch (e) {
      console.warn('notebook-capitals: clean-up failed, this run left its line:', String(e).split('\n')[0]);
    }
  }
});
