// Next.js 16 proxy (replaces the deprecated `middleware.ts` convention).
// Runs at the Vercel Edge before any page render.
//
// Responsibilities:
//  1. Markdown content negotiation — return text/markdown for blog posts when
//     the caller sends `Accept: text/markdown`.
//  2. 410 Gone for a post whose JSON has been pruned from R2.
//  3. Inject `Vary: Accept` on all responses so edge caches store separate
//     entries for markdown vs HTML consumers.
//
// The proxy must never fetch the site it is serving. In production that URL is
// the public host behind Cloudflare, which holds a cache lock on a URL while
// it fills its cache from the origin, so a fetch for the URL being served
// queues behind the request that is waiting on it. /robots.txt was built that
// way until 2026-12 and timed out on every production request measured; it is
// now a plain route (lib/robots.ts has the measurements, proxy.test.ts the
// guard). Everything fetched here comes from the R2 bucket (STATIC_URL).

import { NextRequest, NextResponse } from 'next/server';
import { STATIC_URL } from './lib/static-url';

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || 'https://www.gladlabs.io';

const POST_PATH = /^\/posts\/([^/]+)\/?$/;
// Distinct, edge-cacheable markdown URL: /posts/<slug>.md . Cloudflare's cache
// key ignores `Vary: Accept` (only Accept-Encoding is honored), so the markdown
// variant gets its OWN URL instead of content-negotiating on the HTML URL —
// otherwise an agent's `Accept: text/markdown` request poisons the shared cache
// and browsers get served raw markdown too (the 2026-06-29 incident).
const POST_MD_PATH = /^\/posts\/([^/]+)\.md$/;
const MD_CACHE = 'public, max-age=3600, stale-while-revalidate=86400';
// A rejected/deleted post keeps its /posts/<slug> URL, but its per-slug JSON is
// pruned from R2. The ISR route then renders not-found.tsx with a 200 (App-Router
// soft-404), which Google files as "Crawled - currently not indexed". Return an
// explicit 410 Gone so those URLs deindex cleanly. Short TTL so a re-published
// slug recovers within minutes. (SEO indexing audit, 2026-07-03.)
const GONE_CACHE = 'public, max-age=300';

export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const accept = request.headers.get('accept') ?? '';

  // ── Distinct cacheable markdown URL: /posts/<slug>.md ──────────────────
  const mdMatch = POST_MD_PATH.exec(pathname);
  if (mdMatch) {
    const slug = mdMatch[1];
    const post = await fetchPostJson(slug);
    if (post) {
      // Own cache key → safe to cache at the edge.
      return markdownResponse(postToMarkdown(post, slug), MD_CACHE);
    }
    // Unknown slug — fall through to normal 404 handling.
  }

  // ── Same-URL markdown negotiation (legacy clients) — NON-cacheable ─────
  // Back-compat for agents that send `Accept: text/markdown` to the HTML URL.
  // Served `no-store` so Cloudflare never caches it under the HTML key (CF
  // can't vary on Accept); agents wanting a cacheable copy use the
  // `/posts/<slug>.md` alternate advertised in the Link header.
  if (POST_PATH.test(pathname) && accept.includes('text/markdown')) {
    const slug = pathname.replace(/^\/posts\//, '').replace(/\/$/, '');
    const post = await fetchPostJson(slug);
    if (post) {
      const res = markdownResponse(postToMarkdown(post, slug), 'no-store');
      res.headers.set('Link', mdAlternateLink(slug));
      return res;
    }
    // Fall through — serve normal HTML page.
  }

  // ── Dead post slug → 410 Gone (never a soft-404 200) ──────────────────
  // Fires ONLY on a definitive R2 404 for the post JSON (see postIsGone);
  // transient errors fall through to the normal render so an R2 blip can't
  // 410 a live post. Skip the `.md` alternate — its own handler above already
  // dealt with it; here we'd only mis-probe `/posts/<slug>.md.json`.
  const deadCheck = POST_PATH.exec(pathname);
  if (
    deadCheck &&
    !pathname.endsWith('.md') &&
    (cannotBeASlug(deadCheck[1]) || (await postIsGone(deadCheck[1])))
  ) {
    return goneResponse();
  }

  // ── Pass through; inject Vary + advertise the markdown alternate ───────
  const response = NextResponse.next();
  response.headers.set('Vary', 'Accept');
  const postMatch = POST_PATH.exec(pathname);
  if (postMatch) {
    response.headers.set('Link', mdAlternateLink(postMatch[1]));
  }
  return response;
}

export const config = {
  matcher: [
    '/posts/:slug',
    '/((?!_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|gif|svg|ico|webp|avif)).*)',
  ],
};

// ---------------------------------------------------------------------------

