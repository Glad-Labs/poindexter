/**
 * @jest-environment node
 *
 * proxy.ts — Cloudflare-safe markdown content negotiation.
 *
 * Regression for the 2026-06-29 edge-cache incident: Cloudflare's cache key
 * ignores `Vary: Accept` (only `Accept-Encoding` is honored), so a markdown
 * variant served at the SAME URL as the HTML page poisons the shared cache —
 * once an AI agent fills it with `Accept: text/markdown`, human browsers get
 * raw markdown too. The fix: serve cacheable markdown on a distinct URL
 * (`/posts/<slug>.md`) and make the same-URL negotiation non-cacheable so it
 * can never poison the HTML cache key.
 */
import { NextRequest } from 'next/server';

import { proxy } from './proxy';

const POST = {
  title: 'PII leaks and the three-stage shakedown of X distribution',
  published_at: '2026-06-29T18:55:36Z',
  author: 'Glad Labs',
  excerpt: 'A routine audit surfaced our own email in the public mirror.',
  content: '<p>We found our own personal email live in the public mirror.</p>',
};

function mockFetchOk(post: Record<string, unknown> = POST) {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => post,
    text: async () => '',
  }) as unknown as typeof fetch;
}

function req(url: string, accept = '*/*') {
  return new NextRequest(url, { headers: { accept } });
}

describe('proxy markdown content negotiation (Cloudflare-safe)', () => {
  afterEach(() => jest.restoreAllMocks());

  test('/posts/<slug>.md serves cacheable markdown on a distinct URL', async () => {
    mockFetchOk();
    const res = await proxy(req('https://www.gladlabs.io/posts/pii-leaks.md'));

    expect(res.headers.get('content-type')).toMatch(/text\/markdown/);
    // A distinct URL is safe to cache at the edge (own cache key).
    expect(res.headers.get('cache-control')).toMatch(/max-age=\d+/);
    expect(res.headers.get('cache-control') ?? '').not.toMatch(/no-store/);

    const body = await res.text();
    expect(body).toContain(
      '# PII leaks and the three-stage shakedown of X distribution'
    );
  });

  test('Accept: text/markdown on the HTML URL returns NON-cacheable markdown', async () => {
    mockFetchOk();
    const res = await proxy(
      req('https://www.gladlabs.io/posts/pii-leaks', 'text/markdown')
    );

    expect(res.headers.get('content-type')).toMatch(/text\/markdown/);
    // Must NOT be edge-cacheable: CF ignores Vary:Accept, so a cached markdown
    // copy under the HTML key would be served to browsers too.
    expect(res.headers.get('cache-control') ?? '').toMatch(/no-store/);
    // Advertises the cacheable, poison-safe alternate.
    expect(res.headers.get('link') ?? '').toContain('/posts/pii-leaks.md');
  });

  test('browser (Accept: text/html) passes through to HTML, not markdown', async () => {
    mockFetchOk();
    const res = await proxy(
      req('https://www.gladlabs.io/posts/pii-leaks', 'text/html')
    );

    expect(res.headers.get('content-type') ?? '').not.toMatch(/text\/markdown/);
    expect(res.headers.get('x-markdown-tokens')).toBeNull();
    expect(res.headers.get('vary') ?? '').toMatch(/accept/i);
  });

  test('missing post on the .md URL falls through (no markdown response)', async () => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: false,
      status: 404,
      json: async () => ({}),
      text: async () => '',
    }) as unknown as typeof fetch;

    const res = await proxy(req('https://www.gladlabs.io/posts/missing.md'));
    // Falls through to normal handling — never a 200 markdown body.
    expect(res.headers.get('x-markdown-tokens')).toBeNull();
  });
});

/**
 * The proxy must never fetch its own site.
 *
 * From 2026-06 to 2026-12 it built /robots.txt by fetching `request.url` and
 * appending the Content-Signal line. In production that URL is the public host behind
 * Cloudflare, and Cloudflare holds a cache lock on a URL while it fills the
 * cache from the origin: the proxy's fetch for /robots.txt queued behind the
 * very request that was waiting on it. It hit its 3 s timeout on every request
 * measured, a bare `catch {}` swallowed that, and production served robots.txt
 * without the line (lib/robots.ts has the measurements). A test of the append,
 * with `fetch` mocked, was green all the while. No mock can show a cache lock, so
 * this pins the cause instead: no path may send a request back to the host it
 * arrived on.
 */
describe('proxy never fetches the site it is serving', () => {
  afterEach(() => jest.restoreAllMocks());

  const ORIGIN = 'https://www.gladlabs.io';
  const PATHS = [
    '/robots.txt',
    '/sitemap.xml',
    '/llms.txt',
    '/',
    '/about',
    '/posts/pii-leaks',
    '/posts/pii-leaks.md',
  ];

  test.each(PATHS)('%s', async (path) => {
    mockFetchOk();

    for (const accept of ['*/*', 'text/html', 'text/markdown']) {
      await proxy(req(`${ORIGIN}${path}`, accept));
    }

    const fetched = (global.fetch as jest.Mock).mock.calls.map(
      ([input]) => new URL(String(input)).origin
    );
    expect(fetched).not.toContain(ORIGIN);
  });

  test('/robots.txt passes straight through to the route that builds it', async () => {
    global.fetch = jest.fn() as unknown as typeof fetch;

    const res = await proxy(req(`${ORIGIN}/robots.txt`));

    // No fetch of any kind and no body of the proxy's own: the rewrite in
    // next.config.js hands the path to app/robots-policy.txt/route.ts.
    expect(global.fetch).not.toHaveBeenCalled();
    expect(res.headers.get('x-middleware-next')).toBe('1');
    expect(res.headers.get('content-type')).toBeNull();
  });
});
