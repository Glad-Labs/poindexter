/**
 * Legal Pages Tests
 *
 * Covers:
 * - Terms of Service: renders with heading and content
 * - Privacy Policy: renders with heading and content, and describes the
 *   newsletter (the section the signup form links to, the legal basis, every
 *   provider the signup route sends data to, retention, transfers, FAQ)
 * - Cookie Policy: renders with heading and content
 * - Data Requests: renders with heading and content
 */

import React from 'react';
import fs from 'fs';
import path from 'path';
import { render, screen, within } from '@testing-library/react';
import NewsletterModal from '../../../components/NewsletterModal';

// Mock StructuredData components used by privacy page. FAQSchema only emits
// JSON-LD, so it renders nothing; it keeps the FAQs it was handed so the
// answers can be checked.
const mockFaqs = { current: [] };
jest.mock('@/components/StructuredData', () => ({
  FAQSchema: ({ faqs }) => {
    mockFaqs.current = faqs;
    return null;
  },
  BlogPostingSchema: () => null,
  BreadcrumbSchema: () => null,
}));

// The elements between the <h2> whose text matches `headingRe` and the next
// <h2>: one numbered section of a legal page.
function sectionNodes(container, headingRe) {
  const start = Array.from(container.querySelectorAll('h2')).find((h) =>
    headingRe.test(h.textContent)
  );
  if (!start) throw new Error(`no <h2> matches ${headingRe}`);
  const nodes = [];
  for (
    let el = start.nextElementSibling;
    el && el.tagName !== 'H2';
    el = el.nextElementSibling
  ) {
    nodes.push(el);
  }
  return nodes;
}

// Every file under app/ that renders the page-view beacon, relative to app/.
function pagesMountingViewTracker() {
  const root = path.join(__dirname, '..', '..');
  const found = [];
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (entry.name !== '__tests__') walk(full);
      } else if (
        /\.(js|jsx|ts|tsx)$/.test(entry.name) &&
        fs.readFileSync(full, 'utf8').includes('<ViewTracker')
      ) {
        found.push(path.relative(root, full));
      }
    }
  };
  walk(root);
  return found.sort();
}

const sectionText = (container, headingRe) =>
  sectionNodes(container, headingRe)
    .map((el) => el.textContent)
    .join(' ');

