import { test, expect, type APIRequestContext } from '@playwright/test';

/**
 * robots.txt, as the site under test serves it.
 *
 * This spec exists to be run against production (the public-surface lane of
 * playwright-e2e.yml). On 2026-12-21 www.gladlabs.io was found serving
 * robots.txt without its Content-Signal line while every check was green: the
 * line was appended by proxy.ts through a fetch of the site's own URL, and
 * that fetch deadlocked on Cloudflare's cache lock, which only the deployed
 * site has in front of it. Previews, `next start` and the unit test (which
 * mocked `fetch`) all showed the line. The append dated from 2026-06-11
 * (#1404) and nothing had ever checked it in production. lib/robots.ts has
 * the measurements.
 *
 * Nothing but a request through the public path can see that kind of fault,
 * so this asks for the file the way a crawler does. It uses no browser page
 * and no backend, and it has no gate that skips: an unreachable site fails it.
 */

const SIGNAL = 'Content-Signal: ai-train=yes, search=yes, ai-input=yes';

/** The lines of the `User-Agent: *` group. */
function defaultGroup(body: string): string[] {
  const group = body
    .split(/\n\s*\n/)
    .map((block) => block.split('\n').map((line) => line.trim()))
    .find((lines) => lines.includes('User-Agent: *'));
  return group ?? [];
}

async function fetchRobots(request: APIRequestContext, url: string) {
  const res = await request.get(url);
  expect(res.status(), `${url} status`).toBe(200);
  expect(res.headers()['content-type'] ?? '', `${url} content-type`).toContain(
    'text/plain'
  );
  return res.text();
}

test.describe('robots.txt', () => {
  test('declares the Content-Signal in the default group, on a cache miss', async ({
    request,
  }) => {
    // A query string no cache has seen, so the answer comes from the origin
    // through whatever sits in front of it, not from a copy cached earlier.
    const body = await fetchRobots(request, `/robots.txt?cb=${Date.now()}`);

    expect(defaultGroup(body), body).toContain(SIGNAL);
    expect(body.match(/^Content-Signal:/gim), body).toHaveLength(1);
  });

  test('declares it on the URL crawlers ask for', async ({ request }) => {
    const body = await fetchRobots(request, '/robots.txt');

    expect(defaultGroup(body), body).toContain(SIGNAL);
  });

  test('keeps the crawl rules and names the sitemap', async ({ request }) => {
    const body = await fetchRobots(request, `/robots.txt?cb=${Date.now()}r`);
    const rules = defaultGroup(body);

    expect(rules, body).toContain('Allow: /');
    expect(rules, body).toContain('Disallow: /api/');
    // Google renders pages with the CSS/JS under /_next/, and agent discovery
    // reads /.well-known/: neither may be disallowed.
    expect(body).not.toMatch(/^Disallow: \/(_next|\.well-known)\//m);
    expect(body).toMatch(/^Sitemap: https?:\/\/\S+\/sitemap\.xml$/m);
  });
});
