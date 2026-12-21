/**
 * @jest-environment node
 *
 * robots.txt
 *
 * Tests lib/robots.ts (the rules and the text) and the
 * app/robots-policy.txt route handler that serves it as /robots.txt.
 *
 * The file used to be Next's app/robots.ts with a Content-Signal line appended
 * by proxy.ts, which fetched its own public URL to read the metadata route's
 * output. In production that fetch went back through Cloudflare, which was
 * still holding the cache lock for the outer request, so it timed out and the
 * proxy served the file without the line (lib/robots.ts has the measurements).
 * The tests at the end pin the shape that replaced it.
 */

const fs = require('fs');
const path = require('path');

const originalEnv = process.env;

beforeEach(() => {
  jest.resetModules();
  process.env = { ...originalEnv };
  process.env.NEXT_PUBLIC_SITE_URL = 'https://example.com';
});

afterAll(() => {
  process.env = originalEnv;
});

async function loadRobots() {
  return import('../../lib/robots');
}

/** The lines of one `User-Agent` group, by the agent it names. */
function groupLines(text, userAgent) {
  const groups = text.split(/\n\s*\n/);
  const group = groups.find((block) =>
    block.split('\n').some((line) => line.trim() === `User-Agent: ${userAgent}`)
  );
  return group ? group.split('\n').map((line) => line.trim()) : null;
}

describe('ROBOTS_GROUPS', () => {
  it('allows / for the default user-agent', async () => {
    const { ROBOTS_GROUPS } = await loadRobots();

    const defaultRule = ROBOTS_GROUPS.find((r) => r.userAgent === '*');
    expect(defaultRule).toBeDefined();
    expect(defaultRule.allow).toEqual(['/']);
  });

  it('disallows /api/, /admin/, /private/ for the default UA', async () => {
    const { ROBOTS_GROUPS } = await loadRobots();

    const defaultRule = ROBOTS_GROUPS.find((r) => r.userAgent === '*');
    expect(defaultRule.disallow).toEqual(['/api/', '/admin/', '/private/']);
  });

  it('does NOT disallow /_next/ — Google needs the CSS/JS there to render', async () => {
    // Blocking /_next/ walls Google off from the CSS/JS it uses to render
    // pages, and those assets were the bulk of the "Blocked by robots.txt"
    // entries in Search Console (SEO indexing audit, 2026-06-04).
    const { ROBOTS_GROUPS } = await loadRobots();

    const defaultRule = ROBOTS_GROUPS.find((r) => r.userAgent === '*');
    expect(defaultRule.disallow).not.toContain('/_next/');
  });

  it('does NOT disallow /.well-known/ — agent discovery bots need api-catalog, mcp, and agent-skills', async () => {
    // Blocking /.well-known/ prevents agent-discovery crawlers from reaching
    // /.well-known/api-catalog, /.well-known/mcp/server-card.json, and
    // /.well-known/agent-skills/index.json, breaking the RFC 9727 / SEP-1649
    // agent-readiness surface.
    const { ROBOTS_GROUPS } = await loadRobots();

    const defaultRule = ROBOTS_GROUPS.find((r) => r.userAgent === '*');
    expect(defaultRule.disallow).not.toContain('/.well-known/');
  });

  it('blocks DotBot and leaves AhrefsBot/SemrushBot alone', async () => {
    const { ROBOTS_GROUPS } = await loadRobots();

    // DotBot is blocked (aggressive scraper)
    const dotbot = ROBOTS_GROUPS.find((r) => r.userAgent === 'DotBot');
    expect(dotbot).toBeDefined();
    expect(dotbot.disallow).toEqual(['/']);

    // AhrefsBot and SemrushBot are intentionally NOT blocked (needed for SEO
    // backlink analysis)
    expect(
      ROBOTS_GROUPS.find((r) => r.userAgent === 'AhrefsBot')
    ).toBeUndefined();
    expect(
      ROBOTS_GROUPS.find((r) => r.userAgent === 'SemrushBot')
    ).toBeUndefined();
  });
});