describe('Legal Pages', () => {
  describe('Terms of Service', () => {
    let TermsOfService;

    beforeAll(async () => {
      const mod = await import('../terms/page');
      TermsOfService = mod.default;
    });

    it('renders without crashing', () => {
      const { container } = render(<TermsOfService />);
      expect(container.firstChild).toBeTruthy();
    });

    it('renders the Terms of Service heading', () => {
      const { container } = render(<TermsOfService />);
      // Use querySelector to avoid multiple-match errors (navigation also contains the text)
      expect(container.querySelector('h1')).toHaveTextContent(
        /Terms of Service/i
      );
    });

    it('has a proper heading hierarchy', () => {
      const { container } = render(<TermsOfService />);
      expect(container.querySelector('h1')).toBeInTheDocument();
    });

    it('displays a last updated date', () => {
      render(<TermsOfService />);
      expect(screen.getByText(/last updated/i)).toBeInTheDocument();
    });
  });

  describe('Privacy Policy', () => {
    let PrivacyPolicy;

    beforeAll(async () => {
      const mod = await import('../privacy/page');
      PrivacyPolicy = mod.default;
    });

    it('renders without crashing', () => {
      const { container } = render(<PrivacyPolicy />);
      expect(container.firstChild).toBeTruthy();
    });

    it('renders the Privacy Policy heading', () => {
      const { container } = render(<PrivacyPolicy />);
      expect(container.querySelector('h1')).toHaveTextContent(
        /Privacy Policy/i
      );
    });

    it('has a proper heading hierarchy', () => {
      const { container } = render(<PrivacyPolicy />);
      expect(container.querySelector('h1')).toBeInTheDocument();
    });

    // The site records a page view on every article and a click on every
    // /go/ link, with no consent gate. Until 2026-12-23 the policy's list of
    // always-active collection named neither. These pin the facts, not the
    // wording.
    describe('first-party counters', () => {
      it('says an article view is recorded, and what the record holds', () => {
        const { container } = render(<PrivacyPolicy />);
        const text = sectionNodes(container, /^3\./)
          .map((n) => n.textContent)
          .join(' ');
        expect(text).toMatch(/page-view/i);
        // What ViewTracker sends and the Cloudflare Worker adds.
        for (const fact of [/referrer/i, /country/i, /user-agent/i]) {
          expect(text).toMatch(fact);
        }
        expect(text).toMatch(/no cookie/i);
      });

      it('names every page that counts a view, in both policies', async () => {
        // ViewTracker is mounted on articles and on /referrals. A page added
        // to that list has to be added to what we tell visitors.
        const mounts = pagesMountingViewTracker();
        expect(mounts).toEqual(['posts/[slug]/page.tsx', 'referrals/page.js']);
        const privacy = render(<PrivacyPolicy />).container;
        const section3 = sectionNodes(privacy, /^3\./)
          .map((n) => n.textContent)
          .join(' ');
        expect(section3).toMatch(/open an article or our referrals page/i);
        const { default: Cookies } = await import('../cookie-policy/page');
        const cookies = render(<Cookies />).container.textContent;
        expect(cookies).toMatch(/open an article or our referrals page/i);
      });

      it('says a click on a /go/ link is recorded', () => {
        const { container } = render(<PrivacyPolicy />);
        const text = sectionNodes(container, /^3\./)
          .map((n) => n.textContent)
          .join(' ');
        expect(text).toMatch(/affiliate link clicks/i);
        expect(text).toContain('/go/');
      });

      it('says how long both are kept (section 9)', () => {
        const { container } = render(<PrivacyPolicy />);
        const text = sectionNodes(container, /^9\./)
          .map((n) => n.textContent)
          .join(' ');
        expect(text).toMatch(/page-view records.*180 days/i);
        expect(text).toMatch(/affiliate link click records/i);
      });

      it('does not deny advertising cookies that consent turns on', () => {
        // Section 6 said "we do not use third-party advertising or tracking
        // cookies" while 3.2 said AdSense sets them after opt-in.
        const { container } = render(<PrivacyPolicy />);
        const text = sectionNodes(container, /^6\./)
          .map((n) => n.textContent)
          .join(' ');
        expect(text).not.toMatch(/we do not use third-party advertising/i);
        expect(text).toMatch(/unless you opt in/i);
      });

      it('still records what the policy describes', () => {
        // If the beacon or the redirect stops sending one of these, the
        // policy has to change with it.
        const repo = path.resolve(__dirname, '../../../../..');
        const beacon = fs.readFileSync(
          path.join(
            repo,
            'infrastructure/cloudflare/page-views-beacon/src/index.ts'
          ),
          'utf8'
        );
        const redirect = fs.readFileSync(
          path.join(
            repo,
            'infrastructure/cloudflare/affiliate-redirect/src/index.ts'
          ),
          'utf8'
        );
        for (const field of ['referrer', 'cf.country', "'user-agent'"]) {
          expect(beacon).toContain(field);
        }
        for (const field of ["'Referer'", 'cf.country', "'user-agent'"]) {
          expect(redirect).toContain(field);
        }
      });
    });

    // These pin the facts the newsletter section has to keep stating, not the
    // wording around them. The policy once said nothing about the newsletter
    // or the provider that sends it.
    describe('newsletter', () => {
      it('has a newsletter section', () => {
        const { container } = render(<PrivacyPolicy />);
        expect(container.querySelector('#newsletter')).toHaveTextContent(
          /newsletter/i
        );
      });

      it("is where the signup form's privacy policy link goes", () => {
        // Renders both, so renaming the id on either side fails here.
        const { container } = render(<PrivacyPolicy />);
        render(<NewsletterModal isOpen={true} onClose={jest.fn()} />);
        const link = within(screen.getByRole('dialog')).getByRole('link', {
          name: /privacy policy/i,
        });
        const url = new URL(link.getAttribute('href'), 'https://example.test');
        expect(url.pathname).toBe('/legal/privacy');
        expect(url.hash).toMatch(/^#.+/);
        expect(
          container.querySelector(`[id="${url.hash.slice(1)}"]`)
        ).not.toBeNull();
      });

      it('gives consent as the legal basis (section 2)', () => {
        const { container } = render(<PrivacyPolicy />);
        const consent = sectionNodes(container, /^2\./)
          .flatMap((el) => Array.from(el.querySelectorAll('li')))
          .find((li) => /Article 6\(1\)\(a\)/.test(li.textContent));
        expect(consent).toHaveTextContent(/newsletter/i);
      });

      it('names Resend where data is shared (section 5)', () => {
        const { container } = render(<PrivacyPolicy />);
        expect(sectionText(container, /^5\./)).toMatch(/resend/i);
      });

      it('says how long newsletter data is kept (section 9)', () => {
        const { container } = render(<PrivacyPolicy />);
        const retention = sectionText(container, /^9\./);
        expect(retention).toMatch(/newsletter/i);
        expect(retention).toMatch(/resend/i);
      });

      it('lists Resend in the processors table (section 10)', () => {
        const { container } = render(<PrivacyPolicy />);
        const row = within(container.querySelector('table'))
          .getAllByRole('row')
          .find((r) => /resend/i.test(r.textContent));
        expect(row).toBeDefined();
        expect(within(row).getByRole('link')).toHaveAttribute(
          'href',
          expect.stringMatching(/^https:\/\//)
        );
      });

      it('includes Resend in the international transfers (section 11)', () => {
        const { container } = render(<PrivacyPolicy />);
        expect(sectionText(container, /^11\./)).toMatch(/resend/i);
      });

      it('answers the retention and third-party FAQs for the newsletter', () => {
        render(<PrivacyPolicy />);
        const answer = (question) =>
          mockFaqs.current.find((f) => f.question === question)?.answer;
        expect(answer('How long do you keep my data?')).toMatch(/newsletter/i);
        expect(answer('What third parties have access to my data?')).toMatch(
          /resend/i
        );
      });

      it('names every provider the signup route sends data to', () => {
        // Derived from the route, not listed by hand: a provider added to or
        // swapped in the route has to reach the processors table too.
        const route = fs.readFileSync(
          path.join(__dirname, '../../api/newsletter/subscribe/route.ts'),
          'utf8'
        );
        const providers = [
          ...new Set(
            [...route.matchAll(/https:\/\/([a-z0-9-]+\.)+[a-z]{2,}/gi)].map(
              (m) => m[0].split('.').slice(-2)[0].toLowerCase()
            )
          ),
        ];
        // A scan that found nothing would pass vacuously.
        expect(providers).toContain('resend');
        const { container } = render(<PrivacyPolicy />);
        const table = container
          .querySelector('table')
          .textContent.toLowerCase();
        providers.forEach((provider) => expect(table).toContain(provider));
      });
    });
  });

  describe('Cookie Policy', () => {
    let CookiePolicy;

    beforeAll(async () => {
      const mod = await import('../cookie-policy/page');
      CookiePolicy = mod.default;
    });

    it('renders without crashing', () => {
      const { container } = render(<CookiePolicy />);
      expect(container.firstChild).toBeTruthy();
    });

    it('renders the Cookie Policy heading', () => {
      const { container } = render(<CookiePolicy />);
      expect(container.querySelector('h1')).toHaveTextContent(/Cookie Policy/i);
    });

    it('has a proper heading hierarchy', () => {
      const { container } = render(<CookiePolicy />);
      expect(container.querySelector('h1')).toBeInTheDocument();
    });
  });

  describe('Data Requests', () => {
    let DataRequests;

    beforeAll(async () => {
      const mod = await import('../data-requests/page');
      DataRequests = mod.default;
    });

    it('renders without crashing', () => {
      const { container } = render(<DataRequests />);
      expect(container.firstChild).toBeTruthy();
    });

    it('has a heading on the page', () => {
      const { container } = render(<DataRequests />);
      const headings = container.querySelectorAll('h1, h2');
      expect(headings.length).toBeGreaterThan(0);
    });

    it('promises only what a mailto form can do', () => {
      // The form's action is a mailto: link, so submitting opens the
      // visitor's email app and nothing else happens. The page used to say
      // "we'll send a verification link" and "confirmation within 24 hours".
      const { container } = render(<DataRequests />);
      const form = container.querySelector('form');
      expect(form.getAttribute('action')).toMatch(/^mailto:/);
      const text = container.textContent;
      expect(text).not.toMatch(/verification link/i);
      expect(text).not.toMatch(/within 24 hours/i);
      expect(text).toMatch(/opens your email app/i);
      expect(text).toMatch(/within\s+30 days/i);
    });

    it('lets a newsletter subscriber name their data', () => {
      // The privacy policy sends subscribers here to have it deleted.
      render(<DataRequests />);
      expect(
        screen.getByRole('checkbox', { name: /newsletter/i })
      ).toBeInTheDocument();
    });
  });
});
