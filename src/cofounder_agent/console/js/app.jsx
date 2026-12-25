/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — app shell + orchestration.
   ────────────────────────────────────────────────────────────── */
const { useState: useS, useEffect: useE, useRef: useR, useMemo } = React;

// Poindexter version shown in the topbar eyebrow. release-please bumps the
// literal below on every release (see the `generic` extra-files entry in
// release-please-config.json) so the console tracks the real build instead of
// drifting. Keep the `// x-release-please-version` annotation on this line.
const POINDEXTER_VERSION = '0.168.0'; // x-release-please-version

const RAIL = [
  // Mode tab, not a scroll section: goTo() special-cases it to
  // setMode('cofounder') (poindexter#948).
  { id: 'cofounder', icon: 'brain', label: 'Cofounder' },
  { id: 'overview', icon: 'overview', label: 'Overview' },
  { id: 'pipeline', icon: 'pipeline', label: 'Pipeline' },
  { id: 'topics', icon: 'overview', label: 'Topics' },
  { id: 'social', icon: 'pulse', label: 'Social' },
  { id: 'brain', icon: 'brain', label: 'Brain' },
  { id: 'gpu', icon: 'gpu', label: 'GPU' },
  { id: 'services', icon: 'services', label: 'Services' },
  { id: 'audit', icon: 'audit', label: 'Audit' },
  { id: 'findings', icon: 'bell', label: 'Findings' },
  { id: 'cost', icon: 'cost', label: 'Cost' },
  { id: 'revenue', icon: 'pulse', label: 'Revenue' },
  { id: 'telemetry', icon: 'audit', label: 'Telemetry' },
];

