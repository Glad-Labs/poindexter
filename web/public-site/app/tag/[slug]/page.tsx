import type { Metadata } from 'next';
import Link from 'next/link';
import Image from 'next/image';
import logger from '@/lib/logger';
import { Button, Card, Display, Eyebrow } from '@glad-labs/brand';

import { getAllPublishedPosts, postFeaturedImage } from '@/lib/posts';
import { SITE_NAME, SITE_URL } from '@/lib/site.config';
import { SITE_IMAGE, siteOgImage } from '@/lib/site-image';
import { STATIC_URL } from '@/lib/static-url';

interface Post {
  id: string;
  title: string;
  slug: string;
  excerpt?: string;
  cover_image_url?: string;
  featured_image_url?: string;
  published_at?: string;
  created_at: string;
  view_count: number;
  tags?: string[];
}

async function getTagPosts(tag: string): Promise<Post[]> {
  try {
    const allPosts = await getAllPublishedPosts();
    return allPosts.filter(
      (p) =>
        Array.isArray((p as Post).tags) &&
        (p as Post).tags!.some((t) => t.toLowerCase() === tag.toLowerCase())
    ) as Post[];
  } catch (error) {
    logger.error(`Error fetching posts for tag "${tag}":`, error);
    return [];
  }
}

// Bounded lifetime for copies of this page in caches in front of Vercel. See
// the note on `revalidate` in app/posts/[slug]/page.tsx.
export const revalidate = 3600;

export async function generateStaticParams() {
  try {
    const response = await fetch(`${STATIC_URL}/sitemap.json`, {
      // Tag-based cache — sitemap.json is regenerated alongside the post
      // index on publish, so it shares the 'posts' tag (#967).
      next: { tags: ['posts', 'post-index'] },
    });
    if (!response.ok) return [];
    const data = await response.json();
    const urls: { loc: string }[] = data.urls || data || [];
    return urls
      .filter((u) => u.loc && u.loc.includes('/tag/'))
      .map((u) => {
        const slug = u.loc.split('/tag/').pop()?.replace(/\/$/, '') || '';
        return { slug };
      })
      .filter((t) => t.slug);
  } catch {
    return [];
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const tag = decodeURIComponent(slug);
  const title = `#${tag} Articles | ${SITE_NAME}`;
  const description = `Browse all articles tagged with "${tag}" on ${SITE_NAME}.`;

  return {
    title,
    description,
    alternates: { canonical: `${SITE_URL}/tag/${slug}` },
    openGraph: {
      title,
      description,
      type: 'website',
      url: `${SITE_URL}/tag/${slug}`,
      images: [siteOgImage(`Articles tagged ${tag} on ${SITE_NAME}`)],
    },
    twitter: {
      card: 'summary_large_image',
      title,
      description,
      images: [SITE_IMAGE.url],
    },
  };
}

export default async function TagPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const tag = decodeURIComponent(slug);
  const posts = await getTagPosts(tag);

  return (
    <div className="gl-atmosphere min-h-screen">
      {/* Header — E3 eyebrow + display + body */}
      <section className="relative pt-20 pb-12 md:pt-32 md:pb-16 px-4 sm:px-6 lg:px-8">
        <div className="container mx-auto max-w-5xl">
          <Eyebrow>GLAD LABS · TAG</Eyebrow>
          <Display xl>
            #<Display.Accent>{tag}</Display.Accent>
          </Display>
          <p className="gl-body gl-body--lg mt-4 max-w-2xl">
            {posts.length} article{posts.length !== 1 ? 's' : ''} tagged{' '}
            <span className="gl-mono gl-mono--accent gl-mono--upper">
              {tag}
            </span>
            .
          </p>
          <div className="mt-6">
            <Button as={Link} href="/archive/1" variant="ghost">
              ← All articles
            </Button>
          </div>
        </div>
      </section>

      {/* Content */}
      <section className="px-4 sm:px-6 lg:px-8 pb-20">
        <div className="container mx-auto max-w-6xl">
          {posts.length === 0 ? (
            <Card accent="amber" className="text-center py-12">
              <Card.Meta>NO ARTICLES FOUND</Card.Meta>
              <h2 className="gl-h2 mt-2">Nothing tagged #{tag} yet.</h2>
              <p className="gl-body mt-3 max-w-md mx-auto">
                New articles land here as the pipeline ships them. Check back
                soon.
              </p>
              <div className="mt-6 flex justify-center">
                <Button as={Link} href="/archive/1" variant="secondary">
                  Browse all articles
                </Button>
              </div>
            </Card>
          ) : (
            <>
              {/* Section heading for the card grid — visually hidden, keeps the
                  card <h3> titles from skipping h1 -> h3 (#974). */}
              <h2 className="sr-only">Articles tagged {tag}</h2>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                {posts.map((post) => {
                  const imageUrl = postFeaturedImage(post);
                  const publishDate = post.published_at || post.created_at;
                  return (
                    <Card
                      key={post.id}
                      className="group flex flex-col h-full overflow-hidden p-0"
                    >
                      {imageUrl && (
                        <div className="relative w-full aspect-video overflow-hidden bg-[var(--gl-surface)]">
                          <Image
                            src={imageUrl}
                            alt={post.title}
                            fill
                            className="object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                            sizes="(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 33vw"
                          />
                        </div>
                      )}
                      <div className="flex flex-col justify-between flex-1 p-6">
                        <div>
                          <Card.Meta>
                            <time dateTime={publishDate}>
                              {new Date(publishDate).toLocaleDateString(
                                'en-US',
                                {
                                  year: 'numeric',
                                  month: 'short',
                                  day: 'numeric',
                                }
                              )}
                            </time>
                            {post.view_count > 0 ? (
                              <>
                                <span aria-hidden> · </span>
                                <span>{post.view_count} views</span>
                              </>
                            ) : null}
                          </Card.Meta>
                          <Card.Title>
                            <Link
                              href={`/posts/${post.slug}`}
                              className="hover:text-[color:var(--gl-cyan)] transition-colors"
                            >
                              {post.title}
                            </Link>
                          </Card.Title>
                          {post.excerpt ? (
                            <Card.Body className="line-clamp-3 mt-2">
                              {post.excerpt}
                            </Card.Body>
                          ) : null}
                        </div>
                        <div className="pt-4 mt-4 border-t border-[color:var(--gl-hairline)]">
                          <Link
                            href={`/posts/${post.slug}`}
                            className="gl-mono gl-mono--accent gl-mono--upper inline-flex items-center gap-2 hover:opacity-80 transition-opacity"
                            aria-hidden="true"
                            tabIndex={-1}
                          >
                            Read article
                            <span aria-hidden>→</span>
                          </Link>
                        </div>
                      </div>
                    </Card>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </section>
    </div>
  );
}
