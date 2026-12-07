import { test, expect } from '@playwright/test';

test('a report link exchanges its token for a clean address', async ({ page }) => {
  const bare = await page.goto('/report/');
  expect(bare?.status()).toBe(401);
  await expect(page.getByRole('heading', { name: 'Open the report from its link' })).toBeVisible();

  const token = process.env._BRISTLENOSE_AUTH_TOKEN ?? 'test-token';
  await page.goto(`/report/?t=${encodeURIComponent(token)}`);
  await expect(page).toHaveURL(/\/report\/$/);
  await expect(page.locator('#bn-app-root')).toBeAttached();

  // The server's disposable fixture contains this intentionally undecodable file.
  const path = '/media/gate-range.mp4';
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === path);
  await page.evaluate((src) => {
    const video = document.createElement('video');
    video.src = src;
    document.body.appendChild(video);
    video.load();
  }, path);
  expect((await response).status()).toBe(206);
});
