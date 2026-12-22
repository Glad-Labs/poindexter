/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — view modes.
   FeedMode · SystemMap · WallDisplay. Share data + actions w/ console.
   ────────────────────────────────────────────────────────────── */

/* ═══ FEED MODE — one actionable timeline ═══════════════════ */
const FEED_ICON = {
  approve: 'doc',
  fail: 'kill',
  alert: 'bell',
  drift: 'link',
  media: 'play',
  social: 'pulse',
};
const FEED_VERB = {
  approve: 'needs approval',
  fail: 'failed',
  alert: 'raised an alert',
  drift: 'detected drift',
  media: 'rendered · needs review',
  social: 'social draft · needs approval',
};
const FEED_ACTOR = {
  approve: 'pipeline',
  fail: 'pipeline',
  alert: 'brain',
  drift: 'brain',
  media: 'media pipeline',
  social: 'social poster',
};

function FeedMode({ inbox, feed, filter, setFilter, onOpen, A, loads }) {
  // Same rule as the Action Inbox: an inbox read that has never loaded is
  // named, so an empty "needs action" list is not taken for a clear one.
  const missing = (loads || []).filter(([, r]) => window.PXR.unloaded(r));
  const chips = [
    ['all', 'All'],
    ['action', 'Needs action'],
    ['activity', 'Activity'],
  ];
  const showAction = filter !== 'activity';
  const showActivity = filter !== 'action';
  return (
    <div className="feedmode">
      <div className="feedmode__head">
        <span className="panel__title">
          <Icon name="audit" size={14} className="panel__ico" />
          OPERATIONS FEED
        </span>
        <span className="panel__spacer" style={{ flex: 1 }} />
        <div className="feedmode__filters">
          {chips.map(([id, lbl]) => (
            <button
              key={id}
              className={`tag ${filter === id ? 'tag--cyan' : ''}`}
              style={{
                cursor: 'pointer',
                background: filter === id ? 'var(--gl-cyan-bg)' : 'transparent',
              }}
              onClick={() => setFilter(id)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {showAction && missing.length > 0 && (
        <NoData
          compact
          res={missing[0][1]}
          label={
            'Needs-action items not loaded: ' +
            missing.map(([l]) => l).join(', ') +
            '.'
          }
        />
      )}
      {showAction &&
        inbox.map((it) => (
          <article key={it.id} className={`fcard fcard--act fcard--${it.kind}`}>
            <div className="fcard__rail">
              <span className="fcard__avatar">
                <Icon name={FEED_ICON[it.kind]} size={17} />
              </span>
              <span className="fcard__line" />
            </div>
            <div>
              <div className="fcard__head">
                <span className="fcard__actor">{FEED_ACTOR[it.kind]}</span>
                <span className="fcard__verb">{FEED_VERB[it.kind]}</span>
                {it.tags.map(([t, l], i) => (
                  <span key={i} className={`tag tag--${t}`}>
                    {l}
                  </span>
                ))}
                <span className="fcard__time">{it.age}</span>
              </div>
              <div
                className="fcard__title"
                style={{ cursor: 'pointer' }}
                onClick={() => onOpen(it)}
              >
                {it.title}
              </div>
              <div className="fcard__meta">
                {it.sub.map(([k, v], i) => (
                  <span key={i}>
                    <span className="c-dim">{k}</span> {v}
                  </span>
                ))}
              </div>
              <div className="fcard__acts">
                {it.kind === 'approve' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => A.approve(it)}
                    >
                      <Icon name="check" size={12} />
                      Approve & publish
                    </button>
                    <button className="mbtn" onClick={() => A.schedule(it)}>
                      Schedule
                    </button>
                    <button
                      className="mbtn mbtn--ghost mbtn--danger"
                      onClick={() => A.reject(it)}
                    >
                      <Icon name="x" size={12} />
                      Reject
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onOpen(it)}
                    >
                      Read draft
                    </button>
                  </>
                )}
                {it.kind === 'fail' && (
                  <>
                    <button
                      className="mbtn mbtn--amber"
                      onClick={() => A.retry(it)}
                    >
                      <Icon name="retry" size={12} />
                      Retry
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => A.skipStage(it)}
                    >
                      Skip stage
                    </button>
                    <button
                      className="mbtn mbtn--ghost mbtn--danger"
                      onClick={() => A.kill(it)}
                    >
                      <Icon name="kill" size={12} />
                      Kill
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onOpen(it)}
                    >
                      Trace
                    </button>
                  </>
                )}
                {it.kind === 'alert' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => A.ack(it)}
                    >
                      <Icon name="check" size={12} />
                      Acknowledge
                    </button>
                    <button
                      className="mbtn mbtn--amber"
                      onClick={() => A.runProbe(it)}
                    >
                      <Icon name="bolt" size={12} />
                      Re-run probe
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => A.snooze(it)}
                    >
                      Snooze 1h
                    </button>
                  </>
                )}
                {it.kind === 'drift' && (
                  <>
                    <button
                      className="mbtn mbtn--amber"
                      onClick={() => A.fix(it)}
                    >
                      <Icon name="bolt" size={12} />
                      Apply fix
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onOpen(it)}
                    >
                      View SQL
                    </button>
                  </>
                )}
                {it.kind === 'media' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => A.approve(it)}
                    >
                      <Icon name="check" size={12} />
                      Publish
                    </button>
                    <button
                      className="mbtn mbtn--ghost mbtn--danger"
                      onClick={() => A.reject(it)}
                    >
                      <Icon name="x" size={12} />
                      Reject
                    </button>
                  </>
                )}
                {it.kind === 'social' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => A.socialApproveDraft(it)}
                    >
                      <Icon name="check" size={12} />
                      Post
                    </button>
                    <button
                      className="mbtn mbtn--ghost mbtn--danger"
                      onClick={() => A.socialRejectDraft(it)}
                    >
                      <Icon name="x" size={12} />
                      Reject
                    </button>
                  </>
                )}
              </div>
            </div>
          </article>
        ))}

      {showAction && inbox.length === 0 && missing.length === 0 && (
        <div
          className="empty"
          style={{
            border: '1px solid var(--gl-hairline)',
            background: 'var(--gl-surface)',
          }}
        >
          <span className="glyph" aria-hidden="true">
            ✓
          </span>
          Inbox zero — nothing needs you.
        </div>
      )}

      {showActivity && (
        <>
          {showAction && (
            <div className="cmdk__group" style={{ padding: '14px 2px 6px' }}>
              ACTIVITY
            </div>
          )}
          {feed.map((l, i) => (
            <article
              key={l.key || i}
              className={`fcard ${l.fresh ? 'flash' : ''}`}
              style={{ gridTemplateColumns: '36px 1fr' }}
            >
              <div className="fcard__rail">
                <span
                  className="fcard__avatar"
                  style={{ width: 28, height: 28 }}
                >
                  <Icon name="pulse" size={13} />
                </span>
              </div>
              <div>
                <div className="fcard__head">
                  <span className={`fcard__actor c-${l.tag[0]}`}>
                    {l.tag[1]}
                  </span>
                  <span className="fcard__time">{l.ts}</span>
                </div>
                <div
                  className="fcard__meta"
                  style={{ fontSize: 12, color: 'var(--gl-text-muted)' }}
                  dangerouslySetInnerHTML={{ __html: l.html }}
                />
              </div>
            </article>
          ))}
        </>
      )}
    </div>
  );
}

