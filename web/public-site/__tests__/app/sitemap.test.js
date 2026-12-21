/**
 * @jest-environment node
 *
 * Sitemap Generation Tests
 *
 * Tests lib/sitemap.ts (the entries and their XML) and the
 * app/urlset.xml route handler that serves them as /sitemap.xml.
 * Verifies: Static pages, dynamic post/category/tag pages, error fallback
 *
 * The entries are read from static JSON on R2/CDN (posts/index.json,
 * categories.json, sitemap.json) instead of FastAPI.
 */

// Mock the logger module
jest.mock('@/lib/logger', () => ({
  __esModule: true,
  default: {
    log: jest.fn(),
    warn: jest.fn(),
    error: jest.fn(),
  },
}));

// Mock fetch globally
global.fetch = jest.fn();

// Reset modules before each test to re-evaluate env-dependent code
beforeEach(() => {
  jest.resetModules();
  global.fetch.mockReset();
  process.env.NEXT_PUBLIC_SITE_URL = 'https://example.com';
});

afterEach(() => {
  delete process.env.NEXT_PUBLIC_SITE_URL;
});

async function loadSitemap() {
  const mod = await import('../../lib/sitemap');
  return mod.buildSitemap;
}

/**
 * Helper: mock all 3 static JSON fetches (posts/index.json, categories.json, sitemap.json)
 */
function mockStaticJsonFetches({
  posts = [],
  categories = [],
  sitemapUrls = [],
} = {}) {
  global.fetch.mockImplementation((url) => {
    if (url.includes('/posts/index.json')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({
          posts,
          total: posts.length,
          exported_at: '2024-01-15T00:00:00Z',
        }),
      });
    }
    if (url.includes('/categories.json')) {
      return Promise.resolve({
        ok: true,
        json: async () => categories,
      });
    }
    if (url.includes('/sitemap.json')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({ urls: sitemapUrls }),
      });
    }
    return Promise.resolve({ ok: false });
  });
}

describe('sitemap()', () => {
  it('should always include static and legal pages', async () => {
    mockStaticJsonFetches();

    const sitemap = await loadSitemap();
    const result = await sitemap();

    const urls = result.map((entry) => entry.url);
    expect(urls).toContain('https://example.com');
    expect(urls).toContain('https://example.com/about');
    expect(urls).toContain('https://example.com/posts');
    expect(urls).toContain('https://example.com/archive/1');
    expect(urls).toContain('https://example.com/legal/privacy');
    expect(urls).toContain('https://example.com/legal/terms');
    expect(urls).toContain('https://example.com/legal/cookie-policy');
    expect(urls).toContain('https://example.com/legal/data-requests');
  });

  it('should include post URLs from static JSON response', async () => {
    mockStaticJsonFetches({
      posts: [
        { slug: 'first-post', updated_at: '2024-01-01' },
        { slug: 'second-post', published_at: '2024-02-01' },
      ],
    });

    const sitemap = await loadSitemap();
    const result = await sitemap();
    const urls = result.map((e) => e.url);

    expect(urls).toContain('https://example.com/posts/first-post');
    expect(urls).toContain('https://example.com/posts/second-post');
  });

  // Network errors propagate so Next.js ISR keeps the stale full sitemap
  // instead of replacing it with a static-only subset (#1319).
  it('should throw when fetch fails so ISR keeps the stale sitemap', async () => {
    global.fetch.mockRejectedValue(new Error('Network error'));

    const sitemap = await loadSitemap();
    await expect(sitemap()).rejects.toThrow('Network error');
  });

  it('should set priority=1 for the homepage', async () => {
    mockStaticJsonFetches();

    const sitemap = await loadSitemap();
    const result = await sitemap();
    const home = result.find((e) => e.url === 'https://example.com');

    expect(home.priority).toBe(1);
  });
});

/**
 * Dev diaries are noindex, so listing them here would ask the crawler to fetch
 * a page it is then told to discard.
 *
 * Measured 2026-09-02: 85 of 199 published posts (43%) were dev diaries, and
 * between them they had produced 92 Google impressions and ZERO clicks —
 * against ~43 impressions per canonical post. They stay reachable at
 * /dev-diary; they are simply not submitted for indexing.
 *
 * Pinned because the failure is silent: the filter keys on `niche_slug`, which
 * the posts table does NOT have — the static export derives it by joining
 * pipeline_tasks. If that join or field name changes, dev diaries quietly
 * return to the sitemap and nothing else breaks.
 */