function App() {
  const PX = window.PX;
  // Starting values come from PX.base(), never from the seed directly: in
  // live mode it returns empty shapes (lists empty, numbers null), so nothing
  // from data.js can be on screen while — or because — a read has not loaded.
  // See LIVE_EMPTY in data.js for the incident that earned it.
  const [inbox, setInbox] = useS(() => PX.base('inbox'));
  const [approved, setApproved] = useS([]); // live: staged tasks, awaiting publish
  const [gpu, setGpu] = useS(() => PX.base('gpu'));
  const [pipeline, setPipeline] = useS(() => PX.base('pipeline')); // live: real /api/tasks
  // Which hand-rolled reads below have ever loaded (PXR.loadsReducer). Their
  // panels show the no-data notice until then, the same as the polled
  // resources' panels do via `fresh`.
  const [loads, dispatchLoad] = React.useReducer(
    window.PXR.loadsReducer,
    window.PXR.LOADS_INIT
  );
  const loadOk = (key) => dispatchLoad({ type: 'ok', key, at: Date.now() });
  const loadErr = (key, error) => dispatchLoad({ type: 'error', key, error });
  const loadOf = (key) => window.PXR.loadOf(loads, key);
  // Bumped when the console signs in, so every effect below refetches at once.
  const epoch = window.PXR.useRefreshEpoch();
  // Sign-in state for the status chip and to keep quiet below: when the
  // console is signed out, every authed read fails for that one reason and
  // the banner already says it, so a toast per panel is noise.
  const [auth, setAuthSt] = useS(() => PX.api.authState());
  useE(() => PX.api.onAuthChange(setAuthSt), []);
  const signedOut = auth.status === 'missing' || auth.status === 'rejected';
  // Migrated to usePolledResource (Task 9 — see the "Live poll resources"
  // block below): services, cost, logs, findings, seo, newsletter, traces,
  // media, schedule, topics.
  // Brain state has TWO live writers (memory-stats + brain-activity effects
  // below), each owning a disjoint slice. Live starts wholly empty: the corpus
  // slice belongs to /api/memory/stats and decisions to /api/brain/stats from
  // their first resolve; growth / recent / queueDepth / lastCycle have no HTTP
  // route at all and stay empty. (It used to start from the seed with only
  // those daemon fields wiped, so the seed's vector counts showed until, or
  // unless, memory-stats loaded.) The memoryStats mapper must not emit keys
  // outside its slice — stub fields there once re-blanked `decisions` on every
  // 60s resolve ("no decisions yet" ~80% of the time).
  const [brain, setBrain] = useS(() => PX.base('brain'));
  const [social, setSocial] = useS({ drafts: [] }); // live: GET /api/social/drafts
  const [logFilter, setLogFilter] = useS({ service: '', level: '' });
  // live: KPI-strip reads with no home panel — GET /api/posts (published 30d
  // histogram + avg quality 30d) + GET /api/analytics/views (page views 24h)
  // + GET /api/tasks?status=failed (failed 24h, windowed in kpis.js). Mock
  // keeps PX.kpis untouched (the `kpis` memo below short-circuits in mock mode).
  const [kpiReads, setKpiReads] = useS({
    posts: null,
    views: null,
    failedTasks: null,
  });
  const [feed, setFeed] = useS(() =>
    // Live starts empty — the real /api/pipeline/events poll fills it (never
    // show the mock seed on live, feedback_no_dummy_data). Mock seeds the demo.
    PX.api.isLive()
      ? []
      : PX.auditSeed.map((l, i) => ({ ...l, key: 'seed' + i }))
  );
  const [entity, setEntity] = useS(null);
  const [filter, setFilter] = useS('all');
  const [feedFilter, setFeedFilter] = useS('all');
  const [active, setActive] = useS('overview');
  const [mode, setMode] = useS('console');
  const [traceTaskId, setTraceTaskId] = useS(null);
  const [paletteOpen, setPaletteOpen] = useS(false);
  // Topbar + WALL clock. Live seeds from the real time at first paint (the
  // old '14:32:00' literal — the formatted mock epoch — showed until the
  // first pipeline event landed) and ticks via the dedicated interval effect
  // below; mock seeds from the simulated PX.now, which the feed simulator
  // advances (PX.nextTs) — same live/mock split as the wall date (#3510).
  const [clock, setClock] = useS(() =>
    PX.hhmmss(PX.api.isLive() ? new Date() : PX.now)
  );
  const [toastNode, pushToast] = useToasts();
  const mainRef = useR(null);
  const feedKey = useR(0);
  // Connection heartbeat — the ONLY resource that drives the global banner.
  // Called unconditionally (Rules of Hooks); mock mode resolves ok so it never
  // trips. 30s cadence: fast enough to notice an outage, cheap enough to always
  // poll. Each poll re-renders App, so the topbar SYNC age stays current too.
  const health = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.health() : Promise.resolve({ ok: true })),
    { intervalMs: 30_000, key: 'health' }
  );

  // ── Live poll resources (Task 9: clean single-state effects migrated onto
  // usePolledResource). Each derives `x = xR.data || PX.base('x')` and passes
  // `fresh={xR}` to its panel. Until a resource has loaded, PX.base() is the
  // empty shape in live mode (the seed only in mock) and the panel draws the
  // no-data notice off `fresh`. On a failed poll the hook
  // retains last-good data + flips stale (the badge is the signal); the old
  // per-poll error toast is dropped as popup-spam (the global ConnectionBanner
  // covers a full outage). Bespoke effects with transforms / multi-state /
  // dedup+animation (feed, approvals, tasks, brain, social, kpiExtras) stay
  // hand-rolled below — see the "Task 9 exception" comments there.
  const servicesR = window.PXR.usePolledResource(
    () =>
      PX.api.isLive()
        ? PX.api.serviceHealth().then((rows) => {
            if (!Array.isArray(rows))
              throw new Error('serviceHealth: unexpected shape');
            return rows;
          })
        : Promise.resolve(PX.services),
    { intervalMs: 30_000, key: 'serviceHealth' }
  );
  const services = servicesR.data || PX.base('services');

  // GPU scheduler queue (poindexter#914 P0) — holder + waiters + hold stats
  // for the GPU panel's "holder / waiting" strip. 10s: queue movement is
  // operator-watchable but not sub-second.
  const GPU_QUEUE_EMPTY = { holder: null, holders: [], waiters: [], stats: [] };
  const gpuQueueR = window.PXR.usePolledResource(
    () =>
      PX.api.isLive() ? PX.api.gpuQueue() : Promise.resolve(GPU_QUEUE_EMPTY),
    { intervalMs: 10_000, key: 'gpuQueue' }
  );
  const gpuQueue = gpuQueueR.data || GPU_QUEUE_EMPTY;

  const costR = window.PXR.usePolledResource(
    () => {
      if (!PX.api.isLive()) return Promise.resolve(PX.cost);
      return PX.api.budget().then((b) => {
        if (!b) throw new Error('budget: empty read');
        // Every figure is the budget read's own or null (the panel draws a
        // dash). This used to spread the seed underneath and fall back to it
        // field by field, so a budget read missing one field showed the demo
        // number ($11.42 spent, $50 cap) for it. byModel/daily stay empty
        // until those reads are routed. electricity_* rides the same
        // budget() read (cost_aggregation_service surfaces cost_ledger's
        // measured ledger) — real, not Prometheus-estimated.
        return {
          monthToDate: b.amount_spent ?? null,
          budget: b.monthly_budget ?? null,
          projected: b.projected_final_cost ?? null,
          dailyBurn: b.daily_burn_rate ?? null,
          percentUsed: b.percent_used ?? null,
          status: b.status ?? null,
          alerts: b.alerts ?? [],
          byModel: [],
          daily: [],
          electricityUsdMonth: b.electricity_usd ?? null,
          electricitySource: b.electricity_source ?? 'none',
          electricityCoveragePct: b.electricity_coverage_pct ?? 0,
        };
      });
    },
    { intervalMs: 5 * 60 * 1000, key: 'budget' }
  );
  const cost = costR.data || PX.base('cost');

  // Logs re-fetch immediately when the service/level filter changes: the filter
  // is encoded in `key`, and usePolledResource re-runs its effect on key change.
  const logsR = window.PXR.usePolledResource(
    () => {
      if (!PX.api.isLive()) return Promise.resolve(PX.logs);
      const qs =
        `?since=1h&limit=300` +
        (logFilter.service
          ? `&service=${encodeURIComponent(logFilter.service)}`
          : '') +
        (logFilter.level
          ? `&level=${encodeURIComponent(logFilter.level)}`
          : '');
      return PX.api.logs(qs);
    },
    { intervalMs: 10_000, key: `logs:${logFilter.service}:${logFilter.level}` }
  );
  const logs = logsR.data || PX.base('logs');

  const findingsR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.findings() : Promise.resolve(PX.findings)),
    { intervalMs: 5 * 60 * 1000, key: 'findings' }
  );
  const findings = findingsR.data || PX.base('findings');

  const seoR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.seo() : Promise.resolve(PX.seo)),
    { intervalMs: 5 * 60 * 1000, key: 'seo' }
  );
  const seo = seoR.data || PX.base('seo');

  // newsletter has no mock base (honest-empty null in mock mode, per its
  // isLive-gated original); derive straight off the resource, no `|| PX.x`.
  const newsletterR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.newsletter() : Promise.resolve(null)),
    { intervalMs: 5 * 60 * 1000, key: 'newsletter' }
  );
  const newsletter = newsletterR.data;

  const tracesR = window.PXR.usePolledResource(
    () =>
      PX.api.isLive()
        ? PX.api.traces('?hours=24&limit=50')
        : Promise.resolve(PX.traces),
    { intervalMs: 60 * 1000, key: 'traces' }
  );
  const traces = tracesR.data || PX.base('traces');

  // Task-trace board (front-door): running + recent tasks. 30s cadence like the
  // other observ polls; the deep-dive (TraceDeepDive) owns its own faster poll.
  // Passed straight to <TraceBoard> as data + fresh (retains last-good + marks
  // stale on a blip, so a blank board is never mistaken for an idle system).
  const traceR = window.PXR.usePolledResource(
    () =>
      PX.api.isLive()
        ? PX.api.traceActive()
        : Promise.resolve(PX.traceActive || { runs: [], recent: [] }),
    { intervalMs: 30_000, key: 'traceActive' }
  );

  // Live-activity pulse — feeds the SYSTEM PULSE band. ~3s so "what's running
  // now" feels live; the ledger read is two cheap indexed queries. Truly-running
  // work comes from the ledger, not a loose status filter (fixes the
  // taskStatusKind over-mapping the mock band carried).
  const activityR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.activity() : Promise.resolve(PX.activity)),
    { intervalMs: 3000, key: 'activity' }
  );
  const activity = activityR.data || PX.base('activity');

  // These three poll cleanly but ALSO carry optimistic drawer actions (Gate-2
  // decide / reschedule / topic triage). The poll migrates here; the drawer
  // handlers below call `<x>R.mutate(updater)` for the optimistic patch and
  // `<x>R.mutate(() => prev)` to roll back on a failed write.
  const mediaR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.mediaQueue() : Promise.resolve(PX.media)),
    { intervalMs: 60 * 1000, key: 'media' }
  );
  const media = mediaR.data || PX.base('media');

  const scheduleR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.schedule() : Promise.resolve(PX.schedule)),
    { intervalMs: 60 * 1000, key: 'schedule' }
  );
  const schedule = scheduleR.data || PX.base('schedule');

  // app_settings.publish_spacing_hours, for the drawer slot picker's "After
  // queue" preset. Polled hourly rather than per-render — it's a cadence
  // knob, not telemetry. Null when unreadable, which drops the preset
  // instead of offering a slot computed from a guessed interval.
  const spacingR = window.PXR.usePolledResource(
    () => (PX.api.isLive() ? PX.api.publishSpacingHours() : Promise.resolve(4)),
    { intervalMs: 60 * 60 * 1000, key: 'publish-spacing' }
  );
  const spacingHours = spacingR.data;

  const topicsR = window.PXR.usePolledResource(
    () => {
      if (!PX.api.isLive()) return Promise.resolve(PX.topics);
      return PX.api.listTopicProposals().then((res) =>
        // Canonical offset envelope (poindexter#745): read `.items`, not `.batches`.
        res && res.items ? res : { items: [], total: 0, limit: 0, offset: 0 }
      );
    },
    { intervalMs: 5 * 60 * 1000, key: 'topics' }
  );
  const topics = topicsR.data || PX.base('topics');

  // ── Live simulation (subtle) ──────────────────────────────
  useE(() => {
    // One real sample per poll, appended to a rolling window. The window
    // starts EMPTY and fills as samples arrive; it used to start as the
    // seed's 26 demo points, so the "last hour" sparkline was invented for
    // its first 78 seconds. A reading Prometheus did not return is skipped,
    // not pushed as 0.
    const GPU_HIST = 26;
    const push = (hist, v) =>
      v == null ? hist : [...hist, Math.round(v)].slice(-GPU_HIST);
    const pollGpu = () =>
      PX.api
        .gpu()
        .then((real) => {
          setGpu((g) => ({
            ...g,
            ...real,
            utilHist: push(g.utilHist, real.util),
            tempHist: push(g.tempHist, real.temp),
          }));
          loadOk('gpu');
        })
        .catch((e) => loadErr('gpu', e));
    // Live: read once now rather than leaving the panel blank for the first
    // interval.
    if (PX.api.isLive()) pollGpu();
    const feedTimer = setInterval(() => {
      // Live mode's feed is driven by the real /api/pipeline/events poll
      // (effect below); the random simulator is mock-only.
      if (PX.api.isLive()) return;
      const tpl =
        PX.liveTemplates[Math.floor(Math.random() * PX.liveTemplates.length)]();
      const line = {
        ...tpl,
        ts: PX.nextTs(),
        fresh: true,
        key: 'live' + feedKey.current++,
      };
      setFeed((f) => [line, ...f].slice(0, 40));
      setClock(PX.hhmmss(PX.now));
      setTimeout(
        () =>
          setFeed((f) =>
            f.map((x) => (x.key === line.key ? { ...x, fresh: false } : x))
          ),
        1200
      );
    }, 5200);
    const gpuTimer = setInterval(() => {
      // Live: poll the real nvidia_gpu_* gauges (api.gpu) and shift the real
      // reading into the sparkline history. Mock: subtle local jitter so the
      // gauges feel alive without a backend.
      if (PX.api.isLive()) {
        pollGpu();
        return;
      }
      setGpu((g) => {
        const util = Math.max(
          40,
          Math.min(96, g.util + (Math.random() * 10 - 5))
        );
        const temp = Math.max(
          58,
          Math.min(82, g.temp + (Math.random() * 2 - 1))
        );
        const power = Math.max(
          360,
          Math.min(560, g.power + (Math.random() * 30 - 15))
        );
        return {
          ...g,
          util: Math.round(util),
          temp: Math.round(temp),
          power: Math.round(power),
          utilHist: [...g.utilHist.slice(1), Math.round(util)],
        };
      });
    }, 3000);
    return () => {
      clearInterval(feedTimer);
      clearInterval(gpuTimer);
    };
  }, []);

  // ── Live: wall clock tick ─────────────────────────────────────────────
  // Dedicated 1s interval so the clock advances on a QUIET system too. It
  // used to piggyback on the pipeline-events poll below, which setClock'd
  // only when NEW events arrived — the displayed time froze at the last
  // event's arrival (observed 2026-08-31, sibling of the #3510 wall-date
  // freeze). Mock stays simulator-driven: the feed timer above advances
  // the simulated PX.now and sets the clock from it.
  useE(() => {
    if (!PX.api.isLive()) return undefined;
    const id = setInterval(() => setClock(PX.hhmmss(new Date())), 1000);
    return () => clearInterval(id);
  }, []);

  // ── Live: real audit feed (GET /api/pipeline/events) ──────────────────
  // Task 9 exception (stays a bespoke effect): not a clean fetch→setState —
  // it dedups against a seen-id ref, prepends+slices a rolling buffer, and
  // runs a fresh-flag fade animation. No <Freshness> badge (the
  // feed is a live stream, not a snapshot panel).
  // Mock keeps the local simulator above. On live we poll the real pipeline
  // events (QA decisions, rewrites, task lifecycle), map them to feed lines in
  // the adapter, and prepend new ones — deduped by audit_log event id — so the
  // feed shows ACTUAL decisions, never fabricated lines (feedback_no_dummy_data).
  useE(() => {
    if (!PX.api.isLive()) return undefined;
    let alive = true;
    const seen = new Set();
    const tick = async () => {
      try {
        const lines = await PX.api.pipelineEvents();
        if (!alive || !Array.isArray(lines)) return;
        loadOk('events');
        const incoming = lines.filter(
          (l) => l && l.id != null && !seen.has(l.id)
        );
        if (!incoming.length) return;
        incoming.forEach((l) => seen.add(l.id));
        const add = incoming.map((l) => ({
          ...l,
          fresh: true,
          key: 'ev' + l.id,
        }));
        // Skip lines already on screen: a sign-in refetch (epoch) restarts
        // this effect with an empty `seen`, and the same event must not be
        // prepended twice.
        setFeed((f) => {
          const have = new Set(f.map((x) => x.key));
          return [...add.filter((l) => !have.has(l.key)), ...f].slice(0, 40);
        });
        add.forEach((l) =>
          setTimeout(() => {
            if (alive)
              setFeed((g) =>
                g.map((x) => (x.key === l.key ? { ...x, fresh: false } : x))
              );
          }, 1200)
        );
      } catch (e) {
        /* leave the feed as-is on a transient error; the panel says "no
           data" only if this read has never worked */
        loadErr('events', e);
      }
    };
    tick();
    const id = setInterval(tick, 5000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [epoch]);

  // A failed-read toast, unless the console is signed out: then every authed
  // read fails for that one reason and the banner already names it.
  const signedOutNow = () => {
    const a = PX.api.authState().status;
    return a === 'missing' || a === 'rejected';
  };
  const failToast = (label, e) => {
    if (signedOutNow()) return;
    pushToast(`${label} — ${e.message}`, 'red', '✕');
  };
  // The same rule for views that raise their own toasts (Chat): drop an error
  // toast while signed out. Anything else, and everything once signed in,
  // goes through untouched.
  const authQuietToast = (msg, tone, glyph) => {
    if (tone === 'red' && signedOutNow()) return;
    pushToast(msg, tone, glyph);
  };

  // ── Live: load real pending approvals into the inbox ──────
  // Task 9 exception (stays a bespoke effect): writes TWO states — it maps the
  // approvals via approvalToInbox into `inbox` AND sets `approved` from a second
  // list call. One usePolledResource can't own two states, so it stays hand-rolled.
  // In live mode the inbox shows ONLY real /api/tasks/pending-approval rows.
  // It replaces only its own rows: social, gates and media have loaders below.
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const [pending, appr] = await Promise.all([
          PX.api.listApprovals(),
          PX.api.listTasks('?status=approved&limit=50'),
        ]);
        if (!alive) return;
        // pending-approval now returns the canonical {items,…} envelope (poindexter#745).
        const approvals = ((pending && pending.items) || []).map(
          approvalToInbox
        );
        setInbox((prev) =>
          window.PXInbox.replaceKind(prev, 'approve', approvals)
        );
        // GET /api/tasks now returns the canonical {items,…} envelope (poindexter#745).
        setApproved((Array.isArray(appr) ? appr : appr && appr.items) || []);
        loadOk('approvals');
      } catch (e) {
        loadErr('approvals', e);
        failToast('Approvals load failed', e);
      }
    };
    load();
    const timer = setInterval(load, 5 * 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: load real tasks into the Pipeline panel ─────────
  // Task 9 exception (stays a bespoke effect): not a plain setState — it maps
  // rows via taskToRow then MERGES them into the existing pipeline shape with
  // withLiveCounts (functional update over prior state), so it stays hand-rolled.
  // Maps /api/tasks rows → the panel task shape and derives per-block counts
  // from each task's current `stage` (the real graph_def node). Mock mode is
  // untouched. Polls on the same 5-min cadence as approvals.
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await PX.api.listTasks('?limit=50');
        if (!alive) return;
        // GET /api/tasks now returns the canonical {items,…} envelope (poindexter#745).
        const rows = ((res && res.items) || []).map(taskToRow);
        setPipeline((p) => withLiveCounts(p, rows));
        loadOk('tasks');
      } catch (e) {
        loadErr('tasks', e);
        failToast('Tasks load failed', e);
      }
    };
    load();
    const timer = setInterval(load, 5 * 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: real embedding corpus (GET /api/memory/stats) ───
  // Task 9 exception (stays a bespoke effect): the `brain` state is fed by TWO
  // effects — this corpus fetch AND the brain-daemon-activity fetch below — each
  // a functional merge into the shared state. Two resources can't own one state,
  // so both stay hand-rolled (a future combine-into-one-resource could migrate them).
  // Maps total + by_source_table + by_writer onto the Brain panel. The spread
  // below is safe ONLY because memoryStats() maps just the embedding-corpus
  // slice (contract-pinned in contracts.manifest.js) — a key outside that slice
  // would clobber the brain-activity effect's fields on every resolve.
  // Mock mode keeps PX.brain. 60s cadence (the corpus grows slowly).
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await PX.api.memoryStats();
        if (!alive || !res) return;
        setBrain((prev) => ({ ...prev, ...res }));
        loadOk('memory');
      } catch (e) {
        loadErr('memory', e);
        failToast('Memory stats load failed', e);
      }
    };
    load();
    const timer = setInterval(load, 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: brain daemon activity (GET /api/brain/stats) ───
  // Task 9 exception (stays a bespoke effect): second writer of the shared
  // `brain` state (see the memory-stats effect above) — stays hand-rolled.
  // Merges decisions_24h/7d + knowledge_total + recent_decisions into the same
  // brain state the corpus fetch above populates. Functional update avoids
  // overwriting the corpus fields. 5min cadence (brain cycles are ~5 min).
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await PX.api.brainActivity();
        if (!alive || !res) return;
        setBrain((prev) => ({
          ...prev,
          decisions24h: res.decisions_24h,
          decisions7d: res.decisions_7d,
          avgConfidence7d: res.avg_confidence_7d,
          lastCycleAt: res.last_cycle_at,
          knowledgeTotal: res.knowledge_total,
          decisions: (res.recent_decisions || []).map((d) => ({
            ts: d.created_at ? d.created_at.slice(11, 16) : '??:??',
            kind: d.outcome || 'decision',
            msg: d.decision,
            tone:
              d.confidence != null && d.confidence >= 0.8 ? 'cyan' : 'amber',
          })),
        }));
      } catch (_e) {
        /* honest-empty — panel keeps placeholders */
      }
    };
    load();
    const timer = setInterval(load, 5 * 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: social draft queue (GET /api/social/drafts) ───────
  // Task 9 exception (stays a bespoke effect): writes TWO states — `social` AND
  // `inbox` (pending drafts are mapped via draftToInbox and merged into the
  // action inbox). One resource can't own both, so it stays hand-rolled.
  // Fetches recent drafts for per-post per-platform visibility — granularity
  // the Grafana aggregate Prometheus counters don't provide. Pending drafts also
  // surface in the action inbox as kind='social' for inline approve/reject.
  // ?limit is a real server-side cap (social_post_drafts only grows — one row
  // per platform per post, tombstones never pruned). It's safe for the inbox
  // because the server sorts pending/failed ahead of created_at, so the cap can
  // only drop posted/rejected rows; counts come back as status_counts/total.
  // Mock: honest-empty (no fabricated rows per feedback_no_dummy_data). 60s cadence
  // (drafts move on the same scale as publishing tasks, not second-to-second).
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await PX.api.socialDrafts('?limit=50');
        if (!alive || !res) return;
        setSocial(res);
        // Action Inbox is the "act on this now" surface, so it only takes
        // drafts that would actually succeed — same condition approve_draft's
        // post-link gate checks server-side (post_status === 'published').
        // The Social tab keeps showing every draft, gated or not — approving
        // a not-yet-ready one there still works fine, it just 409s with the
        // real reason instead of the inbox pretending nothing's queued.
        const pendingDrafts = (res.drafts || []).filter(
          (d) => d.status === 'pending' && d.post_status === 'published'
        );
        setInbox((prev) =>
          window.PXInbox.replaceKind(
            prev,
            'social',
            pendingDrafts.map(draftToInbox)
          )
        );
        loadOk('social');
      } catch (e) {
        loadErr('social', e);
        failToast('Social drafts load failed', e);
      }
    };
    load();
    const timer = setInterval(load, 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: graph approval-gate queue (GET /api/gates/pending) ─
  // Task 9 exception (stays a bespoke effect): replace-by-kind merge into the
  // shared `inbox` state (same shape as the social-drafts effect above).
  // Tasks paused at an interrupt() gate — today that's seo_refresh runs at
  // seo_refresh_gate (approval-FIRST by design; the proposed title/meta wait
  // for operator sign-off before republish) — surface as kind='gate' for
  // inline approve/reject. Before this lane they only showed on the Trace
  // board with no action path, and parked runs silently accumulated. Mock:
  // honest-empty. 60s cadence (gate parks move on operator timescales).
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await PX.api.gatesPending();
        if (!alive || !res) return;
        const items = (res && res.items) || [];
        setInbox((prev) =>
          window.PXInbox.replaceKind(prev, 'gate', items.map(gateToInbox))
        );
        loadOk('gates');
      } catch (e) {
        loadErr('gates', e);
        failToast('Gate queue load failed', e);
      }
    };
    load();
    const timer = setInterval(load, 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── Live: merge the Gate-2 media queue into the Action Inbox ──
  // `media` (mediaR, above) already polls GET /api/media-approval/pending on
  // its own 60s cadence for the MediaPanel card — this closes the gap noted
  // on the approvals effect ("Other inbox kinds … stay empty … until their
  // own phases wire them"). Gate-2 items are exactly as operator-actionable
  // as approvals/social, so mirror them in too — same replace-by-kind merge
  // as the social-drafts effect above. Purely DERIVED off `media` (no extra
  // fetch): unlike the social merge, A.mediaApprove/A.mediaReject's optimistic
  // mediaR.mutate() already updates `media`, so this effect re-fires on its
  // own — those handlers don't need to also touch `inbox` directly.
  useE(() => {
    if (!PX.api.isLive()) return;
    const queue = (media && media.queue) || [];
    setInbox((prev) =>
      window.PXInbox.replaceKind(prev, 'media', queue.map(mediaToInbox))
    );
  }, [media]);

  // ── Live: KPI strip reads (GET /api/posts + /api/analytics/views +
  // GET /api/tasks?status=failed) ──
  // Task 9 exception (stays a bespoke effect): a 3-way Promise.all fan-in
  // (posts + views + failedTasks, each independently .catch→null) into one
  // `kpiReads` set — the KPI strip has no single panel header to badge, so it
  // stays hand-rolled rather than becoming a usePolledResource.
  // The overview KPIs are mostly a projection of state other panels already
  // load (cost → spend, inbox → awaiting-approval); these reads cover the
  // rest. posts → published-in-30d histogram AND avg-quality-30d (the
  // quality_score field landed on /api/posts 2026-07 via the
  // pipeline_versions seam); analytics(days=1) → page views over the last
  // 24h; failed tasks → 24h count windowed client-side in kpis.js (same
  // pattern as published-30d). On a read failure we store null so that KPI
  // renders honest-empty, never the mock value (feedback_no_dummy_data).
  // 5-min cadence — these move slowly.
  useE(() => {
    if (!PX.api.isLive()) return;
    let alive = true;
    const load = async () => {
      const [posts, views, failedTasks] = await Promise.all([
        PX.api.posts('?limit=100&published_only=true').catch(() => null),
        PX.api.analyticsViews('?days=1').catch(() => null),
        PX.api.listTasks('?status=failed&limit=100').catch(() => null),
      ]);
      if (!alive) return;
      setKpiReads({ posts, views, failedTasks });
    };
    load();
    const timer = setInterval(load, 5 * 60 * 1000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [epoch]);

  // ── ⌘K command palette ────────────────────────────────────
  useE(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // ── Scroll-spy for rail ───────────────────────────────────
  useE(() => {
    if (mode !== 'console') return;
    const el = mainRef.current;
    if (!el) return;
    const onScroll = () => {
      const cTop = el.getBoundingClientRect().top + 130;
      let cur = 'overview',
        best = -Infinity;
      for (const r of RAIL) {
        const s = document.getElementById('sec-' + r.id);
        if (!s) continue;
        const t = s.getBoundingClientRect().top;
        if (t <= cTop && t > best) {
          best = t;
          cur = r.id;
        }
      }
      setActive(cur);
    };
    el.addEventListener('scroll', onScroll);
    return () => el.removeEventListener('scroll', onScroll);
  }, [mode]);

  // ── #trace/<task_id> deep-link routing (the alert→trace target, R4) ──
  // On load + hashchange, jump straight into the deep-dive when the URL names a
  // task. Lets a Telegram/Discord alert link land the operator on the exact run.
  useE(() => {
    const applyHash = () => {
      const m = (location.hash || '').match(/^#trace\/(.+)$/);
      if (m) {
        setTraceTaskId(decodeURIComponent(m[1]));
        setMode('tracedetail');
      }
    };
    applyHash();
    window.addEventListener('hashchange', applyHash);
    return () => window.removeEventListener('hashchange', applyHash);
  }, []);

  const scrollToSec = (id) => {
    const el = mainRef.current,
      sec = document.getElementById('sec-' + id);
    if (!el || !sec) return;
    const top =
      el.scrollTop +
      (sec.getBoundingClientRect().top - el.getBoundingClientRect().top) -
      10;
    el.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  };

  const goTo = (id) => {
    // Cofounder is a full-page mode (like Settings), not a scroll section.
    if (id === 'cofounder') {
      setMode('cofounder');
      setActive('cofounder');
      return;
    }
    if (mode !== 'console') {
      setMode('console');
      setActive(id);
      setTimeout(() => scrollToSec(id), 90);
      return;
    }
    scrollToSec(id);
    setActive(id);
  };

  // ── Action handlers ───────────────────────────────────────
  const removeInbox = (id) => setInbox((x) => x.filter((i) => i.id !== id));
  const pushFeed = (tag, html) => {
    const line = {
      tag,
      html,
      ts: PX.hhmmss(PX.now),
      fresh: true,
      key: 'act' + feedKey.current++,
    };
    setFeed((f) => [line, ...f].slice(0, 40));
    setTimeout(
      () =>
        setFeed((f) =>
          f.map((x) => (x.key === line.key ? { ...x, fresh: false } : x))
        ),
      1200
    );
  };
  const closeDrawer = () => setEntity(null);

  // ── Task-trace navigation + actions ───────────────────────
  const openTrace = (taskId) => {
    setTraceTaskId(taskId);
    setMode('tracedetail');
    location.hash = 'trace/' + encodeURIComponent(taskId);
  };
  const backFromTrace = () => {
    setMode('trace');
    if ((location.hash || '').indexOf('#trace/') === 0) location.hash = '';
  };
  // taskId-scoped approve/reject/publish for the deep-dive header (A.* takes
  // inbox entities; the deep-dive only has a task id). The deep-dive's own 6s
  // poll reconciles the header/actions after the write.
  const traceAction = async (kind, taskId) => {
    try {
      if (kind === 'approve') {
        await PX.api.approve(taskId);
        pushToast('Approved — staged (not published)', 'mint', '✓');
        pushFeed(
          ['mint', 'APPROVE'],
          `operator approved <b>#${taskId}</b> → staged`
        );
      } else if (kind === 'reject' || kind === 'reject_final') {
        // Two distinct gates, same as the drawer: reject → rejected_retry
        // (regenerates), reject_final → rejected_final (closed out).
        const final = kind === 'reject_final';
        await PX.api.reject(taskId, '', { final });
        pushToast(
          final
            ? 'Rejected for good — will not regenerate'
            : 'Rejected — sent back to edit',
          'amber',
          '⚠'
        );
        pushFeed(
          ['amber', 'REVIEW'],
          `operator rejected <b>#${taskId}</b>` +
            (final ? ' — final, no regen' : ' → regenerating')
        );
      } else if (kind === 'publish') {
        await PX.api.publishTask(taskId);
        pushToast('Published — is live', 'mint', '✓');
        pushFeed(['mint', 'PUBLISH'], `operator published <b>#${taskId}</b>`);
      }
    } catch (err) {
      pushToast(`${kind} failed — ${err.message}`, 'red', '✕');
    }
  };
  // Langfuse escape hatch: resolve the task's newest trace via the existing
  // /api/traces proxy (web_url is built server-side) and open it. No fabricated
  // URL — if the task has no trace yet, say so honestly.
  const traceLangfuse = async (session) => {
    if (!session) return;
    try {
      const r = await PX.api.traces(
        '?task_id=' + encodeURIComponent(session) + '&limit=1'
      );
      const t = r && r.traces && r.traces[0];
      const url = t && (t.web_url || t.url);
      if (url) window.open(url, '_blank', 'noopener');
      else pushToast('No Langfuse trace for this task yet', 'amber', '⚠');
    } catch (err) {
      pushToast(`Langfuse lookup failed — ${err.message}`, 'red', '✕');
    }
  };

  const A = {
    // Approve STAGES the task (auto_publish=false). Optimistic remove + roll
    // back on failure. Publish is a separate gate (below).
    approve: async (e) => {
      const prev = inbox;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.approve(e.id);
        pushToast(
          `Approved — “${trunc(e.title)}” staged (not published)`,
          'mint',
          '✓'
        );
        pushFeed(
          ['mint', 'APPROVE'],
          `operator approved <b>${trunc(e.title)}</b> → staged`
        );
        // Surface it in the ready-to-publish list (the poll reconciles later).
        setApproved((a) => [
          { id: e.id, title: e.title, quality: e.detail?.quality },
          ...a.filter((t) => t.id !== e.id),
        ]);
      } catch (err) {
        setInbox(prev);
        pushToast(`Approve failed — ${err.message}`, 'red', '✕');
      }
    },
    // Publish SHIPS a staged task — the deliberate second gate after approve.
    publish: async (e) => {
      closeDrawer();
      try {
        await PX.api.publishTask(e.id);
        setApproved((a) => a.filter((t) => t.id !== e.id));
        pushToast(`Published — “${trunc(e.title)}” is live`, 'mint', '✓');
        pushFeed(
          ['mint', 'PUBLISH'],
          `operator published <b>${trunc(e.title)}</b>`
        );
      } catch (err) {
        pushToast(`Publish failed — ${err.message}`, 'red', '✕');
      }
    },
    // `opts.final` → rejected_final (no regen). Omitted/false → rejected_retry,
    // so the row-level ✕ quick-reject stays the recoverable one. Callers that
    // pass a single arg (panels.jsx `onReject(it)`) get retry by construction.
    reject: async (e, opts = {}) => {
      const final = !!opts.final;
      const prev = inbox;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.reject(e.id, e.detail?.feedback || '', { final });
        pushToast(
          final
            ? 'Rejected for good — will not regenerate'
            : 'Rejected — sent back to edit',
          'amber',
          '⚠'
        );
        pushFeed(
          ['amber', 'REVIEW'],
          `operator rejected <b>${trunc(e.title || '#' + (e.detail?.task || ''))}</b>` +
            (final ? ' — final, no regen' : ' → regenerating')
        );
      } catch (err) {
        setInbox(prev);
        pushToast(`Reject failed — ${err.message}`, 'red', '✕');
      }
    },
    // The surgical image path (drawer · Images): fix images on an
    // awaiting_approval draft WITHOUT a reject — the body is never touched
    // and the task stays in the inbox. Both return the API result on success
    // and null on failure (the drawer branches its busy state on that);
    // toasts live here so an outcome lands even if the drawer has closed.
    //
    // rebuildImages queues the async image_rebuild pipeline job — every
    // image re-planned from the article text. Success closes the drawer:
    // there is nothing more to do on this post until the job lands and the
    // draft comes back with fresh images.
    rebuildImages: async (e, opts = {}) => {
      try {
        const res = await PX.api.rebuildImages(e.id, opts);
        closeDrawer();
        const jobId = String((res && res.task_id) || '').slice(0, 8);
        pushToast(
          `Image rebuild queued${jobId ? ` (job ${jobId})` : ''} — “${trunc(
            e.title
          )}” stays here and refreshes when it lands`,
          'cyan',
          '✓'
        );
        pushFeed(
          ['cyan', 'IMAGES'],
          `operator queued image rebuild for <b>${trunc(e.title)}</b>` +
            (jobId ? ` → job <b>${jobId}</b>` : '')
        );
        return res;
      } catch (err) {
        pushToast(`Image rebuild failed — ${err.message}`, 'red', '✕');
        return null;
      }
    },
    // regenImage renders ONE image in-request (slow — a real GPU render) and
    // swaps it into the draft. The drawer stays open and repaints its strip
    // from the returned new_url; a featured swap also syncs the inbox row's
    // thumbnail so the strip and the row can't disagree until the next poll.
    regenImage: async (e, which, prompt) => {
      try {
        const res = await PX.api.regenImage(e.id, which, prompt);
        pushToast(
          `${which === 'featured' ? 'Featured image' : `Image ${which}`} regenerated — draft updated`,
          'mint',
          '✓'
        );
        pushFeed(
          ['cyan', 'IMAGES'],
          `operator regenerated <b>${which}</b> on <b>${trunc(e.title)}</b>`
        );
        if (which === 'featured' && res && res.new_url) {
          setInbox((rows) =>
            rows.map((r) =>
              r.id === e.id
                ? {
                    ...r,
                    detail: { ...r.detail, featured_image_url: res.new_url },
                  }
                : r
            )
          );
        }
        return res;
      } catch (err) {
        pushToast(`Image regen failed — ${err.message}`, 'red', '✕');
        return null;
      }
    },
    // Schedule = approve + a publish slot, in one call. The server stages
    // the post and hands it to scheduling_service.assign_slot, which owns
    // the (posts.status='scheduled', published_at) pair that
    // scheduled_publisher polls — that pair is the ONLY thing that makes a
    // post publish later, so this is the only write that counts.
    //
    // Until 2026-08-08 this was a three-line stub: it dropped the row from
    // the local inbox and toasted "Scheduled for 09:00 tomorrow" without
    // calling anything. Nothing was ever scheduled, and the row silently
    // came back on the next poll. Two rules fell out of that and both are
    // load-bearing here: never toast success ahead of the response, and
    // report the slot the SERVER committed (`scheduled_for`), never the one
    // we asked for.
    schedule: async (e, when) => {
      if (!(when instanceof Date) || !isFinite(when.getTime())) {
        pushToast('Pick a publish time first', 'amber', '⚠');
        return;
      }
      const prev = inbox;
      removeInbox(e.id);
      closeDrawer();
      try {
        const res = await PX.api.approve(e.id, {
          publish_at: when.toISOString(),
        });
        // A staging or slot failure still returns 200 (the approve itself
        // committed), so an absent `scheduled_for` is the signal that the
        // post is approved but NOT queued. Surfacing it as amber keeps the
        // operator from believing a slot exists that doesn't.
        if (res && res.scheduled_for) {
          const at = new Date(res.scheduled_for);
          pushToast(
            `Scheduled — “${trunc(e.title)}” publishes ${at.toLocaleString([], {
              weekday: 'short',
              month: 'short',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })}`,
            'cyan',
            '✓'
          );
          pushFeed(
            ['cyan', 'SCHEDULE'],
            `operator scheduled <b>${trunc(e.title)}</b> → ${at.toISOString()}`
          );
          // Show it in the queue panel now instead of up to 60s later.
          // This mirrors state the server already confirmed (not an
          // optimistic guess), and the next poll reconciles regardless.
          scheduleR.mutate((s) => {
            const base = s || {};
            const rows = [
              ...(base.rows || []).filter((r) => r.post_id !== res.post_id),
              {
                post_id: res.post_id,
                slug: res.post_slug,
                title: e.title,
                published_at: res.scheduled_for,
                status: 'scheduled',
              },
            ];
            return { ...base, rows, count: rows.length };
          });
        } else {
          // `message` is already a complete sentence from the route
          // ("Approved, but NOT scheduled — <reason>") so it renders
          // verbatim; prefixing it here double-printed the lede.
          pushToast(
            (res && res.message) ||
              'Approved, but the slot did not take — check the queue',
            'amber',
            '⚠'
          );
          // It IS approved, so it belongs in the ready-to-publish list even
          // though the slot failed — otherwise it vanishes from every
          // surface until the next poll.
          setApproved((a) => [
            { id: e.id, title: e.title, quality: e.detail?.quality },
            ...a.filter((t) => t.id !== e.id),
          ]);
        }
      } catch (err) {
        setInbox(prev);
        pushToast(`Schedule failed — ${err.message}`, 'red', '✕');
      }
    },
    // Real task actions (mock-safe: PX.api.* return mock {ok:true} offline).
    // retry → PUT /api/tasks/{id}/status {status:'pending'} (the flow re-claims
    // it; also clears a poisoned LangGraph checkpoint server-side). cancel →
    // DELETE /api/tasks/{id}. Optimistic pipeline update; roll a red toast on error.
    retry: async (e) => {
      const id = e.detail?.task || e.id;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.retryTask(id);
        setPipeline((p) => ({
          ...p,
          tasks: (p.tasks || []).map((t) =>
            t.id === id ? { ...t, status: 'run' } : t
          ),
        }));
        pushToast(`Task #${id} re-queued from failed stage`, 'cyan', '↻');
        pushFeed(['cyan', 'PIPELINE'], `operator retried <b>#${id}</b>`);
      } catch (err) {
        pushToast(`Retry failed — ${err.message}`, 'red', '✕');
      }
    },
    kill: async (e) => {
      const id = e.detail?.task || e.id;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.killTask(id);
        setPipeline((p) => ({
          ...p,
          tasks: (p.tasks || []).filter((t) => t.id !== id),
        }));
        pushToast(`Task #${id} cancelled`, 'red', '✕');
        pushFeed(['red', 'PIPELINE'], `operator cancelled <b>#${id}</b>`);
      } catch (err) {
        pushToast(`Cancel failed — ${err.message}`, 'red', '✕');
      }
    },
    skipStage: (e) => {
      removeInbox(e.id);
      closeDrawer();
      pushToast('Stage skipped, advancing task', 'amber', '⚠');
    },
    ack: (e) => {
      removeInbox(e.id);
      closeDrawer();
      pushToast('Alert acknowledged', 'cyan', '✓');
      pushFeed(
        ['cyan', 'ALERT'],
        `operator acked <b>${e.detail?.probe || e.title}</b>`
      );
    },
    snooze: (e) => {
      removeInbox(e.id);
      closeDrawer();
      pushToast('Snoozed 1 hour', 'cyan', '✓');
    },
    fix: (e) => {
      removeInbox(e.id);
      closeDrawer();
      pushToast('Fix applied — re-probing surface', 'mint', '✓');
      pushFeed(
        ['mint', 'REMEDIATE'],
        `operator applied URL fix · <b>${e.detail?.surface || ''}</b>`
      );
      servicesR.mutate((s) =>
        s.map((x) =>
          x.name === 'prefect-server'
            ? { ...x, status: 'ok', metric: 'starting…' }
            : x
        )
      );
    },
    runProbe: (e) => {
      closeDrawer();
      pushToast('Probe re-running…', 'cyan', '◐');
      pushFeed(
        ['cyan', 'PROBE'],
        `operator triggered <b>${e.detail?.probe || 'probe'}</b>`
      );
    },
    // Real round-trip via the operator-triggered restart intent queue
    // (poindexter#909) — the worker has no docker.sock, so this queues a
    // row brain's own poll loop claims + executes, then reflects the
    // ACTUAL outcome (never an assumed one). host:true rows (ollama) have
    // no container to restart at all — say so instead of pretending.
    restart: async (s) => {
      closeDrawer();
      if (s.host || !s.container) {
        pushToast(
          `${s.name} runs on the host, not in docker — restart it manually`,
          'amber',
          '⚠'
        );
        return;
      }
      pushToast(`Restarting ${s.name}…`, 'cyan', '↻');
      servicesR.mutate((arr) =>
        arr.map((x) =>
          x.name === s.name ? { ...x, metric: 'restarting…' } : x
        )
      );
      try {
        const row = await PX.api.restartService(s.container);
        if (row && row.status === 'done') {
          pushToast(`${s.name} restarted`, 'mint', '✓');
          pushFeed(
            ['mint', 'REMEDIATE'],
            `operator restarted <b>${s.name}</b>`
          );
        } else if (row && row.status === 'failed') {
          pushToast(
            `${s.name} restart failed — ${row.detail || 'see logs'}`,
            'red',
            '✕'
          );
          pushFeed(['red', 'REMEDIATE'], `restart FAILED for <b>${s.name}</b>`);
        } else {
          // Queued but not confirmed within the poll window — honest
          // uncertainty, not a fabricated success (the next Service Health
          // poll settles the real status either way).
          pushToast(
            `${s.name} restart still in progress — check Service Health shortly`,
            'amber',
            '◐'
          );
        }
      } catch (err) {
        pushToast(`Restart failed — ${err.message}`, 'red', '✕');
      }
    },
    probe: (s) => {
      closeDrawer();
      pushToast(`Probing ${s.name}…`, 'cyan', '◐');
    },
    logs: (s) => {
      pushToast(`Streaming ${s.name} logs`, 'cyan', '▤');
    },
    embed: () => {
      closeDrawer();
      pushToast('Embed cycle triggered', 'cyan', '⚡');
      pushFeed(
        ['cyan', 'BRAIN'],
        `operator triggered <b>embed cycle</b> · 24 queued`
      );
    },
    runPipeline: () => {
      closeDrawer();
      pushToast('Pipeline run triggered', 'cyan', '▶');
      pushFeed(['cyan', 'PIPELINE'], `operator triggered <b>pipeline run</b>`);
    },
    openPrefect: () => pushToast('Opening Prefect UI…', 'cyan', '↗'),
    editBudget: () =>
      pushToast('Budget editing — coming in detail view', 'cyan', '✎'),
    openLemon: () => pushToast('Opening Lemon Squeezy dashboard…', 'cyan', '↗'),
    // Gate-2 decide (POST /api/media-approval/{post_id}/{medium}/decide).
    // Optimistic queue removal + gate2Pending decrement, rolled back on failure.
    // approved=true clears the asset for dispatch; reject sends it to regenerate.
    mediaApprove: async (it) => {
      const prev = media;
      mediaR.mutate((m) => ({
        ...m,
        queue: (m.queue || []).filter((q) => q.id !== it.id),
        gate2Pending: Math.max(0, (m.gate2Pending || 0) - 1),
      }));
      closeDrawer();
      try {
        await PX.api.mediaDecide(it.post_id || it.id, it.medium, true);
        pushToast(
          `${it.title ? trunc(it.title) : 'Media'} approved · cleared for dispatch`,
          'mint',
          '✓'
        );
        pushFeed(
          ['mint', 'MEDIA'],
          `operator approved <b>${it.medium || 'media'}</b> · ${trunc(it.title || '', 36)}`
        );
      } catch (err) {
        mediaR.mutate(() => prev);
        pushToast(`Media approve failed — ${err.message}`, 'red', '✕');
      }
    },
    // opts.reason is a code from the drawer's reason chips (media_reject_reasons),
    // opts.notes the optional free text. The list surfaces open the drawer's
    // reason panel rather than calling this bare, so a reject says why.
    mediaReject: async (it, opts = {}) => {
      const prev = media;
      mediaR.mutate((m) => ({
        ...m,
        queue: (m.queue || []).filter((q) => q.id !== it.id),
        gate2Pending: Math.max(0, (m.gate2Pending || 0) - 1),
      }));
      closeDrawer();
      try {
        await PX.api.mediaDecide(
          it.post_id || it.id,
          it.medium,
          false,
          opts.notes || '',
          opts.reason || ''
        );
        pushToast(
          `${it.medium || 'Media'} rejected${opts.reason ? ` (${opts.reason})` : ''} — will regenerate`,
          'amber',
          '⚠'
        );
        pushFeed(
          ['amber', 'MEDIA'],
          `operator rejected <b>${it.medium || 'media'}</b>${opts.reason ? ` (${opts.reason})` : ''} · ${trunc(it.title || '', 36)}`
        );
      } catch (err) {
        mediaR.mutate(() => prev);
        pushToast(`Media reject failed — ${err.message}`, 'red', '✕');
      }
    },
    // Graph approval gates (kind='gate' — POST /api/gates/pending/{id}/…).
    // Approve records the approval and the server resumes the paused graph
    // from its checkpoint in the background (202). Optimistic remove; a
    // FAILED resume rolls the approval back server-side, so the row honestly
    // reappears on the next 60s gatesPending poll — no client bookkeeping.
    gateApprove: async (e) => {
      const prev = inbox;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.gateApprove(e.id);
        pushToast(
          `Approved — resuming past ${e.detail?.gate_name || 'gate'}`,
          'mint',
          '✓'
        );
        pushFeed(
          ['mint', 'GATE'],
          `operator approved <b>${escHtml(trunc(e.title))}</b> → pipeline resuming`
        );
      } catch (err) {
        setInbox(prev);
        pushToast(`Gate approve failed — ${err.message}`, 'red', '✕');
      }
    },
    gateReject: async (e) => {
      const prev = inbox;
      removeInbox(e.id);
      closeDrawer();
      try {
        await PX.api.gateReject(e.id, e.detail?.feedback || '');
        pushToast(`Rejected — run dismissed`, 'amber', '⚠');
        pushFeed(
          ['amber', 'GATE'],
          `operator rejected <b>${escHtml(trunc(e.title))}</b> at ${e.detail?.gate_name || 'gate'}`
        );
      } catch (err) {
        setInbox(prev);
        pushToast(`Gate reject failed — ${err.message}`, 'red', '✕');
      }
    },
    // Reschedule a scheduled post by a duration (PATCH /api/scheduling/shift).
    // Optimistic: shift the row's published_at locally, roll back on failure.
    scheduleShift: async (postId, byDelta) => {
      const prev = schedule;
      const neg = byDelta.trim().startsWith('-');
      const mm = byDelta.match(/(\d+)\s*hour/i);
      const dMs = (mm ? parseInt(mm[1], 10) : 0) * 3600000 * (neg ? -1 : 1);
      scheduleR.mutate((s) => ({
        ...s,
        rows: (s.rows || []).map((r) =>
          r.post_id === postId
            ? {
                ...r,
                published_at: new Date(
                  new Date(r.published_at).getTime() + dMs
                ).toISOString(),
              }
            : r
        ),
      }));
      try {
        await PX.api.scheduleShift(byDelta, [postId]);
        pushToast(`Slot shifted ${byDelta}`, 'cyan', '↻');
      } catch (err) {
        scheduleR.mutate(() => prev);
        pushToast(`Reschedule failed — ${err.message}`, 'red', '✕');
      }
    },
    // ── Topics triage ─────────────────────────────────────
    // Pick a winner (operator_rank #1), resolve (advance winner → pipeline),
    // or reject (discard the batch). Optimistic with honest red-toast
    // rollback. Resolve requires a prior pick — the backend 400s an unranked
    // resolve and we surface that message verbatim.
    topicPick: async (b, c) => {
      const rest = (b.candidates || [])
        .filter((x) => x.id !== c.id)
        .map((x) => x.id);
      const ordered = [c.id, ...rest];
      const prev = topics;
      topicsR.mutate((t) => reRankBatch(t, b.batch_id, ordered));
      try {
        await PX.api.rankTopicBatch(b.batch_id, ordered);
        pushToast(
          `Picked “${trunc(c.operator_edited_topic || c.title)}” as winner`,
          'cyan',
          '★'
        );
        pushFeed(
          ['cyan', 'TOPICS'],
          `operator ranked <b>${trunc(c.title)}</b> #1 · ${b.niche_slug || ''}`
        );
      } catch (err) {
        topicsR.mutate(() => prev);
        pushToast(`Rank failed — ${err.message}`, 'red', '✕');
      }
    },
    topicResolve: async (b) => {
      const prev = topics;
      topicsR.mutate((t) => removeBatch(t, b.batch_id));
      try {
        await PX.api.resolveTopicBatch(b.batch_id);
        pushToast('Batch resolved — winner queued to pipeline', 'mint', '✓');
        pushFeed(
          ['mint', 'TOPICS'],
          `operator resolved batch <b>${String(b.batch_id).slice(0, 8)}</b> → pipeline`
        );
      } catch (err) {
        topicsR.mutate(() => prev);
        pushToast(`Resolve failed — ${err.message}`, 'red', '✕');
      }
    },
    topicReject: async (b) => {
      const prev = topics;
      topicsR.mutate((t) => removeBatch(t, b.batch_id));
      try {
        await PX.api.rejectTopicBatch(b.batch_id, '');
        pushToast(
          'Batch rejected — niche freed for a fresh sweep',
          'amber',
          '⚠'
        );
        pushFeed(
          ['amber', 'TOPICS'],
          `operator rejected batch <b>${String(b.batch_id).slice(0, 8)}</b>`
        );
      } catch (err) {
        topicsR.mutate(() => prev);
        pushToast(`Reject failed — ${err.message}`, 'red', '✕');
      }
    },
    launch: (t) => {
      if (t && t.url && t.url !== '#') {
        window.open(t.url, '_blank', 'noopener,noreferrer');
        pushToast(`Opening ${t.name}…`, 'cyan', '↗');
      } else {
        pushToast(
          `${(t && t.name) || 'Tool'} has no URL configured`,
          'amber',
          '⚠'
        );
      }
    },
    // Open the REAL tap-to-join URL (operator config, fetched from
    // app_settings.voice_agent_public_join_url — never hardcoded). Honest
    // toast when it's unset rather than faking a connection.
    voice: async () => {
      let url = '';
      try {
        url = await PX.api.voiceJoinUrl();
      } catch (_e) {
        url = '';
      }
      if (url) {
        window.open(url, '_blank', 'noopener,noreferrer');
        pushToast('Opening Poindexter voice…', 'cyan', '🎙');
      } else {
        pushToast(
          'Voice not configured — set voice_agent_public_join_url',
          'amber',
          '🎙'
        );
      }
    },
    // Trigger a full static-export rebuild (POST /api/export/rebuild): re-export
    // every static JSON to the CDN + ISR-revalidate the live site.
    rebuild: async () => {
      pushToast('Rebuilding static export…', 'cyan', '⟳');
      try {
        await PX.api.rebuildExport();
        pushToast('Static export rebuilt — site refreshing', 'mint', '✓');
        pushFeed(
          ['mint', 'PUBLISH'],
          'operator triggered <b>static export rebuild</b>'
        );
      } catch (err) {
        pushToast(
          'Rebuild failed — ' + (err && err.message ? err.message : 'error'),
          'red',
          '✕'
        );
      }
    },

    // ── Social draft approve / reject ──────────────────────
    // Accepts either a raw draft object (from SocialPanel) or an inbox item
    // (from ActionInbox / FeedMode) — detects by presence of `detail.draft`.
    socialApproveDraft: async (itemOrDraft) => {
      const draft =
        (itemOrDraft.detail && itemOrDraft.detail.draft) || itemOrDraft;
      const prevSocial = social;
      setSocial((s) => ({
        ...s,
        drafts: (s.drafts || []).filter((x) => x.id !== draft.id),
      }));
      setInbox((prev) => prev.filter((i) => i.id !== draft.id));
      closeDrawer();
      try {
        await PX.api.socialDraftAction(draft.id, 'approve');
        pushToast(
          `${draft.platform} draft approved — queued for Postiz`,
          'mint',
          '✓'
        );
        pushFeed(
          ['mint', 'SOCIAL'],
          `operator approved <b>${escHtml(draft.platform)}</b> draft · enqueued`
        );
      } catch (err) {
        setSocial(prevSocial);
        setInbox((prev) => [...prev, draftToInbox(draft)]);
        pushToast(`Social approve failed — ${err.message}`, 'red', '✕');
      }
    },
    socialRejectDraft: async (itemOrDraft) => {
      const draft =
        (itemOrDraft.detail && itemOrDraft.detail.draft) || itemOrDraft;
      const prevSocial = social;
      setSocial((s) => ({
        ...s,
        drafts: (s.drafts || []).filter((x) => x.id !== draft.id),
      }));
      setInbox((prev) => prev.filter((i) => i.id !== draft.id));
      closeDrawer();
      try {
        await PX.api.socialDraftAction(draft.id, 'reject');
        pushToast(`${draft.platform} draft rejected`, 'amber', '⚠');
        pushFeed(
          ['amber', 'SOCIAL'],
          `operator rejected <b>${escHtml(draft.platform)}</b> draft`
        );
      } catch (err) {
        setSocial(prevSocial);
        setInbox((prev) => [...prev, draftToInbox(draft)]);
        pushToast(`Social reject failed — ${err.message}`, 'red', '✕');
      }
    },

    // ── Social draft schedule / unschedule ─────────────────
    // The time is typed, not picked: the backend accepts 'tomorrow 9am' /
    // 'next monday 14:00' / ISO, so a prompt beats shipping a date-picker
    // widget that can express less than the string parser already does.
    // No optimistic removal here — unlike approve/reject, the row STAYS in
    // the table (status pending → scheduled), so it just gets refetched.
    socialScheduleDraft: async (itemOrDraft) => {
      const draft =
        (itemOrDraft.detail && itemOrDraft.detail.draft) || itemOrDraft;
      const when = window.prompt(
        `When should the ${draft.platform} promo go out?\n` +
          `e.g. "tomorrow 9am", "next monday 14:00", "2026-08-09 09:00"`,
        draft.scheduled_at || 'tomorrow 9am'
      );
      if (!when) return;
      try {
        // The server resolves the spec, so the authoritative slot comes back
        // in the response rather than being guessed here.
        const res = await PX.api.socialDraftAction(draft.id, 'schedule', {
          when,
        });
        setSocial((s) => ({
          ...s,
          drafts: (s.drafts || []).map((x) =>
            x.id === draft.id
              ? {
                  ...x,
                  status: 'scheduled',
                  scheduled_at: (res && res.scheduled_at) || null,
                }
              : x
          ),
        }));
        // It's decided — it no longer belongs in the "act on this now" list.
        setInbox((prev) => prev.filter((i) => i.id !== draft.id));
        closeDrawer();
        pushToast(`${draft.platform} draft scheduled`, 'cyan', '⏱');
        pushFeed(
          ['cyan', 'SOCIAL'],
          `operator scheduled <b>${escHtml(draft.platform)}</b> draft · ` +
            `${escHtml(when)}`
        );
      } catch (err) {
        // 409 carries the reason (past time, unparseable, wrong status).
        pushToast(`Schedule failed — ${err.message}`, 'red', '✕');
      }
    },
    socialUnscheduleDraft: async (itemOrDraft) => {
      const draft =
        (itemOrDraft.detail && itemOrDraft.detail.draft) || itemOrDraft;
      const prevSocial = social;
      setSocial((s) => ({
        ...s,
        drafts: (s.drafts || []).map((x) =>
          x.id === draft.id
            ? { ...x, status: 'pending', scheduled_at: null }
            : x
        ),
      }));
      try {
        await PX.api.socialDraftAction(draft.id, 'unschedule');
        pushToast(
          `${draft.platform} draft unscheduled — back to pending`,
          'amber',
          '⚠'
        );
        pushFeed(
          ['amber', 'SOCIAL'],
          `operator unscheduled <b>${escHtml(draft.platform)}</b> draft`
        );
      } catch (err) {
        setSocial(prevSocial);
        pushToast(`Unschedule failed — ${err.message}`, 'red', '✕');
      }
    },
  };

  // No record, no drawer: a panel with no live source passes null (QA,
  // revenue), and a drawer body dereferences its record.
  const open = (type, data, extra) => {
    if (data == null) return;
    setEntity({ type, data, ...extra });
  };

  // ── Command palette commands (built from live state) ──────────────────
  const commands = useMemo(() => {
    const cmds = [];
    cmds.push({
      id: 'cofounder-open',
      group: 'Cofounder',
      icon: 'brain',
      label: 'Cofounder — open chat',
      hint: 'ask / act',
      run: () => goTo('cofounder'),
    });
    inbox
      .filter((i) => i.kind === 'approve')
      .forEach((i) => {
        cmds.push({
          id: 'apr-' + i.id,
          group: 'Approve',
          icon: 'check',
          label: 'Approve & publish — ' + trunc(i.title, 44),
          hint: 'Q' + (i.detail?.quality || ''),
          run: () => A.approve(i),
        });
      });
    inbox
      .filter((i) => i.kind === 'fail')
      .forEach((i) => {
        cmds.push({
          id: 'rty-' + i.id,
          group: 'Pipeline',
          icon: 'retry',
          label: 'Retry — ' + trunc(i.title, 44),
          hint: 'failed',
          run: () => A.retry(i),
        });
        cmds.push({
          id: 'kill-' + i.id,
          group: 'Pipeline',
          icon: 'kill',
          label: 'Kill — ' + trunc(i.title, 40),
          danger: true,
          run: () => A.kill(i),
        });
      });
    inbox
      .filter((i) => i.kind === 'alert')
      .forEach((i) => {
        cmds.push({
          id: 'ack-' + i.id,
          group: 'Alerts',
          icon: 'check',
          label: 'Acknowledge — ' + trunc(i.title, 42),
          run: () => A.ack(i),
        });
      });
    inbox
      .filter((i) => i.kind === 'drift')
      .forEach((i) => {
        cmds.push({
          id: 'fix-' + i.id,
          group: 'Alerts',
          icon: 'bolt',
          label: 'Apply fix — ' + trunc(i.title, 42),
          run: () => A.fix(i),
        });
      });
    services.forEach((s) => {
      cmds.push({
        id: 'rs-' + s.name,
        group: 'Services',
        icon: 'retry',
        label: 'Restart ' + s.name,
        hint:
          s.status === 'err'
            ? 'down'
            : s.status === 'warn'
              ? 'degraded'
              : 'healthy',
        danger: s.status === 'err',
        run: () => A.restart(s),
      });
    });
    cmds.push({
      id: 'embed',
      group: 'Run',
      icon: 'bolt',
      label: 'Trigger embed cycle',
      run: A.embed,
    });
    cmds.push({
      id: 'pipe',
      group: 'Run',
      icon: 'play',
      label: 'Trigger pipeline run',
      run: A.runPipeline,
    });
    [
      ['console', 'Console overview', 'overview'],
      ['trace', 'Task trace + feed', null],
      ['map', 'System map', null],
      ['wall', 'Wall display', null],
    ].forEach(([m, lbl]) => {
      cmds.push({
        id: 'view-' + m,
        group: 'Go to',
        icon:
          m === 'map'
            ? 'gpu'
            : m === 'wall'
              ? 'overview'
              : m === 'trace'
                ? 'pulse'
                : 'overview',
        label: lbl,
        hint: 'view',
        run: () => setMode(m),
      });
    });
    RAIL.forEach((r) =>
      cmds.push({
        id: 'nav-' + r.id,
        group: 'Go to',
        icon: r.icon,
        label: r.label,
        hint: 'section',
        run: () => goTo(r.id),
      })
    );
    cmds.push({
      id: 'set',
      group: 'Go to',
      icon: 'settings',
      label: 'App settings',
      hint: 'config',
      run: () => setMode('settings'),
    });
    PX.launcher.forEach((t) =>
      cmds.push({
        id: 'open-' + t.name,
        group: 'Launch',
        icon: 'link',
        label: 'Open ' + t.name,
        hint: t.sub,
        run: () => A.launch(t),
      })
    );
    cmds.push({
      id: 'voice',
      group: 'Launch',
      icon: 'play',
      label: 'Talk to Poindexter (voice)',
      hint: 'livekit',
      run: () => A.voice(),
    });
    cmds.push({
      id: 'rebuild',
      group: 'Actions',
      icon: 'refresh',
      label: 'Rebuild static export',
      hint: 'publish',
      run: () => A.rebuild(),
    });
    return cmds;
  }, [inbox, services]);

  // The inbox is merged from four reads. Each entry is [label, load record];
  // the inbox says "no data" while none has loaded and names any that has
  // not, so "inbox zero" is only ever said about reads that happened.
  const inboxLoads = [
    ['approvals', loadOf('approvals')],
    ['gates', loadOf('gates')],
    ['social drafts', loadOf('social')],
    ['media', mediaR],
  ];

  const sysState = useMemo(() => {
    // Live, and something this chip summarises has never been read: say so.
    // "ALL SYSTEMS NOMINAL" over an empty service list and an empty inbox is
    // a verdict nobody reached. Signed out outranks the rest because it is
    // the reason for it.
    if (PX.api.isLive()) {
      if (signedOut) return ['warn', 'NOT SIGNED IN'];
      if (
        window.PXR.unloaded(servicesR) ||
        window.PXR.unloaded(loadOf('approvals'))
      )
        return ['warn', 'NO DATA YET'];
    }
    if (services.some((s) => s.status === 'err'))
      return [
        'err',
        `${services.filter((s) => s.status === 'err').length} SERVICE DOWN`,
      ];
    // Prometheus did not answer: neither "down" nor "nominal" was measured.
    if (services.some((s) => s.unmeasured)) return ['warn', 'NO SERVICE DATA'];
    const open = inbox.length;
    if (open > 0) return ['warn', `${open} NEED ATTENTION`];
    return ['ok', 'ALL SYSTEMS NOMINAL'];
  }, [services, inbox, signedOut, servicesR.lastUpdatedAt, loads]);

  // Overview KPI strip. Mock: the static PX.kpis. Live: project the real reads
  // onto the strip via the pure mapper — spend from the SAME budget()-loaded
  // `cost` the Cost panel renders (so the two can't disagree), awaiting-approval
  // from the live `inbox`, published/quality/traffic/failed from the kpiReads
  // effect, and an honest '—' for anything whose read failed
  // (kpis.js / feedback_no_dummy_data).
  const kpis = useMemo(() => {
    if (!PX.api.isLive()) return PX.kpis;
    // null (→ '—') until the approvals read has loaded: a 0 from an inbox
    // nobody has fetched would read "inbox zero".
    const pendingApproval = window.PXR.unloaded(loadOf('approvals'))
      ? null
      : inbox.filter((i) => i.kind === 'approve').length;
    return PX.kpisFromLive(
      // Live base: ids + labels only, so no seed value can ride through.
      PX.base('kpis'),
      {
        // Unloaded budget → null → the spend tile's '—'.
        cost: costR.data,
        pendingApproval,
        posts: kpiReads.posts,
        views: kpiReads.views,
        failedTasks: kpiReads.failedTasks,
      },
      Date.now()
    );
  }, [costR.data, inbox, kpiReads, loads]);

  // The app grid. The banners are stacked ABOVE it by the .shell wrapper in
  // the return below (kept as a variable so this block's indentation, and
  // every open PR touching it, is left alone).
  const appNode = (
    <div className={`app gl-atmosphere mode-${mode}`}>
      {/* Rail */}
      <nav className="rail">
        <div className="rail__logo" title="Poindexter">
          P
        </div>
        {RAIL.map((r) => {
          const count =
            r.id === 'overview'
              ? inbox.length
              : r.id === 'services'
                ? services.filter((s) => s.status === 'err').length
                : r.id === 'topics'
                  ? ((topics && topics.items) || []).length
                  : r.id === 'social'
                    ? // Server-sent count over every row, not the returned
                      // page — a badge derived from a capped list undercounts.
                      // Falls back to deriving in mock mode (no status_counts).
                      (((social && social.status_counts) || {}).pending ??
                      ((social && social.drafts) || []).filter(
                        (d) => d.status === 'pending'
                      ).length)
                    : 0;
          return (
            <button
              key={r.id}
              className={`rail__btn ${active === r.id ? 'is-active' : ''}`}
              title={r.label}
              onClick={() => goTo(r.id)}
            >
              <Icon name={r.icon} size={19} />
              {count > 0 && <span className="rail__count">{count}</span>}
              <span className="rail__label">{r.label}</span>
            </button>
          );
        })}
        <span className="rail__spacer" />
        <button
          className={`rail__btn ${mode === 'settings' ? 'is-active' : ''}`}
          title="App settings"
          onClick={() => setMode('settings')}
        >
          <Icon name="settings" size={19} />
          <span className="rail__label">App Settings</span>
        </button>
      </nav>

      {/* Topbar */}
      <header className="topbar">
        <div className="topbar__title">
          <span className="topbar__eyebrow">
            {`// GLAD LABS · POINDEXTER V${POINDEXTER_VERSION}`}
          </span>
          <span className="topbar__crumb">
            OPERATOR <em>CONSOLE</em>
          </span>
        </div>
        <span className="topbar__spacer" />
        <div className="modeswitch">
          {[
            ['console', 'overview', 'Console'],
            ['cofounder', 'brain', 'Chat'],
            ['trace', 'pulse', 'Trace'],
            ['map', 'gpu', 'Map'],
            ['wall', 'overview', 'Wall'],
          ].map(([m, ic, lbl]) => (
            <button
              key={m}
              className={
                mode === m || (m === 'trace' && mode === 'tracedetail')
                  ? 'is-active'
                  : ''
              }
              onClick={() => setMode(m)}
              title={lbl}
            >
              <Icon name={ic} size={13} />
              <span className="lbl">{lbl}</span>
            </button>
          ))}
        </div>
        <button className="kbd-hint" onClick={() => setPaletteOpen(true)}>
          <Icon name="search" size={12} />
          Command<kbd>⌘K</kbd>
        </button>
        <button
          className={`sys-chip sys-chip--${sysState[0]}`}
          onClick={() => {
            setMode('console');
            goTo('overview');
          }}
        >
          <span className="dot" />
          {sysState[1]}
        </button>
        <div className="topbar__meta">
          <span>
            <span className="k">SYNC</span>{' '}
            <span
              className="live-dot"
              style={{
                verticalAlign: 'middle',
                opacity: window.PXR.isDisconnected(
                  window.PXR.ConnectionState.getState()
                )
                  ? 0.3
                  : 1,
              }}
            />{' '}
            {health && health.lastUpdatedAt
              ? window.agoLabel(health.lastUpdatedAt)
              : '—'}
          </span>
          <span className="tnum">{clock}</span>
        </div>
      </header>

      {/* Main */}
      <main className="main" ref={mainRef}>
        {mode === 'console' && (
          <div className="main__inner">
            <div id="sec-overview">
              {/* SYSTEM PULSE band — In Production / Background / Just Happened,
                  fed by the /api/activity ledger (Phase 1). Truly-running work
                  comes from the ledger, so terminal tasks never read as "in
                  flight" (the taskStatusKind over-mapping the mock band had).
                  fresh= carries the resource's stale flag: on a failed poll the
                  band retains last-good rows (deliberate) but must dress them
                  as stale — ages recompute from started_at each render, so a
                  retained row otherwise keeps aging like live work (a finished
                  run_taps job once sat in BACKGROUND for hours this way). */}
              <NowRunningBand
                activity={activity}
                fresh={activityR}
                onOpenTask={(t) => open('task', t)}
              />
              {/* Live in live mode (kpis memo → PX.kpisFromLive); PX.kpis in mock. */}
              <KpiStrip kpis={kpis} onOpen={(k) => open('kpi', k)} />
            </div>

            <div className="masonry masonry--overview">
              <div id="sec-overview-inbox">
                <ActionInbox
                  items={inbox}
                  loads={inboxLoads}
                  filter={filter}
                  setFilter={setFilter}
                  onOpen={(it) => open('inbox', it)}
                  onApprove={A.approve}
                  onReject={A.reject}
                  onRejectNotes={(it) =>
                    open('inbox', it, { openReject: true })
                  }
                  onRetry={A.retry}
                  onAck={A.ack}
                  onFix={A.fix}
                  onSocialApprove={(it) => A.socialApproveDraft(it)}
                  onSocialReject={(it) => A.socialRejectDraft(it)}
                  onMediaApprove={(it) => A.mediaApprove(it.detail)}
                  onMediaReject={(it) =>
                    open('inbox', it, { openReject: true })
                  }
                  onGateApprove={(it) => A.gateApprove(it)}
                  onGateReject={(it) => A.gateReject(it)}
                />
              </div>
              {approved.length > 0 && (
                <div id="sec-publish">
                  <PublishQueue items={approved} onPublish={A.publish} />
                </div>
              )}
              <div id="sec-schedule">
                <SchedulePanel
                  schedule={schedule}
                  onShift={A.scheduleShift}
                  fresh={scheduleR}
                />
              </div>
              <div id="sec-services">
                <ServiceGrid
                  services={services}
                  onOpen={(s) => open('service', s)}
                  onRestart={A.restart}
                  fresh={servicesR}
                />
              </div>
              <div id="sec-pipeline">
                <PipelinePanel
                  pipeline={pipeline}
                  load={loadOf('tasks')}
                  onOpen={() => open('pipeline', pipeline)}
                  onOpenTask={(t) => open('task', t)}
                  onRetry={A.retry}
                />
              </div>
              <div id="sec-topics">
                <TopicsPanel
                  topics={topics}
                  onPick={A.topicPick}
                  onResolve={A.topicResolve}
                  onReject={A.topicReject}
                  fresh={topicsR}
                />
              </div>
              <div id="sec-social">
                <SocialPanel
                  social={social}
                  load={loadOf('social')}
                  onApprove={A.socialApproveDraft}
                  onReject={A.socialRejectDraft}
                  onSchedule={A.socialScheduleDraft}
                  onUnschedule={A.socialUnscheduleDraft}
                />
              </div>
              <div id="sec-newsletter">
                <NewsletterPanel newsletter={newsletter} fresh={newsletterR} />
              </div>
              <div id="sec-gpu">
                <GpuHud
                  gpu={gpu}
                  load={loadOf('gpu')}
                  queue={gpuQueue}
                  queueFresh={gpuQueueR}
                  onOpen={() => open('gpu', gpu)}
                />
              </div>
              <div id="sec-media">
                <MediaPanel
                  media={media}
                  onOpenItem={(it) =>
                    open('inbox', {
                      kind: 'media',
                      detail: { ...it, stage: 'gate_2_review' },
                    })
                  }
                  onApprove={A.mediaApprove}
                  onReject={(it) =>
                    open(
                      'inbox',
                      {
                        kind: 'media',
                        detail: { ...it, stage: 'gate_2_review' },
                      },
                      { openReject: true }
                    )
                  }
                  fresh={mediaR}
                />
              </div>
              <div id="sec-revenue">
                {/* No live effect: there is no /api/revenue read. Mock shows
                    the seed's pre-revenue $0. Live gets null and the panel
                    says "no live source yet" and points at the Grafana
                    Revenue board: revenue_events has had a real producer
                    since 2026-09-22, so a hardcoded "$0 · PRE-REVENUE" here
                    was a figure the console never read. Wire a live effect
                    when a revenue route lands. */}
                <RevenuePanel
                  revenue={PX.base('revenue')}
                  onOpen={() => open('revenue', PX.base('revenue'))}
                />
              </div>
              <div id="sec-brain">
                <BrainPanel
                  brain={brain}
                  load={loadOf('memory')}
                  onOpen={() => open('brain', brain)}
                  onEmbed={A.embed}
                />
              </div>
              <div id="sec-qa">
                {/* No live effect: the console has no read for qa_gates or for
                    per-pass results. Mock shows the seed. Live gets null and
                    the panel says "no live source yet": the seed's rail list
                    is a hand copy that had drifted (13 rails, 2 marked hard)
                    from the real graph, and hard-vs-advisory is a DB value
                    (qa_gates.<rail>.required_to_pass) the console never read.
                    Its "Quality detail" drawer also showed the seed's pass
                    rates in live mode. Wire from qa_gates if a read lands. */}
                <QAPanel
                  qa={PX.base('qa')}
                  onOpen={() => open('qa', PX.base('qa'))}
                />
              </div>
              <div id="sec-seo">
                <SeoPanel seo={seo} fresh={seoR} />
              </div>
              <div id="sec-cost">
                <CostPanel
                  cost={cost}
                  onOpen={() => open('cost', cost)}
                  fresh={costR}
                />
              </div>
              <div id="sec-launch">
                <LauncherPanel tools={PX.launcher} onVoice={A.voice} />
              </div>
              <div id="sec-audit">
                <AuditFeed
                  lines={feed}
                  load={loadOf('events')}
                  onOpen={() =>
                    pushToast('Opening full audit log', 'cyan', '↗')
                  }
                />
              </div>
              <div id="sec-findings">
                <FindingsPanel
                  findings={findings}
                  onOpen={() => open('findings', findings)}
                  fresh={findingsR}
                />
              </div>
              {/* Each telemetry surface is its own masonry item. They used to
                  share one <div>, but a single 5-panel child is un-breakable
                  (break-inside: avoid) and ~5× taller than any other item, which
                  wrecks the column balancer (one lonely card in a column). The id
                  stays on the first for the Telemetry scroll-spy target. */}
              <div id="sec-telemetry">
                <HistoryPanel />
              </div>
              <div>
                <HardwarePanel />
              </div>
              <div>
                <DatabasePanel />
              </div>
              <div>
                <LogsPanel
                  logs={logs}
                  service={logFilter.service}
                  level={logFilter.level}
                  onFilter={(patch) =>
                    setLogFilter((f) => ({ ...f, ...patch }))
                  }
                  fresh={logsR}
                />
              </div>
              <div>
                <TracesPanel traces={traces} fresh={tracesR} />
              </div>
            </div>

            <footer
              style={{
                textAlign: 'center',
                padding: '22px 0 8px',
                fontFamily: 'var(--gl-font-mono)',
                fontSize: 10,
                letterSpacing: '.16em',
                color: 'var(--gl-text-dim)',
              }}
            >
              // POINDEXTER OPERATOR CONSOLE · LOCAL-FIRST · OLLAMA ONLY · NO
              PAID APIS
            </footer>
          </div>
        )}

        {mode === 'trace' && (
          <div className="main__inner">
            {/* The task-trace board IS this page now (renamed from Feed per
                Matt — the landing was too busy). The operations feed rides
                below it. A card opens the full-bleed deep-dive
                (mode='tracedetail'); back returns here. */}
            <div id="sec-trace">
              <TraceBoard
                data={traceR.data}
                fresh={traceR}
                onOpen={openTrace}
              />
            </div>
            <div style={{ marginTop: 20 }}>
              <FeedMode
                inbox={inbox}
                loads={inboxLoads}
                feed={feed}
                filter={feedFilter}
                setFilter={setFeedFilter}
                onOpen={(it) => open('inbox', it)}
                A={A}
              />
            </div>
          </div>
        )}

        {mode === 'map' && (
          <div style={{ padding: 16 }}>
            <SystemMap
              services={services}
              servicesFresh={servicesR}
              gpu={gpu}
              gpuQueue={gpuQueue}
              // Without this an unreachable /api/gpu/queue is indistinguishable
              // from a quiet one — both arrive as the empty sentinel.
              gpuQueueAvailable={!!gpuQueueR.data && !gpuQueueR.error}
              onOpen={(s) => open('service', s)}
              onOpenGpu={() => open('gpu', gpu)}
              onRestart={A.restart}
            />
          </div>
        )}

        {mode === 'tracedetail' && (
          <div style={{ padding: 16 }}>
            <TraceDeepDive
              taskId={traceTaskId}
              onBack={backFromTrace}
              onAction={traceAction}
              onLangfuse={traceLangfuse}
            />
          </div>
        )}

        {mode === 'wall' && (
          // Same `kpis` as the console strip: the seed in mock, the live
          // projection (with '—' for anything unread) in live. Wall used to
          // take the raw seed in BOTH modes, so a wall-mounted screen showed
          // the demo's published count, quality, spend and "of $50 budget"
          // as the stack's.
          <WallDisplay
            kpis={kpis}
            gpu={gpu}
            pipeline={pipeline}
            brain={brain}
            services={services}
            inbox={inbox}
            clock={clock}
            sysState={sysState}
            revenue={PX.base('revenue')}
            loads={{
              inbox: inboxLoads,
              tasks: loadOf('tasks'),
              services: servicesR,
              gpu: loadOf('gpu'),
            }}
          />
        )}

        {mode === 'cofounder' && (
          <CofounderMode onOpenTask={openTrace} pushToast={authQuietToast} />
        )}

        {mode === 'settings' && (
          <SettingsMode
            onApply={(changes, ok, errMsg) => {
              if (!ok) {
                pushToast(`Save failed — ${errMsg || 'API error'}`, 'red', '✕');
                return;
              }
              pushToast(
                `Applied ${changes.length} setting${changes.length > 1 ? 's' : ''} · brain re-reads ≤ 5m`,
                'mint',
                '✓'
              );
              changes.forEach((c) =>
                pushFeed(
                  ['cyan', 'CONFIG'],
                  `operator set <span class="c-cyan">${c.key}</span> <span class="c-dim">${c.from}</span> → <b>${c.to}</b>`
                )
              );
            }}
            pushFeed={pushFeed}
          />
        )}
      </main>

      <CommandPalette
        open={paletteOpen}
        commands={commands}
        onClose={() => setPaletteOpen(false)}
      />

      <Drawer
        entity={entity}
        onClose={closeDrawer}
        actions={A}
        schedule={schedule}
        spacingHours={spacingHours}
      />
      {toastNode}
    </div>
  );

  return (
    // Banners sit in the page flow above the app grid. They used to be fixed
    // overlays at top:0, which hid the topbar (mode switch, command palette,
    // status chip) for as long as one was up, and each hid the other.
    <div className="shell">
      <div className="bannerstack">
        <MockModeBanner />
        <AuthBanner onOpenSettings={() => setMode('settings')} />
        <ConnectionBanner />
      </div>
      {appNode}
    </div>
  );
}

