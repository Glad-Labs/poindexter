/**
 * Every route that renders stored content must say how long a copy may live.
 *
 * Cloudflare sits in front of Vercel, and some responses reach it carrying
 * Next's own `s-maxage`, which is the route's `revalidate`: a year when the
 * route declares none. On 2026-12-22 Cloudflare held 64 of 147 post pages
 * with `s-maxage=31536000`, so an edit reached Vercel and no reader, while
 * the home page (revalidate 3600) turned over hourly.
 * `app/posts/[slug]/page.tsx` was the one content page without a lifetime.
 *
 * The route list is found by reading the app directory, not typed here, so a
 * new content route is covered the day it is added.
 */
import fs from 'node:fs';
import path from 'node:path';

const APP = path.join(__dirname, '..', 'app');
const MAX_SECONDS = 24 * 60 * 60;

// What marks a route as rendering stored content.
const READS_CONTENT = /lib\/(posts|sitemap)['"]|STATIC_URL|next:\s*\{\s*tags/;

function routeFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return routeFiles(full);
    return /^(page|route)\.(js|jsx|ts|tsx)$/.test(entry.name) ? [full] : [];
  });
}

const rel = (file) => path.relative(APP, file).split(path.sep).join('/');

const contentRoutes = routeFiles(APP)
  // Request handlers under app/api answer per request and set their own
  // Cache-Control; they are never prerendered.
  .filter((file) => !rel(file).startsWith('api/'))
  // A client component is a static shell that fetches its data in the browser
  // (the search page); it prerenders no stored content and cannot carry
  // route segment config.
  .filter(
    (file) => !/^\s*['"]use client['"]/.test(fs.readFileSync(file, 'utf8'))
  )
  .filter((file) => READS_CONTENT.test(fs.readFileSync(file, 'utf8')));

describe('content routes declare a bounded lifetime', () => {
  it('finds the routes this guard exists for', () => {
    const found = contentRoutes.map(rel);
    expect(found).toEqual(
      expect.arrayContaining([
        'page.js',
        'posts/page.tsx',
        'posts/[slug]/page.tsx',
        'category/[slug]/page.tsx',
        'tag/[slug]/page.tsx',
        'author/[id]/page.tsx',
        'feed.xml/route.ts',
        'urlset.xml/route.ts',
      ])
    );
    expect(found.length).toBeGreaterThanOrEqual(12);
  });

  it.each(contentRoutes.map((file) => [rel(file), file]))(
    '%s',
    (_name, file) => {
      const source = fs.readFileSync(file, 'utf8');
      const match = source.match(/^export const revalidate = (\d+);/m);
      expect(match).not.toBeNull();
      const seconds = Number(match[1]);
      expect(seconds).toBeGreaterThan(0);
      expect(seconds).toBeLessThanOrEqual(MAX_SECONDS);
    }
  );
});