function postToMarkdown(post: Record<string, unknown>, slug: string): string {
  const siteUrl = SITE_URL.replace(/\/$/, '');
  const title = String(post.title ?? slug);
  const date = String(post.date ?? post.published_at ?? '');
  const author = String(post.author ?? 'Glad Labs');
  const tags = Array.isArray(post.tags)
    ? (post.tags as string[]).join(', ')
    : String(post.tags ?? '');
  // The answer-first "In brief" summary leads when the post has one; the
  // excerpt (the post's own opening lines) otherwise.
  const summary = String(post.summary ?? '').trim();
  const excerpt = summary
    ? `**In brief:** ${summary}`
    : String(post.excerpt ?? '');
  const rawContent = String(
    post.content_markdown ??
      post.body_markdown ??
      post.content ??
      post.body ??
      ''
  );

  // Strip HTML tags when only HTML content is available.
  const content = rawContent.startsWith('<')
    ? rawContent
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/<\/p>/gi, '\n\n')
        .replace(/<\/h[1-6]>/gi, '\n\n')
        .replace(/<[^>]+>/g, '')
        .replace(/&nbsp;/g, ' ')
        .replace(/&amp;/g, '&')
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .trim()
    : rawContent;

  return [
    `# ${title}`,
    '',
    date ? `**Published:** ${date}` : '',
    author ? `**Author:** ${author}` : '',
    tags ? `**Tags:** ${tags}` : '',
    `**URL:** ${siteUrl}/posts/${slug}`,
    '',
    excerpt ? `> ${excerpt}` : '',
    '',
    content,
  ]
    .filter((line) => line !== undefined)
    .join('\n');
}

// `Link` header value advertising the cacheable markdown alternate so agents
// can discover the poison-safe `/posts/<slug>.md` URL.
function mdAlternateLink(slug: string): string {
  const siteUrl = SITE_URL.replace(/\/$/, '');
  return `<${siteUrl}/posts/${slug}.md>; rel="alternate"; type="text/markdown"`;
}

// Fetch a post's static JSON from R2. Returns null (caller falls through to the
// normal HTML page / 404) on any non-OK status, timeout, or network error.
async function fetchPostJson(
  slug: string
): Promise<Record<string, unknown> | null> {
  try {
    const upstream = await fetch(`${STATIC_URL}/posts/${slug}.json`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(5000),
    });
    if (upstream.ok) {
      return (await upstream.json()) as Record<string, unknown>;
    }
  } catch {
    // Swallow — caller serves the normal HTML page instead.
  }
  return null;
}

// No post has ever had an address like this, so there is nothing to look up.
// Slugs are ASCII words and dashes (66 characters at most, 2026-12-24), so an
// escape or a very long address is a broken or probing client. One with "%25"
// repeated for 3 kB reached storage, which refused it with something other than
// a 404, so it fell through to a server error and paged on 2026-12-24.
export function cannotBeASlug(slug: string): boolean {
  return slug.includes('%') || slug.length > 200;
}

// True ONLY when R2 definitively reports the post JSON is missing (HTTP 404).
// A non-404 status (200 live, 5xx outage) or any network/timeout error returns
// false, so a transient R2 problem never turns a live post into a 410 — that
// would tell Google to deindex it. Mirrors getPostBySlug's 404-vs-5xx split in
// lib/posts.ts. Uses HEAD to keep the hot HTML render path cheap. Exported for
// unit tests.
export async function postIsGone(slug: string): Promise<boolean> {
  try {
    const res = await fetch(`${STATIC_URL}/posts/${slug}.json`, {
      method: 'HEAD',
      signal: AbortSignal.timeout(2500),
    });
    return res.status === 404;
  } catch {
    return false;
  }
}

// 410 Gone for a removed post: noindex so crawlers drop it, short cache so a
// re-published slug recovers within GONE_CACHE's TTL.
function goneResponse(): NextResponse {
  const body =
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    '<meta name="robots" content="noindex">' +
    '<title>Gone — Glad Labs</title></head><body>' +
    '<h1>410 — This post is no longer available</h1>' +
    '<p>This article has been removed. Browse the ' +
    '<a href="/archive/1">archive</a> for current posts.</p>' +
    '</body></html>';
  return new NextResponse(body, {
    status: 410,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': GONE_CACHE,
      'X-Robots-Tag': 'noindex',
      Vary: 'Accept',
    },
  });
}

// Build a `text/markdown` response with the given Cache-Control. The distinct
// `/posts/<slug>.md` URL passes a cacheable value; the same-URL Accept
// negotiation passes `no-store` so it can never poison the HTML cache key.
function markdownResponse(md: string, cacheControl: string): NextResponse {
  return new NextResponse(md, {
    status: 200,
    headers: {
      'Content-Type': 'text/markdown; charset=utf-8',
      Vary: 'Accept',
      'Cache-Control': cacheControl,
      'x-markdown-tokens': String(md.length),
    },
  });
}
