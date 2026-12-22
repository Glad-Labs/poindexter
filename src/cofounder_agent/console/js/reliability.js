/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — reliability core.
   Pure logic (computeStale / resourceReducer / connectionReducer),
   the ConnectionState store, and the usePolledResource hook.
   Dual-mode: window globals (browser) + module.exports (Node tests).
   ────────────────────────────────────────────────────────────── */
(function () {
  'use strict';

  // A resource is stale when its last fetch errored, it has never loaded, or
  // its data is older than twice its own poll interval.
  function computeStale(lastUpdatedAt, intervalMs, error, now) {
    if (error != null) return true;
    if (lastUpdatedAt == null) return true;
    return now - lastUpdatedAt > 2 * intervalMs;
  }

  const RESOURCE_INIT = { data: null, lastUpdatedAt: null, error: null };

  // A LIVE resource that has never produced data. Until it has, a panel has
  // nothing true to draw: not the demo seed, and not an empty list either,
  // because "0 findings" and "inbox zero" are claims about the stack. Mock is
  // excluded on purpose: its first render comes before its first (instant)
  // resolve and legitimately shows the demo seed.
  function neverLoaded(res, live) {
    return !!live && !!res && res.lastUpdatedAt == null;
  }

  // What a never-loaded panel says in place of its body. `auth` is
  // PX.api.authState(); when the console is not signed in that is the reason
  // for every authed read at once, so name it instead of repeating each
  // route's own error.
  function describeNoData(res, auth) {
    const status = auth && auth.status;
    if (status === 'missing')
      return {
        title: 'NO DATA — NOT SIGNED IN',
        detail: 'Add an OAuth client in App Settings → Connection.',
      };
    if (status === 'rejected')
      return {
        title: 'NO DATA — CREDENTIALS REJECTED',
        detail: 'Fix the OAuth client in App Settings → Connection.',
      };
    const err = res && res.error;
    if (err != null)
      return {
        title: 'NO DATA — LOAD FAILED',
        detail: String((err && err.message) || err),
      };
    return { title: 'LOADING…', detail: 'waiting for the first read' };
  }

  // Load bookkeeping for the hand-rolled effects in app.jsx (the ones that
  // merge into shared state and so cannot be a usePolledResource). One entry
  // per source, shaped like a resource so neverLoaded() / describeNoData()
  // read both the same way. An error keeps lastUpdatedAt: a source that
  // loaded once and then failed is stale, not never-loaded.
  const LOADS_INIT = {};
  const LOAD_NEVER = { lastUpdatedAt: null, error: null };
  function loadsReducer(state, action) {
    const prev = state[action.key] || LOAD_NEVER;
    switch (action.type) {
      case 'ok':
        return {
          ...state,
          [action.key]: { lastUpdatedAt: action.at, error: null },
        };
      case 'error':
        return { ...state, [action.key]: { ...prev, error: action.error } };
      default:
        return state;
    }
  }
  const loadOf = (state, key) => (state && state[key]) || LOAD_NEVER;

  // On success, swap in fresh data + timestamp and clear any error. On error,
  // KEEP the last good data (panels hold their last values) and record the
  // error so the UI can mark the panel stale.
  function resourceReducer(state, action) {
    switch (action.type) {
      case 'success':
        return { data: action.data, lastUpdatedAt: action.at, error: null };
      case 'error':
        return { ...state, error: action.error };
      case 'mutate':
        // Optimistic local patch: run the updater over the current data without
        // moving lastUpdatedAt/error, so the Freshness badge keeps reporting when
        // REAL data last arrived. No-op before first load (data still null) so an
        // early click can't crash the updater. The next poll reconciles.
        if (state.data == null) return state;
        return { ...state, data: action.updater(state.data) };
      default:
        return state;
    }
  }

  const CONNECTION_INIT = { consecutiveHealthFailures: 0, lastSeenAt: null };

  function connectionReducer(state, event) {
    switch (event.type) {
      case 'health-ok':
        return { consecutiveHealthFailures: 0, lastSeenAt: event.at };
      case 'health-fail':
        return {
          ...state,
          consecutiveHealthFailures: state.consecutiveHealthFailures + 1,
        };
      default:
        return state;
    }
  }

  function isDisconnected(state) {
    return state.consecutiveHealthFailures >= 3;
  }

  // Module-level singleton: the health resource reports here; the banner + the
  // topbar SYNC indicator subscribe. Keyed on a single connection signal.
  const ConnectionState = (function () {
    let state = CONNECTION_INIT;
    const subs = new Set();
    return {
      reportHealth(ok, at) {
        state = connectionReducer(
          state,
          ok
            ? { type: 'health-ok', at: at ?? Date.now() }
            : { type: 'health-fail' }
        );
        subs.forEach((fn) => fn(state));
      },
      getState() {
        return state;
      },
      subscribe(fn) {
        subs.add(fn);
        return () => subs.delete(fn);
      },
    };
  })();

  // "Fetch again now" signal. Bumped when the console goes from not-signed-in
  // to signed-in, so every poll re-runs at once instead of each panel sitting
  // on "no data" until its own interval (up to 5 min) comes round.
  const Refresh = (function () {
    let epoch = 0;
    const subs = new Set();
    return {
      bump() {
        epoch += 1;
        subs.forEach((fn) => fn(epoch));
      },
      get() {
        return epoch;
      },
      subscribe(fn) {
        subs.add(fn);
        return () => subs.delete(fn);
      },
    };
  })();

  // Should a new PX.api.authState() refetch everything? Yes, once, when the
  // console becomes signed in after having been blocked (missing / rejected).
  // "Having been" is the point: saving credentials goes blocked -> unverified
  // -> ok, so comparing only the previous state with the next one misses the
  // sign-in that matters (it did: the banner cleared and every panel sat on
  // "no data" until its own poll). The flag survives `unverified` and is spent
  // by the first `ok`. Returns [blockedSinceOk, refetchNow].
  function signInGate(blockedSinceOk, next) {
    const status = next && next.status;
    if (status === 'missing' || status === 'rejected') return [true, false];
    if (status === 'ok') return [false, !!blockedSinceOk];
    return [!!blockedSinceOk, false];
  }

  // Current Refresh epoch as React state, for effects that list it as a dep.
  function useRefreshEpoch() {
    const React = window.React;
    const [epoch, setEpoch] = React.useState(Refresh.get());
    React.useEffect(() => Refresh.subscribe(setEpoch), []);
    return epoch;
  }

  // React polling hook. Owns the interval, per-cycle retain-on-error state (via
  // resourceReducer), and connection reporting. The fetchFn is provided by the
  // caller (usually a PX.api method, which is already abort-bounded by http()).
  // The alive flag prevents a slow earlier response from clobbering a fresher
  // one after unmount / interval change.
  function usePolledResource(fetchFn, opts) {
    const intervalMs = opts.intervalMs;
    const key = opts.key;
    const React = window.React;
    const [state, dispatch] = React.useReducer(resourceReducer, RESOURCE_INIT);
    const fnRef = React.useRef(fetchFn);
    fnRef.current = fetchFn;
    const epoch = useRefreshEpoch();

    React.useEffect(() => {
      let alive = true;
      const run = async () => {
        try {
          const data = await fnRef.current();
          if (!alive) return;
          dispatch({ type: 'success', data, at: Date.now() });
          if (key === 'health') ConnectionState.reportHealth(true);
        } catch (e) {
          if (!alive) return;
          dispatch({ type: 'error', error: e });
          if (key === 'health') ConnectionState.reportHealth(false);
        }
      };
      run();
      const timer = setInterval(run, intervalMs);
      return () => {
        alive = false;
        clearInterval(timer);
      };
    }, [intervalMs, key, epoch]);

    // Optimistic patch for panels with local actions (e.g. flip a service to
    // "starting…" on restart). Stable identity so callers can pass it straight
    // into handlers without re-subscribing.
    const mutate = React.useCallback((updater) => {
      dispatch({ type: 'mutate', updater });
    }, []);

    const stale = computeStale(
      state.lastUpdatedAt,
      intervalMs,
      state.error,
      Date.now()
    );
    return {
      data: state.data,
      lastUpdatedAt: state.lastUpdatedAt,
      error: state.error,
      stale,
      mutate,
    };
  }

  const api = {
    computeStale,
    resourceReducer,
    RESOURCE_INIT,
    neverLoaded,
    describeNoData,
    loadsReducer,
    LOADS_INIT,
    loadOf,
    Refresh,
    signInGate,
    connectionReducer,
    CONNECTION_INIT,
    isDisconnected,
    ConnectionState,
  };

  // Hook is browser-only (it needs React); attach it to the window namespace but
  // keep it out of module.exports so Node tests of the pure API never pull React.
  if (typeof window !== 'undefined') {
    const isLive = () =>
      !!(window.PX && window.PX.api && window.PX.api.isLive());
    const authState = () =>
      window.PX && window.PX.api && window.PX.api.authState
        ? window.PX.api.authState()
        : null;
    window.PXR = Object.assign(window.PXR || {}, api, {
      usePolledResource,
      useRefreshEpoch,
      // Browser-bound forms of the two pure checks above.
      unloaded: (res) => neverLoaded(res, isLive()),
      noDataText: (res) => describeNoData(res, authState()),
    });
    // Signing in refetches everything (see Refresh).
    if (window.PX && window.PX.api && window.PX.api.onAuthChange) {
      let blocked = signInGate(false, authState())[0];
      window.PX.api.onAuthChange((next) => {
        const [nowBlocked, go] = signInGate(blocked, next);
        blocked = nowBlocked;
        if (go) Refresh.bump();
      });
    }
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
})();
