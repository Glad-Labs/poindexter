import React from 'react';
import { render, screen } from '@testing-library/react';

jest.mock('@sentry/nextjs', () => ({
  captureException: jest.fn(),
}));

const mockReferrals = [
  {
    code: 'mercury',
    name: 'Mercury',
    description: 'Business banking we use daily.',
    category: 'service',
  },
  {
    code: 'prime-gaming',
    name: 'Prime Gaming',
    description: 'Free games every month with Prime.',
    category: 'product',
  },
];

beforeEach(() => {
  global.fetch = jest.fn(() =>
    Promise.resolve({
      ok: true,
      json: () => Promise.resolve(mockReferrals),
    })
  );
});

afterEach(() => {
  jest.restoreAllMocks();
});

let ReferralsPage;
beforeAll(async () => {
  const mod = await import('../page');
  ReferralsPage = mod.default;
});

describe('Referrals Page (/referrals)', () => {
  const renderPage = async () => {
    const jsx = await ReferralsPage();
    return render(jsx);
  };

  test('renders page heading', async () => {
    await renderPage();
    const headings = screen.getAllByText(/referrals/i);
    expect(headings.length).toBeGreaterThan(0);
  });

  test('renders service and product section headings', async () => {
    await renderPage();
    expect(screen.getByText('Tools & Services')).toBeInTheDocument();
    expect(screen.getByText('Amazon Picks')).toBeInTheDocument();
  });

  test('renders each referral name and description', async () => {
    await renderPage();
    expect(screen.getByText('Mercury')).toBeInTheDocument();
    expect(
      screen.getByText('Business banking we use daily.')
    ).toBeInTheDocument();
    expect(screen.getByText('Prime Gaming')).toBeInTheDocument();
  });

  test('CTA links point at /go/<code>', async () => {
    await renderPage();
    const ctaLinks = screen
      .getAllByRole('link')
      .filter((a) => a.getAttribute('href')?.startsWith('/go/'));
    expect(ctaLinks.length).toBe(2);
    expect(ctaLinks.some((a) => a.getAttribute('href') === '/go/mercury')).toBe(
      true
    );
  });

  test('renders the affiliate disclosure', async () => {
    await renderPage();
    expect(
      screen.getByRole('note', { name: 'Affiliate disclosure' })
    ).toBeInTheDocument();
  });

  test('renders empty state when no referrals', async () => {
    global.fetch = jest.fn(() =>
      Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );
    await renderPage();
    expect(screen.getByText(/nothing published here yet/i)).toBeInTheDocument();
  });

  // The page's own view count: without it, a click that names /referrals as
  // its source has nothing to be compared with. The page is not a post, so it
  // must send no slug: a slug here would be counted as a post by every reader
  // that groups on one.
  test.each([
    ['with referrals', mockReferrals],
    ['when the list is empty', []],
  ])('counts a page view %s, by path and with no slug', async (_, list) => {
    global.fetch = jest.fn(() =>
      Promise.resolve({ ok: true, json: () => Promise.resolve(list) })
    );
    window.history.pushState({}, '', '/referrals?utm_source=devto');

    await renderPage();

    // jsdom has no sendBeacon, so the tracker takes its fetch fallback.
    const beacons = global.fetch.mock.calls.filter(
      ([, init]) => init?.method === 'POST'
    );
    expect(beacons).toHaveLength(1);
    expect(JSON.parse(beacons[0][1].body)).toEqual({
      path: '/referrals',
      slug: '',
      referrer: '',
      ref: 'devto',
    });
  });

  test('handles fetch failure gracefully', async () => {
    global.fetch = jest.fn(() => Promise.reject(new Error('Network error')));
    await renderPage();
    expect(screen.getByText(/nothing published here yet/i)).toBeInTheDocument();
  });
});
