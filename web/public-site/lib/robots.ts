import { SITE_URL } from '@/lib/site.config';

/**
 * robots.txt: its rules and its text. Served by
 * `app/robots-policy.txt/route.ts`, which next.config.js rewrites
 * `/robots.txt` to.
 *
 * The whole file is built here, Content-Signal line included, and nothing is
 * added to it at request time. It used to be two pieces: `app/robots.ts`
 * (Next's metadata route, whose `MetadataRoute.Robots` type has no field for a
 * custom directive) and `proxy.ts`, which fetched its own `request.url`, read
 * the metadata route's output and appended the line. Any failure of that fetch
 * fell through a bare `catch {}` to the file without the line.
 *
 * In production it failed on every request. `request.url` is the public host,
 * which is behind Cloudflare, and Cloudflare holds a cache lock on a URL while
 * it fills its cache from the origin. The proxy's fetch for /robots.txt asked
 * Cloudflare for the URL Cloudflare was already waiting on, so it queued behind
 * the request that was waiting for it, until the proxy's 3 s timeout.
 *
 * Measured on www.gladlabs.io, 2026-12-21:
 *  - Through Cloudflare: 155 bytes, no Content-Signal, 3.19 s every time,
 *    against 0.2 s with the proxy's own bypass header set. The response
 *    carried the proxy's `Vary: Accept`, so the proxy ran and fell through.
 *  - A second request for the same URL, sent while the first was in flight and
 *    with the bypass header (so the origin answers it in 0.2 s), waited 2.96 s:
 *    it was released when the first finished. For a different URL: 0.18 s.
 *  - Straight to Vercel with the same Host, so no Cloudflare in front of the
 *    outer request and no lock held: 553 bytes with the line, 0.3 s.
 *  - A POST through Cloudflare, which it does not cache and so does not lock,
 *    while the proxy's inner fetch is still a GET: 553 bytes with the line.
 * Previews and `next start` have no Cloudflare in front, so both were
 * correct, and the proxy's unit test mocked `fetch`. The append dated from
 * 2026-06-11 (#1404); nothing had checked it in production, so how long it
 * had been failing there is not known. It also cost every crawler whose
 * request missed Cloudflare's cache three seconds.
 *
 * So: no code in this site fetches the site (proxy.test.ts pins that), and the
 * route is a plain handler at a path Next does not treat as a metadata route,
 * which has no second copy of the file to fall back to.
 */

/** One `User-Agent` group. */
export interface RobotsGroup {
  userAgent: string;
  allow?: string[];
  disallow?: string[];
}

/**
 * Content Signals (https://contentsignals.org/, draft-romm-aipref-
 * contentsignals). gladlabs.io is the funnel for Poindexter: a model that
 * trained on it and an answer engine that grounds on it are distribution, so
 * the site says yes to all three.
 */
export const CONTENT_SIGNAL = 'ai-train=yes, search=yes, ai-input=yes';

export const ROBOTS_GROUPS: RobotsGroup[] = [
  {
    userAgent: '*',
    allow: ['/'],
    // Do NOT disallow /_next/ — Google must fetch the CSS/JS under
    // /_next/static to render pages for full-render indexing.
    //
    // Do NOT disallow /.well-known/ — agent discovery bots need access to
    // /.well-known/api-catalog, /.well-known/agent-skills/, and
    // /.well-known/mcp/ to discover this site's capabilities. Blocking it
    // here would prevent well-behaved agents from reading those endpoints.
    disallow: ['/api/', '/admin/', '/private/'],
  },
  {
    // Block aggressive scrapers that don't contribute to SEO
    userAgent: 'DotBot',
    disallow: ['/'],
  },
];

const SIGNAL_COMMENT = [
  '# Content Signals (https://contentsignals.org/)',
  '# search=yes — public blog; search-engine indexing is welcome.',
  '# ai-train=yes — training on this content is welcome. The blog is',
  '#   the Glad Labs public knowledge base; models knowing it is',
  '#   distribution, not leakage.',
  '# ai-input=yes — RAG / grounding welcome; please cite the source.',
];

function groupToLines(group: RobotsGroup): string[] {
  const lines = [`User-Agent: ${group.userAgent}`];
  // A signal is a rule of the group it sits in, like Allow and Disallow, so
  // the site-wide one goes in the `*` group. Appended after the last group, as
  // it was, a group-scoped parser reads it as DotBot's.
  if (group.userAgent === '*') {
    lines.push(`Content-Signal: ${CONTENT_SIGNAL}`);
  }
  for (const path of group.allow ?? []) lines.push(`Allow: ${path}`);
  for (const path of group.disallow ?? []) lines.push(`Disallow: ${path}`);
  return lines;
}

/** The complete robots.txt body. */
export function buildRobotsTxt(): string {
  const baseUrl = SITE_URL.replace(/\/$/, '');
  const blocks = [
    SIGNAL_COMMENT,
    ...ROBOTS_GROUPS.map(groupToLines),
    [`Sitemap: ${baseUrl}/sitemap.xml`],
  ];
  return blocks.map((block) => block.join('\n')).join('\n\n') + '\n';
}
