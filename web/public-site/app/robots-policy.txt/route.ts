/**
 * robots.txt, served to the public as /robots.txt through the rewrite in
 * next.config.js (rules and text in lib/robots.ts).
 *
 * It must not live at app/robots.ts or app/robots.txt/. Next classifies a
 * route at that path as a metadata route by name, and its
 * `MetadataRoute.Robots` type cannot carry the Content-Signal line. The line
 * used to be appended by proxy.ts, which fetched this site's own public URL to
 * do it and failed on every production request. lib/robots.ts has the
 * measurements.
 */
import { buildRobotsTxt } from '@/lib/robots';

// The body changes only with a deploy, so it is built once, at build time.
export const dynamic = 'force-static';

export function GET() {
  // No Cache-Control here: for a prerendered route the catch-all rule in
  // next.config.js sets it, and a value given here is never sent.
  return new Response(buildRobotsTxt(), {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
}
