/**
 * /sitemap.xml — every indexable URL on the site (lib/sitemap.ts).
 *
 * A route handler rather than Next's `app/sitemap.ts` metadata file, which
 * Vercel served unchanged from one deploy to the next; lib/sitemap.ts has the
 * measurements.
 */
import { buildSitemap, sitemapToXml } from '@/lib/sitemap';

// Time-based ISR backstop (1h), like the feeds and /llms.txt. On-demand
// revalidateTag('posts') on publish is primary: the three index fetches carry
// that tag. This floor refreshes the sitemap if a publish path skips it
// (poindexter#575).
export const revalidate = 3600;

export async function GET() {
  // buildSitemap throws when the bucket answers 5xx. Let it: a failed
  // regeneration keeps the last good sitemap, where a caught error would
  // replace it with a static-pages-only one (#1319).
  const entries = await buildSitemap();
  return new Response(sitemapToXml(entries), {
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
      'Cache-Control': 'public, max-age=3600, stale-while-revalidate=86400',
    },
  });
}
