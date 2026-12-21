import * as Sentry from '@sentry/nextjs';
import type { MetadataRoute } from 'next';
import { SITE_URL } from '@/lib/site.config';
import { STATIC_URL } from '@/lib/static-url';

/**
 * The sitemap's entries and their XML form. Served by
 * `app/urlset.xml/route.ts`, which next.config.js rewrites `/sitemap.xml` to.
 *
 * The route is deliberately NOT at `/sitemap.xml`. Next decides what is a
 * metadata route from the path alone (`isMetadataRoute('/sitemap.xml/route')`
 * is true for a plain route handler as much as for `app/sitemap.ts`), and
 * Vercel deploys a metadata route as a static file. It is built once per
 * deploy and never regenerated: `export const revalidate` and the publish-time
 * `revalidateTag('posts')` are both ignored, so a post published between
 * deploys stayed out of the sitemap until the next one.
 *
 * Measured on Vercel, 2026-12-20/21. As `app/sitemap.ts`: `age: 26198` against
 * a one-hour revalidate, three revalidateTag calls ignored. Moved to a route
 * handler at the same path (stack#4721): still build-time content two hours
 * on, served with `content-disposition: inline; filename="sitemap.xml"` like
 * the static robots.txt. A preview with a 60 s revalidate then ran the same
 * handler at `/sitemap.xml`, at `/urlset.xml` and behind a rewrite: only the
 * first stayed frozen. `next start` regenerates all three, so a local build
 * cannot show this.
 */

/**
 * Type definitions for sitemap content
 */
interface Post {
  slug: string;
  updated_at?: string;
  published_at?: string;
  // Legacy camelCase variants (in case API format changes)
  updatedAt?: string;
  publishedAt?: string;
  // Derived by the static export (posts has no such column — it joins
  // pipeline_tasks). Used to keep noindexed dev diaries out of the sitemap.
  niche_slug?: string;
}

interface Category {
  slug: string;
}

interface Tag {
  slug: string;
}

/**
 * Reads from static JSON on R2/CDN — no API server needed.
 * Indexes all published posts, categories, and tags.
 */

async function fetchPublishedContent() {
  // Fetch posts, categories, and sitemap data in parallel.
  // Tag-based cache — all three JSON blobs are regenerated on publish, so
  // they share the 'posts' tag and get killed by revalidateTag('posts')
  // instead of waiting out a 300s TTL (#967).
  const [postsRes, categoriesRes, sitemapRes] = await Promise.all([
    fetch(`${STATIC_URL}/posts/index.json`, {
      next: { tags: ['posts', 'post-index'] },
    }),
    fetch(`${STATIC_URL}/categories.json`, {
      next: { tags: ['posts', 'post-index'] },
    }),
    fetch(`${STATIC_URL}/sitemap.json`, {
      next: { tags: ['posts', 'post-index'] },
    }),
  ]);

  // For each response: throw on 5xx (ISR keeps stale sitemap), empty on 404.
  function assertOkOrEmpty(res: Response, label: string): boolean {
    if (res.ok) return true;
    if (res.status === 404) return false;
    const err = new Error(
      `fetchPublishedContent(${label}): R2 returned ${res.status} ${res.statusText}`
    );
    Sentry.captureException(err);
    throw err;
  }

  const allPosts: Post[] = assertOkOrEmpty(postsRes, 'posts/index.json')
    ? (await postsRes.json()).posts || []
    : [];

  let allCategories: Category[] = [];
  if (assertOkOrEmpty(categoriesRes, 'categories.json')) {
    const catData = await categoriesRes.json();
    allCategories = catData.categories || catData || [];
  }

  // Extract unique tags from sitemap.json tag URLs, or fall back to empty.
  let allTags: Tag[] = [];
  if (assertOkOrEmpty(sitemapRes, 'sitemap.json')) {
    const sitemapData = await sitemapRes.json();
    const urls: { loc: string }[] = sitemapData.urls || sitemapData || [];
    allTags = urls
      .filter((u) => u.loc && u.loc.includes('/tag/'))
      .map((u) => {
        const slug = u.loc.split('/tag/').pop()?.replace(/\/$/, '') || '';
        return { slug };
      })
      .filter((t) => t.slug);
  }

  return { allPosts, allCategories, allTags };
}