describe('sitemap() — dev diary exclusion', () => {
  const devDiary = {
    slug: 'dev-diary-post',
    niche_slug: 'dev_diary',
    published_at: '2026-09-01T00:00:00Z',
  };
  const article = {
    slug: 'real-article',
    niche_slug: 'glad-labs',
    published_at: '2026-09-01T00:00:00Z',
  };

  it('omits dev_diary posts but keeps everything else', async () => {
    mockStaticJsonFetches({ posts: [devDiary, article] });

    const sitemap = await loadSitemap();
    const urls = (await sitemap()).map((e) => e.url);

    expect(urls).toContain('https://example.com/posts/real-article');
    expect(urls).not.toContain('https://example.com/posts/dev-diary-post');
  });

  it('keeps a post whose niche_slug is missing', async () => {
    // 53 published posts have no niche at all. Absence must not be read as
    // "dev diary" — that would silently deindex a third of the real site.
    mockStaticJsonFetches({
      posts: [{ slug: 'no-niche', published_at: '2026-09-01T00:00:00Z' }],
    });

    const sitemap = await loadSitemap();
    const urls = (await sitemap()).map((e) => e.url);

    expect(urls).toContain('https://example.com/posts/no-niche');
  });
});

describe('sitemapToXml()', () => {
  async function loadToXml() {
    return (await import('../../lib/sitemap')).sitemapToXml;
  }

  it('writes a sitemaps.org urlset with every field', async () => {
    const toXml = await loadToXml();
    const xml = toXml([
      {
        url: 'https://example.com/posts/a',
        lastModified: new Date('2026-12-20T14:00:00Z'),
        changeFrequency: 'weekly',
        priority: 0.7,
      },
    ]);

    expect(xml.startsWith('<?xml version="1.0" encoding="UTF-8"?>')).toBe(true);
    expect(xml).toContain(
      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    );
    expect(xml).toContain('<loc>https://example.com/posts/a</loc>');
    expect(xml).toContain('<lastmod>2026-12-20T14:00:00.000Z</lastmod>');
    expect(xml).toContain('<changefreq>weekly</changefreq>');
    expect(xml).toContain('<priority>0.7</priority>');
  });

  it('escapes XML metacharacters in a URL', async () => {
    const toXml = await loadToXml();
    const xml = toXml([{ url: 'https://example.com/tag/q&a<x>' }]);

    expect(xml).toContain(
      '<loc>https://example.com/tag/q&amp;a&lt;x&gt;</loc>'
    );
  });

  it('omits lastmod for a date that does not parse', async () => {
    // "Invalid Date" in one <lastmod> makes a crawler reject the whole file.
    const toXml = await loadToXml();
    const xml = toXml([
      { url: 'https://example.com/a', lastModified: new Date('not a date') },
    ]);

    expect(xml).toContain('<loc>https://example.com/a</loc>');
    expect(xml).not.toContain('lastmod');
    expect(xml).not.toContain('Invalid');
  });
});

/**
 * The sitemap is served by a route handler that is NOT at /sitemap.xml, behind
 * a rewrite. Next classifies anything at that path as a metadata route, and
 * Vercel deploys those as static files that never regenerate, so a post
 * published between deploys stayed out of the sitemap (lib/sitemap.ts).
 */
describe('GET /sitemap.xml', () => {
  it('serves the entries as XML with the hourly backstop', async () => {
    mockStaticJsonFetches({
      posts: [{ slug: 'first-post', published_at: '2026-12-20T14:00:00Z' }],
    });

    const route = await import('../../app/urlset.xml/route');
    const res = await route.GET();
    const body = await res.text();

    expect(route.revalidate).toBe(3600);
    expect(res.status).toBe(200);
    expect(res.headers.get('Content-Type')).toContain('application/xml');
    expect(body).toContain('<loc>https://example.com/posts/first-post</loc>');
    expect(body).toContain('<lastmod>2026-12-20T14:00:00.000Z</lastmod>');
  });

  it('throws on a fetch failure so the last good sitemap is kept', async () => {
    global.fetch.mockRejectedValue(new Error('Network error'));

    const route = await import('../../app/urlset.xml/route');
    await expect(route.GET()).rejects.toThrow('Network error');
  });

  it('is served from a path Next does not treat as a metadata route', () => {
    // Ask Next itself, so a change to its rule is caught here rather than as
    // a frozen sitemap in production. `next start` regenerates a metadata
    // route normally; only the deployed site shows the difference.
    const {
      isMetadataRoute,
    } = require('next/dist/lib/metadata/is-metadata-route');

    expect(isMetadataRoute('/sitemap.xml/route')).toBe(true);
    expect(isMetadataRoute('/urlset.xml/route')).toBe(false);
  });

  it('is reachable at /sitemap.xml through the rewrite', async () => {
    const resolved = require('../../next.config.js').default;
    const { beforeFiles } = await resolved.rewrites();

    expect(beforeFiles).toContainEqual({
      source: '/sitemap.xml',
      destination: '/urlset.xml',
    });
  });

  it('has nothing at app/sitemap.* to take the path back', () => {
    const fs = require('fs');
    const path = require('path');
    const appDir = path.join(__dirname, '..', '..', 'app');
    const shadows = fs
      .readdirSync(appDir)
      .filter((name) => /^sitemap\.(ts|tsx|js|jsx|xml)$/.test(name));

    expect(shadows).toEqual([]);
  });
});
