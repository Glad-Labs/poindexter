'use strict';

/* Sign-in state (PX.api.authState / onAuthChange / verifyAuth) and the
   unauthenticated heartbeat.

   The defect these pin (observed 2026-12-22): a browser with no saved OAuth
   client booted live, every authed read failed inside getToken(), and nothing
   said so. The heartbeat could not tell the operator either: health() went
   through http(), which mints a token first, so with no credentials it failed
   for the WRONG reason and, three polls later, the console announced "Backend
   unreachable" about a worker that was answering.

   So: (1) "not signed in" is known at boot, synchronously, with no request;
   (2) a refused mint is "rejected", while a 429 / 5xx says nothing about the
   credentials; (3) health() is reachability only and sends no token. */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', 'api.js'), 'utf8');

function res(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? 'OK' : status === 401 ? 'Unauthorized' : 'ERR',
    json: async () => body,
    text: async () => (typeof body === 'string' ? body : JSON.stringify(body)),
  };
}

function makeLocalStorage(seed = {}) {
  const m = new Map(Object.entries(seed));
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

// Boot the real api.js as a browser would see it (window.location present →
// live), with an optional localStorage seed and a recording fetch.
function boot({
  ls = {},
  tokenStatus = 200,
  apiStatus = 200,
  live = true,
} = {}) {
  const calls = [];
  const state = { tokenStatus };
  const sandbox = {
    console: { info() {}, warn() {}, error() {} },
    setTimeout: (fn) => setTimeout(fn, 0), // collapse the 429 backoff
    clearTimeout,
    URLSearchParams,
    AbortController,
    performance,
    location: { hostname: 'localhost' },
    fetch: async (url, opts = {}) => {
      const u = String(url);
      calls.push({ url: u, opts });
      if (u.endsWith('/token')) {
        return state.tokenStatus === 200
          ? res({ access_token: 'jwt', expires_in: 3600 })
          : res(
              {
                error: 'invalid_client',
                error_description: 'invalid client credentials',
              },
              state.tokenStatus
            );
      }
      return apiStatus === 200 ? res({ ok: true }) : res('down', apiStatus);
    },
  };
  if (!live) sandbox.PX_API_LIVE = false;
  sandbox.window = sandbox;
  sandbox.localStorage = makeLocalStorage(ls);
  vm.createContext(sandbox);
  vm.runInContext(SOURCE, sandbox);
  return { api: sandbox.PX.api, calls, state };
}

const CREDS = { px_client_id: 'cid', px_client_secret: 'secret' };

test('a fresh profile is "missing" at boot, before any request', () => {
  const { api, calls } = boot();
  assert.equal(api.isLive(), true);
  assert.equal(api.authState().status, 'missing');
  assert.equal(calls.length, 0, 'known without a single fetch');
});

test('half a credential is still "missing"', () => {
  assert.equal(
    boot({ ls: { px_client_id: 'cid' } }).api.authState().status,
    'missing'
  );
  assert.equal(
    boot({ ls: { px_client_secret: 's' } }).api.authState().status,
    'missing'
  );
});

test('saved credentials start "unverified" and become "ok" on the first mint', async () => {
  const { api } = boot({ ls: CREDS });
  assert.equal(api.authState().status, 'unverified');
  const seen = [];
  api.onAuthChange((a) => seen.push(a.status));
  await api.listTasks();
  assert.equal(api.authState().status, 'ok');
  assert.equal(seen.join(','), 'ok');
});

test('a refused mint is "rejected", with the worker\'s reason', async () => {
  const { api } = boot({ ls: CREDS, tokenStatus: 401 });
  await assert.rejects(() => api.listTasks(), /\/token → 401/);
  const a = api.authState();
  assert.equal(a.status, 'rejected');
  // The OAuth error's sentence, not its JSON: this text is shown in the banner.
  assert.equal(
    a.detail,
    '/token → 401 Unauthorized — invalid client credentials'
  );
});

test('a 429 or a 5xx on /token does not accuse the credentials', async () => {
  for (const status of [429, 500, 503]) {
    const { api } = boot({ ls: CREDS, tokenStatus: status });
    await assert.rejects(() => api.listTasks());
    assert.equal(
      api.authState().status,
      'unverified',
      `/token → ${status} leaves the state alone`
    );
  }
});

test('an authed call with no credentials rejects, and sends nothing', async () => {
  const { api, calls } = boot();
  await assert.rejects(() => api.listTasks(), /No OAuth client configured/);
  assert.equal(calls.length, 0);
  assert.equal(api.authState().status, 'missing');
});

test('health() is reachability: no token, no Authorization header', async () => {
  const { api, calls } = boot(); // no credentials at all
  const r = await api.health();
  assert.equal(r.ok, true);
  assert.equal(r.mode, 'live');
  assert.equal(calls.length, 1, 'one request: no /token mint first');
  assert.ok(calls[0].url.endsWith('/api/health'));
  const headers = calls[0].opts.headers || {};
  assert.equal(headers.Authorization, undefined);
  // …and it says nothing about being signed in.
  assert.equal(api.authState().status, 'missing');
});

test('health() rejects when the worker does not answer OK', async () => {
  const { api } = boot({ apiStatus: 503 });
  await assert.rejects(() => api.health(), /\/api\/health → 503/);
  // Unreachable is not a verdict on the credentials.
  assert.equal(api.authState().status, 'missing');
});

test('setClient moves the state: saved → unverified, cleared → missing', () => {
  const { api } = boot();
  const seen = [];
  api.onAuthChange((a) => seen.push(a.status));
  api.setClient('cid', 'secret');
  assert.equal(api.authState().status, 'unverified');
  api.setClient('', '');
  assert.equal(api.authState().status, 'missing');
  assert.equal(seen.join(','), 'unverified,missing');
});

test('verifyAuth() mints fresh: ok on good credentials, rejected on bad', async () => {
  const good = boot({ ls: CREDS });
  await good.api.listTasks(); // warm the token cache
  const mintsBefore = good.calls.filter((c) => c.url.endsWith('/token')).length;
  assert.equal(await good.api.verifyAuth(), true);
  assert.equal(
    good.calls.filter((c) => c.url.endsWith('/token')).length,
    mintsBefore + 1,
    'the cached token is dropped, so the credentials are really checked'
  );
  assert.equal(good.api.authState().status, 'ok');

  // Credentials revoked server-side after a good session.
  good.state.tokenStatus = 401;
  await assert.rejects(() => good.api.verifyAuth(), /\/token → 401/);
  assert.equal(good.api.authState().status, 'rejected');
});

test('an unsubscribed listener stops hearing changes', () => {
  const { api } = boot();
  const seen = [];
  const off = api.onAuthChange((a) => seen.push(a.status));
  api.setClient('cid', 'secret');
  off();
  api.setClient('', '');
  assert.equal(seen.join(','), 'unverified');
});

test('a throwing listener does not break the request that reported', async () => {
  const { api } = boot({ ls: CREDS });
  api.onAuthChange(() => {
    throw new Error('subscriber bug');
  });
  await api.listTasks(); // would reject if setAuth let the throw escape
  assert.equal(api.authState().status, 'ok');
});

test('mock mode has nothing to sign in to', () => {
  const { api } = boot({ live: false });
  assert.equal(api.isLive(), false);
  assert.equal(api.authState().status, 'mock');
});
