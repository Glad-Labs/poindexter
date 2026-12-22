/**
 * Sentry SDK options shared by the browser, Node and edge runtimes.
 *
 * Errors only. Every envelope goes to the sentry-relay Cloudflare Worker
 * (the SDK's `tunnel`), which queues it for the operator's worker to pull
 * into a LAN-only GlitchTip (infrastructure/cloudflare/sentry-relay in the
 * main repo). The queue has a write budget, so nothing that isn't an error is
 * sent: no tracing, no replays, no session pings, no client reports. The
 * relay drops those at the edge anyway; not sending them saves the request.
 *
 * Callers pass the values in rather than this module reading process.env,
 * because Next.js inlines `process.env.NEXT_PUBLIC_X` into the browser bundle
 * only where the expression appears verbatim.
 */

export interface SentryRelayEnv {
  /** NEXT_PUBLIC_SENTRY_DSN — `https://<key>@<relay host>/<project id>`, key as dashless hex. */
  dsn?: string;
  /** NEXT_PUBLIC_SENTRY_TUNNEL — `https://<relay host>/relay`. */
  tunnel?: string;
}

/**
 * True only when BOTH are set. A DSN without the tunnel would send straight
 * to the DSN host's `/api/<id>/envelope/`, which the relay does not serve, so
 * every error would be lost while the SDK looked configured.
 */
export function sentryRelayEnabled({ dsn, tunnel }: SentryRelayEnv): boolean {
  return Boolean(dsn && tunnel);
}

/** Options every runtime shares. Tracing stays off: no tracesSampleRate. */
export function baseSentryOptions({ dsn, tunnel }: SentryRelayEnv) {
  return {
    dsn,
    tunnel,
    sendDefaultPii: false,
    sendClientReports: false,
  };
}

/**
 * Errors thrown by scripts the reader's browser injects into the page, not by
 * the site. Passed as the browser SDK's `ignoreErrors`, which drops an event
 * whose message matches.
 *
 * Add a pattern only for an error that was actually reported and traced to
 * the browser, with the evidence beside it. The public-site project pages on
 * its first event, so each of these cost a page for nothing.
 *
 * - `__firefox__`: Firefox for iOS, and Brave for iOS which is built on it,
 *   inject reader-mode scripts that reference `window.__firefox__`. Reported
 *   2026-12-22 from Brave on an iPhone as "Can't find variable: __firefox__"
 *   and "undefined is not an object (evaluating 'window.__firefox__.reader')",
 *   both in the page's "global code" with no frame from the site's bundle.
 */
export const BROWSER_INJECTED_ERRORS: RegExp[] = [/__firefox__/];

/**
 * Drop the browser SDK's BrowserSession integration, which sends a session
 * envelope on every page view. Used as the `integrations` callback.
 */
export function withoutSessionTracking<T extends { name: string }>(
  defaults: T[]
): T[] {
  return defaults.filter(
    (integration) => integration.name !== 'BrowserSession'
  );
}