// Minutes since an ISO timestamp (for relative-age display).
function minsSince(iso) {
  return Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000));
}

// HTML-escape a value before embedding in dangerouslySetInnerHTML feed lines.
function escHtml(s) {
  return String(s == null ? '' : s).replace(
    /[&<>"']/g,
    (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[
        c
      ]
  );
}

// Map a social_post_drafts row → Action Inbox item shape (kind='social').
// draft.id is the draft_id; the inbox item carries detail.draft for the action
// handlers to unpack. Pending drafts only (caller filters before calling).
function draftToInbox(d) {
  const PX = window.PX;
  return {
    id: d.id,
    kind: 'social',
    priority: 2,
    title: `${d.platform}: ${trunc(d.content || '', 60)}`,
    sub: [
      ['PLATFORM', d.platform || '—'],
      ['POST', d.post_id ? String(d.post_id).slice(0, 8) : '—'],
      ['RETRIES', String(d.retry_count || 0)],
    ],
    age: d.created_at ? PX.ago(minsSince(d.created_at)) : '',
    tags: [['amber', 'SOCIAL']],
    detail: { draft: d },
  };
}

// Map a MediaPanel queue row (already shaped by PX.api.mediaQueue()) → the
// Action Inbox item shape (kind='media'). Mirrors draftToInbox — `detail`
// carries the raw queue row (id/post_id/medium/title/…) plus `stage`, the
// same shape MediaPanel's own onOpenItem hands the drawer, so one drawer
// branch serves both entry points.
const MEDIA_INBOX_TAG = {
  video: 'cyan',
  podcast: 'amber',
  video_short: 'mint',
};
function mediaToInbox(m) {
  return {
    id: m.id,
    kind: 'media',
    priority: 2,
    title: m.title,
    sub: [
      ['QUALITY', m.quality != null ? String(m.quality) : '—'],
      ['SLUG', m.slug || '—'],
    ],
    age: m.age || '',
    tags: [
      [
        MEDIA_INBOX_TAG[m.medium] || 'cyan',
        (m.medium || 'media').toUpperCase(),
      ],
    ],
    detail: { ...m, stage: 'gate_2_review' },
  };
}

// Map a /api/gates/pending row → Action Inbox item shape (kind='gate').
// `g.artifact` is the operator-review payload the approval_gate atom captured
// (gate_artifact_keys) — for seo_refresh_gate: title, post_slug, and the
// PROPOSED seo_title/seo_description under review. detail carries the whole
// row for the drawer branch.
function gateToInbox(g) {
  const PX = window.PX;
  const a = g.artifact || {};
  return {
    id: g.task_id,
    kind: 'gate',
    priority: 1,
    title:
      a.title || g.title || g.topic || `Task ${String(g.task_id).slice(0, 8)}`,
    sub: [
      ['GATE', g.gate_name || '—'],
      ['QUERY', a.target_query || '—'],
      ['TASK', String(g.task_id).slice(0, 8)],
    ],
    age: g.gate_paused_at ? PX.ago(minsSince(g.gate_paused_at)) : '',
    tags: [['amber', 'PAUSED']],
    detail: { ...g, artifact: a, task: g.task_id },
  };
}

// Map a /api/tasks/pending-approval row → the Action Inbox item shape.
function approvalToInbox(t) {
  const PX = window.PX;
  // Rendered-preview link: every awaiting-approval task mints a preview_token
  // (verify_task → content.persist_task) and the worker serves the rendered
  // draft at /preview/{token} (cms_routes) — the same link the Discord
  // notification carries. The console is served same-origin by that worker,
  // so a relative href works on localhost and over the tailnet alike.
  const previewToken = (t.metadata && t.metadata.preview_token) || '';
  const previewUrl = /^[a-f0-9]{32}$/.test(previewToken)
    ? `/preview/${previewToken}`
    : null;
  // QA flag: qa.aggregate REJECTED this draft but parked it here for human
  // review instead of discarding it. The score alone hid that — a draft
  // vetoed at 0/100 by the programmatic validator displayed QUALITY 100 in
  // this very inbox (2026-08-20) — so name the flag and the vetoing rails.
  const qaFlagged = !!(t.metadata && t.metadata.qa_flagged);
  const vetoedBy = (t.metadata && t.metadata.qa_vetoed_by) || [];
  // Full per-rail QA summary for the drawer's QA REVIEW section — structured
  // breakdown when the draft carries one, else parsed from qa_feedback so
  // every draft already in the queue gets the same card (PXQa, qa-helpers.js).
  const qa = window.PXQa
    ? window.PXQa.summarize({
        metadata: t.metadata || {},
        qa_feedback: t.qa_feedback,
      })
    : null;
  const sub = [
    [
      'QUALITY',
      t.quality_score != null ? String(Math.round(t.quality_score)) : '—',
    ],
    ['TYPE', t.task_type || 'blog_post'],
    ['TOPIC', t.topic || '—'],
  ];
  if (qaFlagged) {
    sub.unshift([
      'QA',
      vetoedBy.length ? `vetoed: ${vetoedBy.join(', ')}` : 'flagged',
    ]);
  }
  return {
    id: t.task_id,
    kind: 'approve',
    priority: 1,
    title: t.task_name || t.topic || `Task ${t.task_id}`,
    sub,
    age: t.created_at ? PX.ago(minsSince(t.created_at)) : '',
    tags: qaFlagged ? [['amber', '⚑ QA-FLAGGED']] : [['cyan', 'READY']],
    detail: {
      excerpt: t.content_preview || '',
      quality: t.quality_score,
      qa_flagged: qaFlagged,
      qa_vetoed_by: vetoedBy,
      qa,
      pipeline: t.status,
      topic: t.topic,
      featured_image_url: t.featured_image_url,
      task: t.task_id,
      preview_url: previewUrl,
      task_type: t.task_type || 'blog_post',
      // Podcast-type tasks (architect plan runs, poindexter#983 family):
      // the artifact is audio, not a draft — podcast.persist writes
      // PODCAST_DIR/{task_id}.mp3, which the public episodes route
      // streams. The drawer renders a player from this.
      audio_url:
        t.task_type === 'podcast'
          ? `${(PX.api.config && PX.api.config.base) || ''}/api/podcast/episodes/${t.task_id}.mp3`
          : null,
    },
  };
}

// Map a /api/tasks UnifiedTaskResponse status → the panel's StatusText kind.
// TASK_STATUS only knows ok|run|fail, so collapse the richer API states.
function taskStatusKind(status) {
  const s = (status || '').toLowerCase();
  if (['failed', 'fail', 'error', 'cancelled', 'canceled'].includes(s))
    return 'fail';
  if (
    [
      'completed',
      'complete',
      'approved',
      'published',
      'awaiting_approval',
    ].includes(s)
  )
    return 'ok';
  return 'run'; // pending / queued / generating / running / in_progress …
}

// Map a /api/tasks row → the Pipeline panel task shape. `stage` is the real
// current graph_def node when the API exposes it (else the status/publish bucket).
function taskToRow(t) {
  const PX = window.PX;
  const id = t.id || t.task_id;
  return {
    id,
    topic: t.topic || t.task_name || `Task ${id}`,
    stage: t.stage || t.publish_status || t.status || '—',
    status: taskStatusKind(t.status),
    quality: t.quality_score != null ? Math.round(t.quality_score) : null,
    model: t.model_used || '—',
    age: t.created_at ? PX.ago(minsSince(t.created_at)) : '',
    _raw: t,
  };
}

// Rebuild a pipeline object from live rows: swap in the real task list and
// recount each block by how many ACTIVE tasks sit at one of its nodes. Terminal
// tasks (ok/fail) don't inflate "in-flight" block counts — honest empties result.
function withLiveCounts(p, rows) {
  const nodeToBlock = {};
  (p.stages || []).forEach((b) =>
    (b.nodes || []).forEach((n) => (nodeToBlock[n] = b.name))
  );
  const counts = {};
  let ok = 0,
    terminal = 0;
  rows.forEach((r) => {
    if (r.status === 'ok' || r.status === 'fail') {
      terminal++;
      if (r.status === 'ok') ok++;
    }
    if (r.status !== 'run') return; // only active tasks occupy a block
    const block = nodeToBlock[r.stage];
    if (block) counts[block] = (counts[block] || 0) + 1;
  });
  return {
    ...p,
    tasks: rows,
    // Honest live meta: success rate over the loaded terminal tasks. Average
    // completion isn't derivable from the list endpoint, so it reads unknown
    // rather than carrying the mock value into a live view.
    successRate: terminal ? Math.round((100 * ok) / terminal) : '—',
    avgCompletion: '—',
    stages: (p.stages || []).map((b) => ({
      ...b,
      count: counts[b.name] || 0,
      state: counts[b.name] ? 'hot' : '',
    })),
  };
}

// Topic-batch optimistic-update helpers (pure). removeBatch drops a resolved/
// rejected batch from the open list; reRankBatch stamps operator_rank by
// 1-based position so the Picked winner shows as #1 immediately, before the
// server round-trip lands (rolled back on error by the caller).
function removeBatch(topics, batchId) {
  const items = ((topics && topics.items) || []).filter(
    (b) => b.batch_id !== batchId
  );
  // Canonical offset envelope (poindexter#745): unpaginated → limit == len.
  return { items, total: items.length, limit: items.length, offset: 0 };
}
function reRankBatch(topics, batchId, orderedIds) {
  const rankById = {};
  orderedIds.forEach((id, i) => (rankById[id] = i + 1));
  const items = ((topics && topics.items) || []).map((b) => {
    if (b.batch_id !== batchId) return b;
    return {
      ...b,
      candidates: (b.candidates || []).map((c) => ({
        ...c,
        operator_rank:
          rankById[c.id] != null ? rankById[c.id] : c.operator_rank,
      })),
    };
  });
  return { ...topics, items };
}

// Ready-to-publish list — staged (approved) tasks awaiting the publish gate.
// Renders nothing when empty, so mock mode and an empty live queue show nothing
// (no fabricated rows). Accepts both server rows (task_name/quality_score) and
// the optimistic row pushed on approve (title/quality).
function PublishQueue({ items, onPublish }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="panel">
      <div className="panel__head">
        <span className="panel__title">
          <Icon name="check" size={14} className="panel__ico" />
          READY TO PUBLISH
        </span>
        <span className="panel__spacer" style={{ flex: 1 }} />
        <span className="panel__meta">{items.length} staged</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {items.map((t) => {
          const title = t.title || t.task_name || t.topic || t.id;
          const q = t.quality != null ? t.quality : t.quality_score;
          return (
            <div
              key={t.id}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '8px 10px',
                border: '1px solid var(--gl-line, rgba(255,255,255,0.1))',
                borderRadius: 2,
              }}
            >
              <div style={{ flex: 1, minWidth: 0 }}>
                <div
                  style={{
                    fontFamily: 'var(--gl-font-mono)',
                    fontSize: 12,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                >
                  {trunc(title, 52)}
                </div>
                <div
                  style={{
                    fontSize: 10,
                    letterSpacing: '.12em',
                    color: 'var(--gl-text-dim)',
                  }}
                >
                  {q != null ? `Q${Math.round(q)} · ` : ''}APPROVED · AWAITING
                  PUBLISH
                </div>
              </div>
              <button
                className="mbtn mbtn--primary"
                onClick={() =>
                  onPublish({
                    id: t.id,
                    title: t.title || t.task_name || t.topic || t.id,
                  })
                }
              >
                <Icon name="play" size={12} />
                Publish
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function trunc(s, n = 40) {
  return s && s.length > n ? s.slice(0, n - 1) + '…' : s;
}

ReactDOM.createRoot(document.getElementById('root')).render(<App />);
