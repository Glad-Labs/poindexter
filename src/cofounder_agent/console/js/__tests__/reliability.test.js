'use strict';

// Unit tests for the console reliability core (js/reliability.js) — pure logic
// only (computeStale / resourceReducer / connectionReducer / ConnectionState).
// The React hook usePolledResource is browser-verified, not tested here.
const test = require('node:test');
const assert = require('node:assert/strict');
const { computeStale } = require('../reliability.js');

test('computeStale: fresh data within 2x interval is not stale', () => {
  const now = 100_000;
  assert.equal(computeStale(now - 5_000, 5_000, null, now), false);
});

test('computeStale: data older than 2x interval is stale', () => {
  const now = 100_000;
  assert.equal(computeStale(now - 11_000, 5_000, null, now), true);
});

test('computeStale: an error forces stale regardless of age', () => {
  const now = 100_000;
  assert.equal(computeStale(now, 5_000, new Error('boom'), now), true);
});

test('computeStale: never-loaded (null lastUpdatedAt) is stale', () => {
  assert.equal(computeStale(null, 5_000, null, 100_000), true);
});

const { resourceReducer, RESOURCE_INIT } = require('../reliability.js');

test('resourceReducer: success sets data + timestamp, clears error', () => {
  const s = resourceReducer(RESOURCE_INIT, {
    type: 'success',
    data: [1, 2],
    at: 42,
  });
  assert.deepEqual(s, { data: [1, 2], lastUpdatedAt: 42, error: null });
});

test('resourceReducer: error retains previous data, records error', () => {
  const prev = { data: [1, 2], lastUpdatedAt: 42, error: null };
  const s = resourceReducer(prev, { type: 'error', error: new Error('down') });
  assert.deepEqual(s.data, [1, 2]); // retained
  assert.equal(s.lastUpdatedAt, 42); // unchanged — data is still from t=42
  assert.equal(s.error.message, 'down');
});

test('resourceReducer: success after error clears the error', () => {
  const errored = { data: [1], lastUpdatedAt: 42, error: new Error('x') };
  const s = resourceReducer(errored, { type: 'success', data: [9], at: 99 });
  assert.deepEqual(s, { data: [9], lastUpdatedAt: 99, error: null });
});

test('resourceReducer: mutate patches data but leaves freshness/error untouched', () => {
  // Optimistic local patch (e.g. flip a service to "starting…" after a restart
  // click). lastUpdatedAt must NOT move — the badge stays honest about when
  // real data last arrived; the next poll reconciles the guess.
  const prev = {
    data: [{ n: 'a', ok: false }],
    lastUpdatedAt: 42,
    error: null,
  };
  const s = resourceReducer(prev, {
    type: 'mutate',
    updater: (d) => d.map((x) => ({ ...x, ok: true })),
  });
  assert.deepEqual(s.data, [{ n: 'a', ok: true }]);
  assert.equal(s.lastUpdatedAt, 42); // freshness signal unchanged
  assert.equal(s.error, null);
});

test('resourceReducer: mutate before first load (null data) is a safe no-op', () => {
  const s = resourceReducer(RESOURCE_INIT, {
    type: 'mutate',
    updater: (d) => d.map((x) => x), // would throw on null
  });
  assert.equal(s.data, null); // no crash, unchanged
});

const {
  connectionReducer,
  CONNECTION_INIT,
  isDisconnected,
  ConnectionState,
} = require('../reliability.js');

test('connectionReducer: 3 consecutive failures → disconnected', () => {
  let s = CONNECTION_INIT;
  s = connectionReducer(s, { type: 'health-fail' });
  s = connectionReducer(s, { type: 'health-fail' });
  assert.equal(isDisconnected(s), false); // only 2
  s = connectionReducer(s, { type: 'health-fail' });
  assert.equal(isDisconnected(s), true); // 3
});

test('connectionReducer: a health-ok resets the failure counter and stamps lastSeen', () => {
  let s = { consecutiveHealthFailures: 5, lastSeenAt: 1 };
  s = connectionReducer(s, { type: 'health-ok', at: 777 });
  assert.equal(s.consecutiveHealthFailures, 0);
  assert.equal(s.lastSeenAt, 777);
  assert.equal(isDisconnected(s), false);
});

test('ConnectionState store: reportHealth drives getState + notifies subscribers', () => {
  const seen = [];
  const unsub = ConnectionState.subscribe((st) =>
    seen.push(isDisconnected(st))
  );
  ConnectionState.reportHealth(false);
  ConnectionState.reportHealth(false);
  ConnectionState.reportHealth(false);
  assert.equal(isDisconnected(ConnectionState.getState()), true);
  ConnectionState.reportHealth(true, 123);
  assert.equal(isDisconnected(ConnectionState.getState()), false);
  assert.equal(seen[seen.length - 1], false);
  unsub();
  ConnectionState.reportHealth(false); // no throw after unsubscribe
});

// ── Never-loaded state, load bookkeeping, refresh signal ──────────────────
// (2026-12-22: live panels showed the demo seed, then would have shown empty
// lists reading "0 findings" / "inbox zero", for reads that never happened.)
const {
  neverLoaded,
  describeNoData,
  loadsReducer,
  LOADS_INIT,
  loadOf,
  Refresh,
  signInGate,
} = require('../reliability.js');

test('neverLoaded: a live resource with no load yet', () => {
  assert.equal(neverLoaded(RESOURCE_INIT, true), true);
  const errored = resourceReducer(RESOURCE_INIT, {
    type: 'error',
    error: new Error('boom'),
  });
  assert.equal(neverLoaded(errored, true), true, 'a failed first read too');
});

