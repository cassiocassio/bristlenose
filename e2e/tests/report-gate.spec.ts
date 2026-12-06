import { test, expect } from '@playwright/test';
import { mkdtempSync, rmdirSync, unlinkSync, writeFileSync } from 'fs';
import { basename, join, resolve } from 'path';

test('a report link exchanges its token for a clean address', async ({ page }) => {
  const bare = await page.goto('/report/');
  expect(bare?.status()).toBe(401);
  await expect(page.getByRole('heading', { name: 'Open the report from its link' })).toBeVisible();

  const token = process.env._BRISTLENOSE_AUTH_TOKEN ?? 'test-token';
  await page.goto(`/report/?t=${encodeURIComponent(token)}`);
  await expect(page).toHaveURL(/\/report\/$/);
  await expect(page.locator('#bn-app-root')).toBeAttached();

  // Create our own short-lived recording under the served project. Its bytes
  // need not decode: the claim is that a real <video> range fetch is admitted.
  const project = resolve(__dirname, '../../tests/fixtures/smoke-test/input');
  const dir = mkdtempSync(join(project, 'gate-media-'));
  const recording = join(dir, 'recording.mp4');
  try {
    writeFileSync(recording, Buffer.alloc(4096));
    const path = `/media/${basename(dir)}/recording.mp4`;
    const response = page.waitForResponse((r) => new URL(r.url()).pathname === path);
    await page.evaluate((src) => {
      const video = document.createElement('video');
      video.src = src;
      document.body.appendChild(video);
      video.load();
    }, path);
    expect((await response).status()).toBe(206);
  } finally {
    unlinkSync(recording);
    rmdirSync(dir);
  }
});
