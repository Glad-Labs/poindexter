import { test, expect } from '@playwright/test';

/**
 * No page scrolls sideways on a phone.
 *
 * On 2026-12-24, 61 of the site's 245 pages did: a wide table, a bare URL or a
 * long command in the text made the page wider than the screen, which also
 * pushed the menu button out of reach. jsdom has no layout, so only a real
 * browser can see this.
 *
 * One page per cause. If a post here is ever removed, the test fails and says
 * so: swap in another post with the same kind of content.
 */

const PHONE = { width: 375, height: 812 };

const PAGES: [cause: string, path: string, ready: string][] = [
  ['a legal page with a wide table', '/legal/cookie-policy', 'table'],
  ['a legal page with a wide table', '/legal/privacy', 'table'],
  [
    'an article with tables',
    '/posts/best-nvidia-gpus-for-local-llms-in-2026-ranked-by-dde9c4f9',
    'article table',
  ],
  [
    'an article with a long inline command',
    '/posts/our-basement-lights-dipped-when-two-gpus-started-r-b26c5bdc',
    'article code',
  ],
];

test.use({ viewport: PHONE });

for (const [cause, path, ready] of PAGES) {
  test(`${path} fits a phone (${cause})`, async ({ page }) => {
    const response = await page.goto(path);
    expect(
      response?.status(),
      `${path} is gone: pick another page with ${cause}`
    ).toBe(200);
    // Articles stream in behind a placeholder, which always fits.
    await page.locator(ready).first().waitFor({ state: 'visible' });

    const { content, screen } = await page.evaluate(() => ({
      content: document.documentElement.scrollWidth,
      screen: document.documentElement.clientWidth,
    }));
    expect(content, `${path} is ${content}px wide`).toBeLessThanOrEqual(screen);
  });
}