test('neverLoaded: false once it has loaded, even if it later errors', () => {
  let s = resourceReducer(RESOURCE_INIT, {
    type: 'success',
    data: { a: 1 },
    at: 1000,
  });
  assert.equal(neverLoaded(s, true), false);
  s = resourceReducer(s, { type: 'error', error: new Error('blip') });
  assert.equal(neverLoaded(s, true), false, 'stale, not never-loaded');
});

test('neverLoaded: never true in mock, or with no resource', () => {
  assert.equal(neverLoaded(RESOURCE_INIT, false), false);
  assert.equal(neverLoaded(null, true), false);
  assert.equal(neverLoaded(undefined, true), false);
});

test('describeNoData: signed-out outranks the per-read error', () => {
  const res = { lastUpdatedAt: null, error: new Error('GET /x → 500') };
  assert.match(
    describeNoData(res, { status: 'missing' }).title,
    /NOT SIGNED IN/
  );
  assert.match(
    describeNoData(res, { status: 'missing' }).detail,
    /App Settings → Connection/
  );
  assert.match(
    describeNoData(res, { status: 'rejected' }).title,
    /CREDENTIALS REJECTED/
  );
});

test('describeNoData: a failed read names its own error; no error = loading', () => {
  const failed = { lastUpdatedAt: null, error: new Error('GET /x → 500') };
  const d = describeNoData(failed, { status: 'ok' });
  assert.match(d.title, /LOAD FAILED/);
  assert.equal(d.detail, 'GET /x → 500');
  assert.match(
    describeNoData(RESOURCE_INIT, { status: 'ok' }).title,
    /LOADING/
  );
  // No auth state at all (windowless caller) must not throw.
  assert.match(describeNoData(RESOURCE_INIT, null).title, /LOADING/);
});

test('describeNoData never returns a number', () => {
  for (const auth of ['missing', 'rejected', 'ok', 'unverified']) {
    for (const res of [
      RESOURCE_INIT,
      { lastUpdatedAt: null, error: new Error('x') },
    ]) {
      const d = describeNoData(res, { status: auth });
      assert.doesNotMatch(d.title + ' ' + d.detail, /\d/);
    }
  }
});

test('loadsReducer: per-key ok / error, shaped like a resource', () => {
  let s = LOADS_INIT;
  assert.equal(neverLoaded(loadOf(s, 'approvals'), true), true);
  s = loadsReducer(s, { type: 'error', key: 'approvals', error: 'nope' });
  assert.equal(loadOf(s, 'approvals').error, 'nope');
  assert.equal(neverLoaded(loadOf(s, 'approvals'), true), true);
  s = loadsReducer(s, { type: 'ok', key: 'approvals', at: 42 });
  assert.equal(loadOf(s, 'approvals').lastUpdatedAt, 42);
  assert.equal(loadOf(s, 'approvals').error, null);
  // A later failure keeps "has loaded": it is stale, not never-loaded.
  s = loadsReducer(s, { type: 'error', key: 'approvals', error: 'blip' });
  assert.equal(neverLoaded(loadOf(s, 'approvals'), true), false);
  // Keys are independent.
  assert.equal(neverLoaded(loadOf(s, 'tasks'), true), true);
});

// Fold a sequence of auth statuses through the gate from a starting state;
// returns the statuses at which a refetch fired.
function refetchesAt(start, statuses) {
  let blocked = signInGate(false, { status: start })[0];
  const fired = [];
  statuses.forEach((status, i) => {
    const [b, go] = signInGate(blocked, { status });
    blocked = b;
    if (go) fired.push(i);
  });
  return fired;
}

test('signInGate: saving credentials (blocked → unverified → ok) refetches once', () => {
  // The real sequence in the browser, and the one a previous-vs-next
  // comparison missed: setClient() moves missing → unverified before the
  // mint moves it to ok.
  assert.deepEqual(refetchesAt('missing', ['unverified', 'ok']), [1]);
  assert.deepEqual(refetchesAt('rejected', ['unverified', 'ok']), [1]);
  // A wrong client first, then the right one.
  assert.deepEqual(
    refetchesAt('missing', ['unverified', 'rejected', 'unverified', 'ok']),
    [3]
  );
  // Directly blocked → ok (credentials fixed server-side, next mint works).
  assert.deepEqual(refetchesAt('rejected', ['ok']), [0]);
});

test('signInGate: the ordinary first mint, and staying signed in, do not refetch', () => {
  assert.deepEqual(refetchesAt('unverified', ['ok']), []);
  assert.deepEqual(
    refetchesAt('unverified', ['ok', 'ok', 'unverified', 'ok']),
    []
  );
  // Spent by the first ok: a second ok does not refetch again.
  assert.deepEqual(refetchesAt('missing', ['unverified', 'ok', 'ok']), [1]);
  // Blocked again later, then signed in again → once more.
  assert.deepEqual(
    refetchesAt('missing', ['ok', 'rejected', 'unverified', 'ok']),
    [0, 3]
  );
  // Never while still blocked, and a missing state never throws.
  assert.deepEqual(refetchesAt('missing', ['rejected', 'missing']), []);
  assert.deepEqual(signInGate(true, null), [true, false]);
});

test('Refresh: bump advances the epoch and notifies until unsubscribed', () => {
  const start = Refresh.get();
  const seen = [];
  const off = Refresh.subscribe((e) => seen.push(e));
  Refresh.bump();
  assert.equal(Refresh.get(), start + 1);
  off();
  Refresh.bump();
  assert.equal(seen.length, 1);
  assert.equal(seen[0], start + 1);
});
