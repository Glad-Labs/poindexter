/**
 * @jest-environment node
 */
/**
 * The real SDK drops a browser-injected error before it would be sent.
 *
 * sentry-options.test.js checks the patterns as regular expressions. This
 * runs them through the SDK's own event filter, because a pattern list the
 * SDK reads differently (or stops reading) would pass that test and filter
 * nothing.
 */
import { BROWSER_INJECTED_ERRORS } from '../sentry-options';

// jest.setup.js replaces @sentry/nextjs with a stub for every test. This one
// needs the SDK's real event filter.
const Sentry = jest.requireActual('@sentry/nextjs');

// Fake key; built rather than written out so secret scanners don't read it
// as a credential.
const DSN = `https://${'c'.repeat(32)}@relay.example.com/2`;

describe('ignoreErrors: BROWSER_INJECTED_ERRORS, in the SDK', () => {
  const reached = [];

  beforeAll(() => {
    Sentry.init({
      dsn: DSN,
      ignoreErrors: BROWSER_INJECTED_ERRORS,
      // Runs after the SDK's event filters. Returning null sends nothing.
      beforeSend(event) {
        reached.push(event.exception?.values?.[0]?.value);
        return null;
      },
    });
  });

  afterAll(async () => {
    await Sentry.close(1000);
  });

  test('an injected-script error never reaches beforeSend; a site error does', async () => {
    Sentry.captureException(
      new ReferenceError("Can't find variable: __firefox__")
    );
    Sentry.captureException(
      new TypeError(
        "undefined is not an object (evaluating 'window.__firefox__.reader')"
      )
    );
    Sentry.captureException(
      new TypeError("Cannot read properties of undefined (reading 'slug')")
    );
    await Sentry.flush(1000);

    expect(reached).toEqual([
      "Cannot read properties of undefined (reading 'slug')",
    ]);
  });
});