/* ═══ SYSTEM MAP — live node graph ══════════════════════════ */
// Topology tables + the pure per-card GPU helpers live in js/map-helpers.js
// (window.PXMap) so they're unit-testable without a JSX compile — the same
// split as qa-helpers/image-helpers/trace-helpers. This file keeps only the
// rendering.
const {
  MAP_NODES,
  MAP_EDGES,
  GPU_CONSUMERS,
  GPU_SCHEDULER_POS,
  gpuCardNodes,
  gpuCardService,
  gpuSchedulerService,
  flowKind,
  poolFlowKind,
} = window.PXMap;

function SystemMap({
  services,
  servicesFresh,
  gpu,
  gpuQueue,
  gpuQueueAvailable,
  onOpen,
  onOpenGpu,
  onRestart,
}) {
  const wrapRef = React.useRef(null);
  const [box, setBox] = React.useState({ w: 1200, h: 640 });
  React.useEffect(() => {
    const update = () => {
      if (wrapRef.current) {
        const r = wrapRef.current.getBoundingClientRect();
        setBox({ w: r.width, h: r.height });
      }
    };
    update();
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  const svcByName = React.useMemo(
    () => Object.fromEntries(services.map((s) => [s.name, s])),
    [services]
  );
  const cardNodes = React.useMemo(() => gpuCardNodes(gpu), [gpu]);
  const cardSvcByKey = React.useMemo(
    () =>
      Object.fromEntries(
        cardNodes.map((n) => [n.key, gpuCardService(n.card, n.index)])
      ),
    [cardNodes]
  );
  // The scheduler is a real, labelled node at the convergence point — it used
  // to be an invisible anchor, which drew eight edges into a blank spot.
  // Declared before `nodes`, which includes it.
  const schedNode = React.useMemo(
    () => ({ key: 'gpu-scheduler', ...GPU_SCHEDULER_POS, sched: true }),
    []
  );
  const schedSvc = React.useMemo(
    () => gpuSchedulerService(gpuQueue, gpuQueueAvailable),
    [gpuQueue, gpuQueueAvailable]
  );
  const nodes = React.useMemo(
    () => [...MAP_NODES, schedNode, ...cardNodes],
    [cardNodes, schedNode]
  );
  const nodeByKey = Object.fromEntries(nodes.map((n) => [n.key, n]));
  const pos = (n) => ({ x: (n.x / 100) * box.w, y: (n.y / 100) * box.h });
  const anchorPos = pos(schedNode);

  // A node's live status, whichever kind it is. Unknown → null, so an edge to
  // something the roster hasn't got stays neutral instead of guessing.
  const statusOf = (key) => {
    if (key === 'gpu-scheduler') return schedSvc.status;
    const svc = svcByName[key] || cardSvcByKey[key];
    return svc ? svc.status : null;
  };
  const poolFlow = poolFlowKind(
    cardNodes.map((n) => cardSvcByKey[n.key].status)
  );

  // Structural edges + the GPU fan-in. Consumers draw to the cluster anchor;
  // the anchor ties to each card with a short link, so the picture says
  // "these contend for the pool" without claiming a per-card assignment.
  const edges = [
    ...MAP_EDGES.filter(([a, b]) => nodeByKey[a] && nodeByKey[b]).map(
      ([a, b, kind]) => ({
        key: 'e:' + a + '>' + b,
        from: pos(nodeByKey[a]),
        to: pos(nodeByKey[b]),
        hot: kind === 'hot',
        flow: flowKind(statusOf(a), statusOf(b)),
      })
    ),
    ...GPU_CONSUMERS.filter((c) => nodeByKey[c]).map((c) => ({
      key: 'g:' + c,
      from: pos(nodeByKey[c]),
      to: anchorPos,
      hot: false,
      // The POOL's health, not one card's.
      flow: flowKind(statusOf(c), null) || poolFlow,
    })),
    ...cardNodes.map((n) => ({
      key: 'c:' + n.key,
      from: anchorPos,
      to: pos(n),
      hot: true,
      flow: flowKind(statusOf(n.key), null),
    })),
  ];

  return (
    <div className="mapwrap" ref={wrapRef}>
      <svg
        className="map-svg"
        viewBox={`0 0 ${box.w} ${box.h}`}
        preserveAspectRatio="none"
      >
        {edges.map((e) => {
          const mx = (e.from.x + e.to.x) / 2,
            my = (e.from.y + e.to.y) / 2 - 18;
          const d = `M${e.from.x},${e.from.y} Q${mx},${my} ${e.to.x},${e.to.y}`;
          return (
            <g key={e.key}>
              <path className={`map-edge ${e.hot ? 'hot' : ''}`} d={d} />
              <path className={`map-flow ${e.flow}`} d={d} />
            </g>
          );
        })}
      </svg>

      {nodes.map((n) => {
        const p = pos(n);
        const svc = n.sched
          ? schedSvc
          : n.gpu
            ? cardSvcByKey[n.key]
            : svcByName[n.key];
        if (!svc) return null;
        const st = svc.status;
        return (
          <div
            key={n.key}
            className={`map-node ${st} ${n.core ? 'core' : ''}`}
            style={{ left: p.x, top: p.y }}
            onClick={() => (n.gpu || n.sched ? onOpenGpu() : onOpen(svc))}
          >
            <div className="map-node__top">
              <span
                className={`map-node__led ${{ ok: 'led-ok', warn: 'led-warn', err: 'led-err' }[st] || 'led-off'}`}
              />
              <span className="map-node__name">
                {n.gpu || n.sched
                  ? svc.name
                  : svc.name.replace('poindexter-', '')}
              </span>
            </div>
            <div className="map-node__metric">{svc.metric}</div>
            {st === 'err' && !n.gpu && !n.sched && (
              <button
                className="mbtn mbtn--ghost"
                style={{ marginTop: 7, padding: '4px 8px', fontSize: 9 }}
                onClick={(e) => {
                  e.stopPropagation();
                  onRestart(svc);
                }}
              >
                <Icon name="retry" size={10} />
                Restart
              </button>
            )}
          </div>
        );
      })}

      {window.PXR.unloaded(servicesFresh) && (
        <div
          className="map-hint"
          style={{ top: 12, bottom: 'auto', color: 'var(--gl-amber)' }}
        >
          {window.PXR.noDataText(servicesFresh).title} · SERVICE NODES HIDDEN
          UNTIL SERVICE HEALTH LOADS
        </div>
      )}
      <div className="map-hint">
        CLICK A NODE TO INSPECT · ANIMATED EDGES = LIVE DATA FLOW
      </div>
      <div className="map-legend">
        <span>
          <i className="led-ok" />
          healthy
        </span>
        <span>
          <i className="led-warn" />
          degraded
        </span>
        <span>
          <i className="led-err" />
          down
        </span>
        <span>
          <i style={{ background: 'var(--gl-cyan)' }} />
          flow
        </span>
      </div>
    </div>
  );
}

/* ═══ WALL DISPLAY — ambient always-on HUD ══════════════════ */
function WallDisplay({
  kpis,
  gpu,
  pipeline,
  brain,
  services,
  inbox,
  clock,
  sysState,
  revenue,
  loads,
}) {
  // `kpis` is the same array the console strip renders: the seed in mock, the
  // live projection in live, where a value is a number or '—' (unread). This
  // view used to be handed the raw seed in both modes and printed its
  // published count, quality and spend "of $50 budget" on the wall.
  const live = window.PX.api.isLive();
  const get = (id) => kpis.find((k) => k.id === id) || {};
  const num = (v) => typeof v === 'number' && Number.isFinite(v);
  const L = loads || {};
  const un = (r) => window.PXR.unloaded(r);
  const inboxMissing = (L.inbox || []).filter(([, r]) => un(r));
  const inboxUnknown =
    inboxMissing.length > 0 && inboxMissing.length === (L.inbox || []).length;
  const tasksUnknown = un(L.tasks);
  const servicesUnknown = un(L.services);
  const inFlight = pipeline.tasks.filter((t) => t.status === 'run').length;
  const down = services.filter((s) => s.status === 'err');
  const top = inbox[0];
  const spend = get('spend');
  const failed = get('failed').value;
  // Live: today. Mock: the simulated PX.now epoch, so the zero-backend
  // demo stays coherent with its feed timestamps instead of mixing a real
  // date into mock data. Recomputed on every App render (≤30s via the
  // health poll) — plenty for day granularity.
  const date = window.PX.wallDate(
    window.PX.api.isLive() ? new Date() : window.PX.now
  );

  const cells = [
    {
      // No console revenue read in live (revenue is null) → '—', not "$0".
      label: 'Revenue MTD',
      val: revenue ? '$' + revenue.month.toLocaleString() : '—',
      foot: revenue ? 'this month' : 'no console read · see Grafana',
      tone: revenue ? 'mint' : '',
    },
    {
      label: 'Published 30d',
      val: dash(get('published').value),
      // The mock's "+6 vs prev" is a seed figure; live uses the KPI's own.
      foot: live ? get('published').deltaLabel || '' : '+6 vs prev',
      tone: '',
    },
    {
      label: live ? 'Avg Quality 30d' : 'Avg Quality 7d',
      val: dash(get('quality').value),
      foot: 'target ≥ 80',
      tone: num(get('quality').value) ? 'mint' : '',
    },
    {
      label: 'GPU Util',
      val: dash(gpu.util),
      unit: gpu.util == null ? '' : '%',
      foot:
        gpu.util == null && gpu.temp == null
          ? 'no reading'
          : `${dash(gpu.temp)}°C · ${dash(gpu.power)}W`,
      tone: gpu.util > 90 ? 'amber' : '',
    },
    {
      label: 'Spend MTD',
      val: num(spend.value) ? '$' + spend.value.toFixed(2) : '—',
      // Live: the budget read's own cap ("$N budget"), never a typed-in $50.
      foot: live ? spend.deltaLabel || '' : 'of $50 budget',
      tone: '',
    },
    {
      label: 'In Flight',
      val: tasksUnknown ? '—' : inFlight,
      foot: 'pipeline tasks',
      tone: '',
    },
    {
      // queueDepth (brain_queue) has no HTTP route — null in live → honest '—'.
      label: 'Embed Queue',
      val: brain.queueDepth == null ? '—' : brain.queueDepth,
      foot:
        brain.queueDepth == null
          ? 'no HTTP route'
          : brain.queueDepth > 15
            ? 'behind'
            : 'nominal',
      tone:
        brain.queueDepth == null
          ? ''
          : brain.queueDepth > 15
            ? 'amber'
            : 'mint',
    },
    {
      label: 'Failed 24h',
      val: dash(failed),
      foot: 'tasks',
      tone: !num(failed) ? '' : failed > 0 ? 'red' : 'mint',
    },
  ];
  // The big verdict. sysState[1] carries the live "no data" wording (NOT
  // SIGNED IN / NO DATA YET) from app.jsx; anything else keeps the three
  // classic verdicts.
  const noVerdict =
    sysState[1] === 'NOT SIGNED IN' || sysState[1] === 'NO DATA YET';

  return (
    <div className="wall">
      <div className="wall__hero">
        <div className="wall__status">
          <div className="wall__status-eyebrow">
            // POINDEXTER · SYSTEM STATUS
          </div>
          <div className={`wall__status-big ${sysState[0]}`}>
            {noVerdict
              ? '— ' + sysState[1]
              : sysState[0] === 'ok'
                ? '✓ NOMINAL'
                : sysState[0] === 'warn'
                  ? '⚠ ATTENTION'
                  : '✕ DEGRADED'}
          </div>
          <div className="wall__status-sub">
            {down.length > 0
              ? `${down.map((s) => s.name).join(', ')} down · `
              : ''}
            {servicesUnknown
              ? 'service health not loaded'
              : `${services.filter((s) => s.status === 'ok').length}/${services.length} services healthy`}{' '}
            · {inboxUnknown ? 'inbox not loaded' : `${inbox.length} open items`}
          </div>
        </div>
        <div className="wall__clock">
          <div className="wall__clock-time">{clock}</div>
          <div className="wall__clock-date">{date}</div>
          <div className="wall__status-sub" style={{ marginTop: '1.4vh' }}>
            <span
              className="live-dot"
              style={{
                marginRight: 8,
                opacity: window.PXR.isDisconnected(
                  window.PXR.ConnectionState.getState()
                )
                  ? 0.3
                  : 1,
              }}
            />
            {window.PXR.isDisconnected(window.PXR.ConnectionState.getState())
              ? 'OFFLINE'
              : 'LIVE'}{' '}
            · SYNC
          </div>
        </div>
      </div>

      <div
        className={`wall__attention ${top || inboxMissing.length ? '' : 'ok'}`}
      >
        <span className="wall__attention-glyph" aria-hidden="true">
          {top
            ? top.kind === 'fail'
              ? '✕'
              : '⚠'
            : inboxMissing.length
              ? '—'
              : '✓'}
        </span>
        <div className="wall__attention-txt">
          {top ? (
            <>
              <div className="wall__attention-title">{top.title}</div>
              <div className="wall__attention-sub">
                {FEED_ACTOR[top.kind]} · {FEED_VERB[top.kind]} · {top.age} ·{' '}
                {inbox.length - 1} more in queue
              </div>
            </>
          ) : inboxMissing.length ? (
            <>
              <div className="wall__attention-title">
                {window.PXR.noDataText(inboxMissing[0][1]).title}
              </div>
              <div className="wall__attention-sub">
                Inbox not loaded: {inboxMissing.map(([l]) => l).join(', ')}
              </div>
            </>
          ) : (
            <>
              <div className="wall__attention-title">
                Inbox zero — nothing needs you
              </div>
              <div className="wall__attention-sub">
                All approvals cleared · no failures · no unacked alerts
              </div>
            </>
          )}
        </div>
      </div>

      <div className="wall__grid">
        {cells.map((c, i) => (
          <div key={i} className="wall__cell">
            <div className="wall__cell-label">{c.label}</div>
            <div className={`wall__cell-val ${c.tone}`}>
              {c.val}
              {c.unit && <small>{c.unit}</small>}
            </div>
            <div className="wall__cell-foot">{c.foot}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { FeedMode, SystemMap, WallDisplay });