describe('buildRobotsTxt()', () => {
  it('declares the Content-Signal inside the default group', async () => {
    // gladlabs.io is the funnel for Poindexter: models training on it and
    // answer engines grounding on it are distribution, so the site says yes
    // to all three signals. A signal is a rule of the group it sits in, so it
    // belongs with `User-Agent: *`. It used to be appended after the DotBot
    // group and the Sitemap line, where a group-scoped parser reads it as
    // DotBot's.
    const { buildRobotsTxt } = await loadRobots();

    const lines = groupLines(buildRobotsTxt(), '*');
    expect(lines).toContain(
      'Content-Signal: ai-train=yes, search=yes, ai-input=yes'
    );
    expect(groupLines(buildRobotsTxt(), 'DotBot')).toEqual([
      'User-Agent: DotBot',
      'Disallow: /',
    ]);
  });

  it('declares the signal exactly once', async () => {
    const { buildRobotsTxt } = await loadRobots();

    expect(buildRobotsTxt().match(/^Content-Signal:/gim)).toHaveLength(1);
  });

  it('writes every rule of the default group', async () => {
    const { buildRobotsTxt } = await loadRobots();

    const lines = groupLines(buildRobotsTxt(), '*');
    expect(lines).toContain('Allow: /');
    expect(lines).toContain('Disallow: /api/');
    expect(lines).toContain('Disallow: /admin/');
    expect(lines).toContain('Disallow: /private/');
  });

  it('names the sitemap', async () => {
    const { buildRobotsTxt } = await loadRobots();

    expect(buildRobotsTxt()).toContain(
      '\nSitemap: https://example.com/sitemap.xml\n'
    );
  });

  it('strips a trailing slash from SITE_URL', async () => {
    process.env.NEXT_PUBLIC_SITE_URL = 'https://example.com/';
    const { buildRobotsTxt } = await loadRobots();

    expect(buildRobotsTxt()).toContain(
      'Sitemap: https://example.com/sitemap.xml'
    );
  });

  it('falls back to www.gladlabs.io when SITE_URL is unset', async () => {
    delete process.env.NEXT_PUBLIC_SITE_URL;
    const { buildRobotsTxt } = await loadRobots();

    expect(buildRobotsTxt()).toContain(
      'Sitemap: https://www.gladlabs.io/sitemap.xml'
    );
  });

  it('holds only comments, blank lines and `Field: value` lines', async () => {
    // One malformed line can make a strict parser drop the rest of the file.
    const { buildRobotsTxt } = await loadRobots();
    const text = buildRobotsTxt();

    expect(text.endsWith('\n')).toBe(true);
    for (const line of text.trimEnd().split('\n')) {
      expect(line).toMatch(/^(#.*|[A-Za-z-]+: \S.*|)$/);
    }
  });
});

/**
 * robots.txt is served by a route handler that is NOT at /robots.txt, behind a
 * rewrite, with the whole body built in one place. Nothing is appended at
 * request time, so there is no path on which the file is served without its
 * Content-Signal line.
 */
describe('GET /robots.txt', () => {
  it('serves the full text, signal included, as plain text', async () => {
    const route = await import('../../app/robots-policy.txt/route');
    const { buildRobotsTxt } = await loadRobots();
    const res = route.GET();
    const body = await res.text();

    expect(res.status).toBe(200);
    expect(res.headers.get('Content-Type')).toBe('text/plain; charset=utf-8');
    expect(body).toBe(buildRobotsTxt());
    expect(body).toContain(
      'Content-Signal: ai-train=yes, search=yes, ai-input=yes'
    );
  });

  it('is built once, at build time', async () => {
    // Nothing in the body changes between deploys, and a static route cannot
    // fail at request time.
    const route = await import('../../app/robots-policy.txt/route');

    expect(route.dynamic).toBe('force-static');
  });

  it('is served from a path Next does not treat as a metadata route', () => {
    // A route at /robots.txt is Next's metadata route by name, and its type
    // (MetadataRoute.Robots) has no field for a Content-Signal line. Ask Next
    // itself, so a change to its rule is caught here.
    const {
      isMetadataRoute,
    } = require('next/dist/lib/metadata/is-metadata-route');

    expect(isMetadataRoute('/robots.txt/route')).toBe(true);
    expect(isMetadataRoute('/robots-policy.txt/route')).toBe(false);
  });

  it('is reachable at /robots.txt through the rewrite', async () => {
    const resolved = require('../../next.config.js').default;
    const { beforeFiles } = await resolved.rewrites();

    expect(beforeFiles).toContainEqual({
      source: '/robots.txt',
      destination: '/robots-policy.txt',
    });
  });

  it('has nothing at app/robots.* or public/robots.txt to take the path back', () => {
    // app/robots.ts would be served instead of the handler wherever the
    // rewrite is skipped, and it cannot carry the signal. That second,
    // incomplete copy is what production was found serving on 2026-12-21.
    const root = path.join(__dirname, '..', '..');
    const shadows = fs
      .readdirSync(path.join(root, 'app'))
      .filter((name) => /^robots(\.(ts|tsx|js|jsx|txt))?$/.test(name));

    expect(shadows).toEqual([]);
    expect(fs.existsSync(path.join(root, 'public', 'robots.txt'))).toBe(false);
  });
});