export async function buildSitemap(): Promise<MetadataRoute.Sitemap> {
  const baseUrl = SITE_URL;
  const { allPosts, allCategories, allTags } = await fetchPublishedContent();

  // Static pages
  const staticPages: MetadataRoute.Sitemap = [
    {
      url: baseUrl,
      lastModified: new Date(),
      changeFrequency: 'daily',
      priority: 1,
    },
    {
      url: `${baseUrl}/about`,
      lastModified: new Date(),
      changeFrequency: 'monthly',
      priority: 0.5,
    },
    {
      url: `${baseUrl}/posts`,
      lastModified: new Date(),
      changeFrequency: 'daily',
      priority: 0.8,
    },
    {
      url: `${baseUrl}/archive/1`,
      lastModified: new Date(),
      changeFrequency: 'daily',
      priority: 0.8,
    },
    {
      url: `${baseUrl}/dev-diary`,
      lastModified: new Date(),
      changeFrequency: 'daily',
      priority: 0.7,
    },
  ];

  // Legal pages
  const legalPages: MetadataRoute.Sitemap = [
    {
      url: `${baseUrl}/legal/privacy`,
      lastModified: new Date(),
      changeFrequency: 'yearly',
      priority: 0.3,
    },
    {
      url: `${baseUrl}/legal/terms`,
      lastModified: new Date(),
      changeFrequency: 'yearly',
      priority: 0.3,
    },
    {
      url: `${baseUrl}/legal/cookie-policy`,
      lastModified: new Date(),
      changeFrequency: 'yearly',
      priority: 0.3,
    },
    {
      url: `${baseUrl}/legal/data-requests`,
      lastModified: new Date(),
      changeFrequency: 'yearly',
      priority: 0.3,
    },
  ];

  // Blog posts — API returns snake_case fields (updated_at, published_at).
  //
  // Dev diaries are excluded: they carry `noindex` (see posts/[slug]/page.tsx),
  // and listing a noindexed URL in the sitemap asks the crawler to fetch a page
  // it is then told to discard. Measured 2026-09-02: 85 of 199 posts, 92 Google
  // impressions, 0 clicks. They stay reachable at /dev-diary.
  const postPages: MetadataRoute.Sitemap = (allPosts || [])
    .filter((post: Post) => post.niche_slug !== 'dev_diary')
    .map((post: Post) => ({
      url: `${baseUrl}/posts/${post.slug}`,
      lastModified:
        post.updated_at || post.updatedAt
          ? new Date((post.updated_at || post.updatedAt)!)
          : new Date(post.published_at || post.publishedAt || new Date()),
      changeFrequency: 'weekly' as const,
      priority: 0.7,
    }));

  // Category pages
  const categoryPages: MetadataRoute.Sitemap = (allCategories || []).map(
    (category: Category) => ({
      url: `${baseUrl}/category/${category.slug}`,
      lastModified: new Date(),
      changeFrequency: 'weekly' as const,
      priority: 0.7,
    })
  );

  // Tag pages
  const tagPages: MetadataRoute.Sitemap = (allTags || []).map((tag: Tag) => ({
    url: `${baseUrl}/tag/${tag.slug}`,
    lastModified: new Date(),
    changeFrequency: 'weekly' as const,
    priority: 0.6,
  }));

  return [
    ...staticPages,
    ...legalPages,
    ...postPages,
    ...categoryPages,
    ...tagPages,
  ];
}

function xmlEscape(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

/**
 * Serialise sitemap entries as a sitemaps.org 0.9 `<urlset>`. An entry whose
 * date does not parse is written without a `<lastmod>` rather than as
 * "Invalid Date", which makes a crawler reject the whole file.
 */
export function sitemapToXml(entries: MetadataRoute.Sitemap): string {
  const urls = entries
    .map((entry) => {
      const parts = [`<loc>${xmlEscape(entry.url)}</loc>`];
      if (entry.lastModified) {
        const date = new Date(entry.lastModified);
        if (!Number.isNaN(date.getTime())) {
          parts.push(`<lastmod>${date.toISOString()}</lastmod>`);
        }
      }
      if (entry.changeFrequency) {
        parts.push(`<changefreq>${entry.changeFrequency}</changefreq>`);
      }
      if (typeof entry.priority === 'number') {
        parts.push(`<priority>${entry.priority}</priority>`);
      }
      return `<url>\n${parts.join('\n')}\n</url>`;
    })
    .join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
}
