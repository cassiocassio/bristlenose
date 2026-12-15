import { test, expect } from '@playwright/test';

test('a report link exchanges its token for a clean address', async ({ page, browserName }) => {
  const bare = await page.goto('/report/');
  expect(bare?.status()).toBe(401);
  await expect(page.getByRole('heading', { name: 'Open the report from its link' })).toBeVisible();

  const token = process.env._BRISTLENOSE_AUTH_TOKEN ?? 'test-token';
  await page.goto(`/report/?t=${encodeURIComponent(token)}`);
  await expect(page).toHaveURL(/\/report\/$/);
  await expect(page.locator('#bn-app-root')).toBeAttached();

  // The server's disposable fixture contains this intentionally undecodable file.
  const path = '/media/gate-range.mp4';
  // ci-allowlist: CI-A5 — Linux WebKit's media loader reports the video's
  // response to Playwright as status 0, so there ask the same range by fetch.
  if (browserName === 'webkit' && process.platform === 'linux') {
    const status = await page.evaluate(async (src) => {
      const r = await fetch(src, { headers: { Range: 'bytes=0-1' } });
      return r.status;
    }, path);
    expect(status).toBe(206);
    return;
  }
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === path);
  await page.evaluate((src) => {
    const video = document.createElement('video');
    video.src = src;
    document.body.appendChild(video);
    video.load();
  }, path);
  expect((await response).status()).toBe(206);
});
