/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — domain panels.
   Each panel renders data + exposes inline actions / drill-in.
   ────────────────────────────────────────────────────────────── */

/* ─── KPI strip ─────────────────────────────────────────────── */
function KpiStrip({ kpis, onOpen }) {
  return (
    <div className="grid grid--kpi">
      {kpis.map((k) => {
        const toneCls =
          k.tone === 'amber'
            ? 'kpi--amber'
            : k.tone === 'alert'
              ? 'kpi--alert'
              : '';
        const valCls =
          k.tone === 'amber'
            ? 'is-amber'
            : k.tone === 'mint'
              ? 'is-mint'
              : k.tone === 'alert'
                ? 'is-red'
                : '';
        const sparkColor =
          k.tone === 'amber'
            ? 'var(--gl-amber)'
            : k.tone === 'alert'
              ? 'var(--gl-red)'
              : k.tone === 'mint'
                ? 'var(--gl-mint)'
                : 'var(--gl-cyan)';
        const deltaCls =
          k.delta > 0
            ? k.tone === 'alert'
              ? 'delta--down'
              : 'delta--up'
            : k.delta < 0
              ? 'delta--down'
              : 'delta--flat';
        return (
          <button
            key={k.id}
            className={`kpi ${toneCls}`}
            onClick={() => onOpen(k)}
          >
            <span className="kpi__label">{k.label}</span>
            <span className={`kpi__value ${valCls}`}>
              {k.unit === '$' && <span className="unit">$</span>}
              {typeof k.value === 'number' && k.value % 1 !== 0
                ? k.value.toFixed(
                    k.id === 'spend' || k.id === 'quality'
                      ? k.id === 'quality'
                        ? 1
                        : 2
                      : 1
                  )
                : k.value.toLocaleString()}
            </span>
            <div className="kpi__spark">
              <Sparkline data={k.spark} color={sparkColor} height={22} />
            </div>
            <span className="kpi__foot">
              <span className={`delta ${deltaCls}`}>{k.deltaLabel}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/* ─── Action Inbox ──────────────────────────────────────────── */
const INBOX_ICON = {
  approve: 'doc',
  fail: 'kill',
  alert: 'bell',
  drift: 'link',
  media: 'play',
  social: 'pulse',
  gate: 'refresh',
};
function ActionInbox({
  items,
  onOpen,
  onApprove,
  onReject,
  onRejectNotes,
  onRetry,
  onAck,
  onFix,
  onSocialApprove,
  onSocialReject,
  onMediaApprove,
  onMediaReject,
  onGateApprove,
  onGateReject,
  filter,
  setFilter,
  loads,
}) {
  // `loads` = [[label, load record], …] for the reads merged into the inbox.
  // None loaded yet (live) → the no-data notice. Some loaded → the rows we
  // have, plus a line naming the reads that are missing, and never "inbox
  // zero", which would vouch for queues nobody fetched.
  const missing = (loads || []).filter(([, r]) => window.PXR.unloaded(r));
  const nothingLoaded = missing.length > 0 && missing.length === loads.length;
  const missingNames = missing.map(([l]) => l).join(', ');
  const counts = items.reduce(
    (a, i) => ((a[i.kind] = (a[i.kind] || 0) + 1), a),
    {}
  );
  const filtered =
    filter === 'all' ? items : items.filter((i) => i.kind === filter);
  const chips = [
    ['all', 'All', items.length],
    ['approve', 'Approvals', counts.approve || 0],
    ['gate', 'Gates', counts.gate || 0],
    ['media', 'Media', counts.media || 0],
    ['social', 'Social', counts.social || 0],
    ['fail', 'Failures', counts.fail || 0],
    ['alert', 'Alerts', counts.alert || 0],
    ['drift', 'Drift', counts.drift || 0],
  ];

  return (
    <section className="panel panel--amber" style={{ minHeight: 0 }}>
      <header className="panel__head">
        <span className="panel__title">
          <Icon name="bell" size={14} className="panel__ico" />
          NEEDS YOU
        </span>
        <span className="panel__spacer" />
        {!nothingLoaded && (
          <span className="panel__meta">{items.length} OPEN</span>
        )}
      </header>
      {/* Filter chips carry counts ("Approvals · 0"); with nothing loaded
          those zeros would be the same unearned claim as "inbox zero". */}
      {!nothingLoaded && (
        <div
          style={{
            display: 'flex',
            gap: 6,
            padding: '8px 12px',
            borderBottom: '1px solid var(--gl-hairline)',
            flexWrap: 'wrap',
          }}
        >
          {chips.map(([id, lbl, n]) => (
            <button
              key={id}
              className={`tag ${filter === id ? 'tag--cyan' : ''}`}
              style={{
                cursor: 'pointer',
                background: filter === id ? 'var(--gl-cyan-bg)' : 'transparent',
              }}
              onClick={() => setFilter(id)}
            >
              {lbl} · {n}
            </button>
          ))}
        </div>
      )}
      <div
        className="panel__body panel__body--flush"
        style={{ overflowY: 'auto' }}
      >
        {!nothingLoaded && missing.length > 0 && filtered.length > 0 && (
          <NoData
            compact
            res={missing[0][1]}
            label={'Not loaded: ' + missingNames + '. This list is incomplete.'}
          />
        )}
        {nothingLoaded ? (
          <NoData res={missing[0][1]} />
        ) : missing.length > 0 && filtered.length === 0 ? (
          <NoData
            res={missing[0][1]}
            label={
              'Not loaded: ' +
              missingNames +
              '. Nothing in the queues that did load.'
            }
          />
        ) : filtered.length === 0 ? (
          <div className="empty">
            <span className="glyph" aria-hidden="true">
              ✓
            </span>
            Inbox zero. Nothing needs you right now.
          </div>
        ) : (
          filtered.map((it) => (
            <div
              key={it.id}
              className={`act-item act-item--${it.kind}`}
              onClick={() => onOpen(it)}
            >
              <span className="act-item__icon">
                <Icon name={INBOX_ICON[it.kind]} size={14} />
              </span>
              <div className="act-item__body">
                <div className="act-item__title">
                  {it.tags.map(([t, l], i) => (
                    <span key={i} className={`tag tag--${t}`}>
                      {l}
                    </span>
                  ))}
                  <span
                    className="truncate"
                    style={{
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {it.title}
                  </span>
                </div>
                <div className="act-item__sub">
                  {it.sub.map(([k, v], i) => (
                    <span key={i}>
                      <span className="c-dim">{k}</span> <b>{v}</b>
                    </span>
                  ))}
                  <span className="sep">·</span>
                  <span>{it.age}</span>
                </div>
              </div>
              <div
                className="act-item__acts"
                onClick={(e) => e.stopPropagation()}
              >
                {it.kind === 'approve' && (
                  <>
                    {it.detail && it.detail.preview_url ? (
                      <a
                        className="mbtn mbtn--ghost"
                        href={it.detail.preview_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        title="Open the rendered draft in a new tab"
                        style={{ textDecoration: 'none' }}
                      >
                        <Icon name="link" size={12} />
                      </a>
                    ) : null}
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => onApprove(it)}
                    >
                      <Icon name="check" size={12} />
                      Approve
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => (onRejectNotes || onReject)(it)}
                      title="Reject — add a note before sending back"
                    >
                      <Icon name="x" size={12} />
                    </button>
                  </>
                )}
                {it.kind === 'fail' && (
                  <>
                    <button
                      className="mbtn mbtn--amber"
                      onClick={() => onRetry(it)}
                    >
                      <Icon name="retry" size={12} />
                      Retry
                    </button>
                    <button
                      className="mbtn mbtn--danger mbtn--ghost"
                      onClick={() => onReject(it)}
                      title="Kill"
                    >
                      <Icon name="kill" size={12} />
                    </button>
                  </>
                )}
                {it.kind === 'alert' && (
                  <button className="mbtn" onClick={() => onAck(it)}>
                    <Icon name="check" size={12} />
                    Ack
                  </button>
                )}
                {it.kind === 'drift' && (
                  <button
                    className="mbtn mbtn--amber"
                    onClick={() => onFix(it)}
                  >
                    <Icon name="bolt" size={12} />
                    Fix
                  </button>
                )}
                {it.kind === 'media' && (
                  <>
                    {/* The row itself opens the drawer, whose player is the
                        only way to watch a Gate-2 render; this says so. */}
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onOpen(it)}
                      title="Watch the render before deciding"
                    >
                      <Icon name="play" size={12} />
                      Watch
                    </button>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => onMediaApprove(it)}
                      title="Approve · clear for dispatch"
                    >
                      <Icon name="check" size={12} />
                      Approve
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onMediaReject(it)}
                      title="Reject"
                    >
                      <Icon name="x" size={12} />
                    </button>
                  </>
                )}
                {it.kind === 'social' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => onSocialApprove && onSocialApprove(it)}
                    >
                      <Icon name="check" size={12} />
                      Post
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onSocialReject && onSocialReject(it)}
                      title="Reject"
                    >
                      <Icon name="x" size={12} />
                    </button>
                  </>
                )}
                {it.kind === 'gate' && (
                  <>
                    <button
                      className="mbtn mbtn--primary"
                      onClick={() => onGateApprove && onGateApprove(it)}
                      title="Approve — resume the paused pipeline"
                    >
                      <Icon name="check" size={12} />
                      Approve
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      onClick={() => onGateReject && onGateReject(it)}
                      title="Reject — dismiss this run"
                    >
                      <Icon name="x" size={12} />
                    </button>
                  </>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}

/* ─── Service health grid ───────────────────────────────────── */
const LED = { ok: 'led-ok', warn: 'led-warn', err: 'led-err', off: 'led-off' };
function ServiceGrid({ services, onOpen, onRestart, fresh }) {
  const down = services.filter((s) => s.status === 'err').length;
  const warn = services.filter((s) => s.status === 'warn').length;
  return (
    <Panel
      icon="services"
      title="SERVICE HEALTH"
      meta={`${services.length} CONTAINERS · ${down} DOWN · ${warn} DEGRADED`}
      fresh={fresh}
      flush
    >
      <div>
        {services.map((s) => (
          <div key={s.name} className="svc" onClick={() => onOpen(s)}>
            <span className={`svc__led ${LED[s.status]}`} title={s.status} />
            <span className="svc__name">
              {s.name}
              {s.port && <small>:{s.port}</small>}
              <small style={{ color: 'var(--gl-text-muted)' }}>{s.sub}</small>
            </span>
            <span className="svc__metric">{s.metric}</span>
            <span
              className="act-item__acts"
              onClick={(e) => e.stopPropagation()}
            >
              <button
                className="mbtn mbtn--ghost"
                title="Restart"
                onClick={() => onRestart(s)}
              >
                <Icon name="retry" size={12} />
              </button>
            </span>
          </div>
        ))}
      </div>
    </Panel>
  );
}

/* ─── GPU HUD ───────────────────────────────────────────────── */
// Renders one gauge group per card. `gpu.gpus` is the per-card array built in
// api.gpu() (keyed by the exporter's `gpu` label); mock mode and any older
// payload without it fall back to the flat single-card shape, so this stays
// correct on a 1-GPU host. The title no longer hardcodes a model — the real
// name isn't in nvidia_gpu_*, and asserting one card's model over a rig with
// two different cards is exactly the fabrication we avoid elsewhere.
function GpuHud({ gpu, queue, onOpen, load, queueFresh }) {
  const cards = gpu.gpus && gpu.gpus.length ? gpu.gpus : [gpu];
  const queueUnloaded = window.PXR.unloaded(queueFresh);
  const multi = cards.length > 1;
  const q = queue || { holder: null, holders: [], waiters: [], stats: [] };
  // `holders` is the cross-process list; `holder` is its head, kept for
  // older payloads that predate the list. Falling back to the scalar means a
  // stale worker still renders a holder instead of an empty lock.
  const holders =
    (Array.isArray(q.holders) && q.holders.length && q.holders) ||
    (q.holder ? [q.holder] : []);
  return (
    <Panel
      icon="gpu"
      title={
        multi ? `GPU · ${cards.length} cards` : `GPU · ${gpu.name || 'GPU 0'}`
      }
      meta={gpu.driver ? `DRIVER ${gpu.driver}` : 'LIVE · nvidia_gpu'}
      flush
      load={load}
      action="Detail"
      onAction={onOpen}
    >
      {cards.map((c, i) => (
        <div key={c.index != null ? c.index : i}>
          {multi && (
            <div className="section-label">{c.name || `GPU ${c.index}`}</div>
          )}
          <div
            className="gauges"
            style={
              i ? { borderTop: '1px solid var(--gl-hairline)' } : undefined
            }
          >
            <ArcGauge value={c.util} max={100} label="Utilization" unit="%" />
            <ArcGauge
              value={c.temp}
              max={95}
              label="Temp"
              unit="°"
              warnAt={0.74}
              dangerAt={0.88}
            />
            <ArcGauge value={c.power} max={c.powerMax} label="Power" unit="W" />
          </div>
          <div
            className="gauges"
            style={{ borderTop: '1px solid var(--gl-hairline)' }}
          >
            <ArcGauge
              value={c.vramUsed}
              max={c.vramTotal}
              label="VRAM GB"
              warnAt={0.8}
              dangerAt={0.92}
            />
            <ArcGauge value={c.fan} max={100} label="Fan" unit="%" />
            <ArcGauge
              value={c.clock}
              max={c.clockMax || gpu.clockMax}
              label="Clock MHz"
              warnAt={2}
              dangerAt={3}
            />
          </div>
        </div>
      ))}
      {/* GPU-scheduler queue strip (poindexter#914 P0): who holds the lock,
          who's waiting. Live data only — honest "lock free" when idle, never
          fabricated waiters. */}
      <div
        className="mono"
        style={{
          padding: '6px 12px',
          borderTop: '1px solid var(--gl-hairline)',
          fontSize: 10,
        }}
      >
        <div className="section-label" style={{ marginBottom: 2 }}>
          Scheduler
        </div>
        {queueUnloaded ? (
          <div className="c-dim">
            {window.PXR.noDataText(queueFresh).title.toLowerCase()} · scheduler
            queue not read
          </div>
        ) : holders.length ? (
          holders.map((h, i) => (
            <div key={i}>
              <span className="c-cyan">HOLDER</span> {h.owner}
              {h.phase ? ` · ${h.phase}` : ''}
              {h.model ? ` · ${h.model}` : ''} · {Math.round(h.held_for_s)}s
              {/* The holder used to be read from the answering process's own
                  memory, so this line said "lock free" while another container
                  held the card and the waiters below queued behind it. It now
                  comes from Postgres; `source` says so, and an in_process
                  answer is flagged because it can only see one container. */}
              {h.source === 'in_process' ? (
                <span className="c-dim"> · this process only</span>
              ) : null}
            </div>
          ))
        ) : (
          <div className="c-dim">lock free · nothing holding the GPU</div>
        )}
        {(q.waiters || []).slice(0, 3).map((w, i) => (
          <div key={i} className="c-amber">
            → waiting {w.owner}
            {w.phase ? ` · ${w.phase}` : ''} · {Math.round(w.waiting_s)}s
          </div>
        ))}
        {(q.waiters || []).length > 3 && (
          <div className="c-dim">+{q.waiters.length - 3} more waiting</div>
        )}
      </div>
    </Panel>
  );
}

/* ─── Pipeline panel ────────────────────────────────────────── */
const TASK_STATUS = { ok: 'ok', fail: 'err', run: 'run' };
// Task ids are UUIDs on live, short ints in mock. Show a stable 8-char stub so
// the cell never wraps to multiple lines; the full id rides in the title
// attribute and still opens with the row click.
const shortTaskId = (id) => {
  const s = String(id == null ? '' : id);
  return s.includes('-') ? s.slice(0, 8) : s;
};
function PipelinePanel({ pipeline, onOpen, onOpenTask, onRetry, load }) {
  // successRate is a number, or '—'/null when no terminal task is loaded.
  const rate =
    typeof pipeline.successRate === 'number' ? pipeline.successRate + '%' : '—';
  return (
    <Panel
      icon="pipeline"
      title="CONTENT PIPELINE"
      meta={`SUCCESS ${rate} · AVG ${dash(pipeline.avgCompletion)}`}
      flush
      load={load}
      action="Pipeline detail"
      onAction={onOpen}
    >
      <div
        style={{ padding: 12, borderBottom: '1px solid var(--gl-hairline)' }}
      >
        <div className="flow">
          {pipeline.stages.map((s) => (
            <div
              key={s.name}
              className={`flow__stage ${s.state}`}
              onClick={onOpen}
            >
              <div className="flow__stage-name">{s.name}</div>
              <div className="flow__stage-count">{dash(s.count)}</div>
            </div>
          ))}
        </div>
      </div>
      {/* Fixed layout + colgroup so the table always fits its masonry column:
          the Topic/Stage truncate cells ellipsize within their share instead of
          forcing the table wider than the column (which spilled into the next
          column when both were long). */}
      <table className="tbl tbl--fixed">
        <colgroup>
          <col style={{ width: '16%' }} />
          <col style={{ width: '39%' }} />
          <col style={{ width: '27%' }} />
          <col style={{ width: '9%' }} />
          <col style={{ width: '9%' }} />
        </colgroup>
        <thead>
          <tr>
            <th>Task</th>
            <th>Topic</th>
            <th>Stage</th>
            <th className="num">Q</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {pipeline.tasks.slice(0, 6).map((t) => (
            <tr key={t.id} onClick={() => onOpenTask(t)}>
              <td>
                <b title={String(t.id)}>#{shortTaskId(t.id)}</b>
              </td>
              <td
                className="truncate"
                title={t.topic}
                style={{ color: 'var(--gl-text)' }}
              >
                {t.topic}
              </td>
              <td className="truncate" title={t.stage}>
                <StatusText kind={TASK_STATUS[t.status]}>{t.stage}</StatusText>
              </td>
              <td className="num">{t.quality ?? '—'}</td>
              <td className="num" onClick={(e) => e.stopPropagation()}>
                {t.status === 'fail' ? (
                  <button
                    className="mbtn mbtn--amber"
                    onClick={() => onRetry(t)}
                  >
                    <Icon name="retry" size={11} />
                  </button>
                ) : (
                  <Icon
                    name="chevron"
                    size={13}
                    style={{ color: 'var(--gl-text-dim)' }}
                  />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

/* ─── Brain panel ───────────────────────────────────────────────
   Corpus headline (total + by-source) is the real /api/memory/stats read.
   decisions24h / decisions + knowledgeTotal come from /api/brain/stats
   (brain_routes.py). brain_queue was dropped 2026-04-21 — not referenced. */
function BrainPanel({ brain, onOpen, onEmbed, load }) {
  const decisionsKnown = brain.decisions24h != null;
  const sources = brain.bySource || [];
  const max = sources[0]?.[1] || 1;
  const decisions = brain.decisions || [];
  return (
    <Panel
      icon="brain"
      title="BRAIN · SEMANTIC MEMORY"
      meta={`${dash(brain.totalEmbeddings, (n) => n.toLocaleString())} VECTORS`}
      flush
      load={load}
      action="Detail"
      onAction={onOpen}
    >
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 1,
          background: 'var(--gl-hairline)',
        }}
      >
        <div style={{ background: 'var(--gl-surface)', padding: 12 }}>
          <div className="kpi__label">Decisions (24h)</div>
          {decisionsKnown ? (
            <>
              <div
                className="kpi__value"
                style={{ fontSize: 30, color: 'var(--gl-text)' }}
              >
                {brain.decisions24h}
              </div>
              <div
                className="mono c-dim"
                style={{ fontSize: 10, marginTop: 4 }}
              >
                {dash(brain.decisions7d)} past 7d ·{' '}
                {brain.avgConfidence7d != null
                  ? `avg conf ${brain.avgConfidence7d}`
                  : 'conf n/a'}
              </div>
              <div
                className="mono c-dim"
                style={{ fontSize: 10, marginTop: 2 }}
              >
                knowledge{' '}
                {dash(brain.knowledgeTotal, (n) => n.toLocaleString())} entries
              </div>
            </>
          ) : (
            <>
              <div
                className="kpi__value"
                style={{ fontSize: 30, color: 'var(--gl-text-muted)' }}
              >
                —
              </div>
              <div
                className="mono c-dim"
                style={{ fontSize: 10, marginTop: 4 }}
              >
                brain_decisions · loading…
              </div>
            </>
          )}
        </div>
        <div style={{ background: 'var(--gl-surface)', padding: 12 }}>
          <div className="kpi__label" style={{ marginBottom: 8 }}>
            By source
          </div>
          {sources.map(([k, v], i) => (
            <div key={k} style={{ marginBottom: 6 }}>
              <div
                className="mono"
                style={{
                  fontSize: 10,
                  display: 'flex',
                  justifyContent: 'space-between',
                  color: 'var(--gl-text-muted)',
                  marginBottom: 2,
                }}
              >
                <span>{k}</span>
                <span className="c-text tnum">{v.toLocaleString()}</span>
              </div>
              <Meter value={v} max={max} color={i === 0 ? '' : 'amber'} />
            </div>
          ))}
        </div>
      </div>
      <div
        style={{
          padding: '10px 12px',
          borderTop: '1px solid var(--gl-hairline)',
        }}
      >
        <div className="kpi__label" style={{ marginBottom: 8 }}>
          Recent decisions
        </div>
        {decisions.length > 0 ? (
          <div className="feed" style={{ padding: 0 }}>
            {decisions.slice(0, 4).map((d, i) => (
              <div key={i} className="feed__line" style={{ padding: '2px 0' }}>
                <span className="feed__ts">{d.ts}</span>
                <span className={`feed__tag c-${d.tone}`}>
                  {d.kind.toUpperCase()}
                </span>
                <span className="feed__msg">{d.msg}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            {PX.api.isLive()
              ? 'no decisions yet'
              : 'brain_decisions · mock mode'}
          </div>
        )}
      </div>
    </Panel>
  );
}

/* ─── Cost panel ────────────────────────────────────────────── */
function CostPanel({ cost, onOpen, fresh }) {
  const live = window.PX.api.isLive();
  // null when the budget read carried neither a percentage nor both figures.
  const pct =
    cost.percentUsed != null
      ? cost.percentUsed
      : cost.monthToDate != null && cost.budget
        ? (cost.monthToDate / cost.budget) * 100
        : null;
  const warn = (pct != null && pct > 80) || cost.status === 'warning';
  const usd = (v, d = 2) => dash(v, (n) => '$' + Number(n).toFixed(d));
  const energyUsd = cost.electricityUsdMonth;
  // The honest cost rows. Infra is $0 (self-hosted); the real levers are LLM/API
  // spend vs cap (the headline) + measured electricity (cost_ledger's real
  // 5-min ledger, not an estimate). `electricityUsdMonth == null` means live
  // mode with no backend read → explicit "backend read pending", never a
  // fabricated number (feedback_no_dummy_data).
  //
  // Infra and Agent API are mock-only rows. Both are figures typed into the
  // seed ("$0/mo", "$0.00/mo · agents paused 2026-06-09"), not reads: the
  // console has no by-provider cost route, so live mode does not print them.
  const rows = [
    !live && ['Infra', '$0/mo', cost.infraNote],
    [
      'Energy',
      energyUsd != null ? `$${energyUsd.toFixed(2)}/mo` : '— pending',
      energyUsd != null
        ? window.PX.api.electricitySourceNote(
            cost.electricitySource,
            cost.electricityCoveragePct
          )
        : 'backend read pending',
    ],
    [
      'Daily burn',
      cost.dailyBurn != null ? `${usd(cost.dailyBurn)}/day` : '—',
      `projected ${usd(cost.projected)} this month`,
    ],
    !live && [
      'Agent API',
      `$${(cost.agentApiMonth ?? 0).toFixed(2)}/mo`,
      cost.agentApiNote,
    ],
  ].filter(Boolean);
  return (
    <Panel
      icon="cost"
      title="COST CONTROL"
      meta={`PROJECTED ${usd(cost.projected, 0)} / ${dash(cost.budget, (b) => '$' + b)}`}
      fresh={fresh}
      flush
      action="Detail"
      onAction={onOpen}
    >
      <div style={{ padding: 12 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'baseline',
            gap: 8,
            marginBottom: 4,
          }}
        >
          <span className="kpi__value" style={{ fontSize: 30 }}>
            {cost.monthToDate != null && (
              <span className="unit" style={{ fontSize: 15 }}>
                $
              </span>
            )}
            {dash(cost.monthToDate, (n) => Number(n).toFixed(2))}
          </span>
          <span className="mono c-dim" style={{ fontSize: 11 }}>
            LLM/API spend · month ·{' '}
            {pct != null ? `${pct.toFixed(0)}% of cap` : 'cap not reported'}
          </span>
        </div>
        <Meter
          value={cost.monthToDate}
          max={cost.budget}
          color={warn ? 'amber' : 'mint'}
        />
        <div style={{ marginTop: 14 }}>
          {rows.map(([label, val, note]) => (
            <div
              key={label}
              className="svc"
              style={{
                gridTemplateColumns: '1fr auto',
                padding: '6px 0',
                borderColor: 'var(--gl-hairline)',
                cursor: 'default',
              }}
            >
              <span className="svc__name" style={{ fontSize: 11 }}>
                {label}
                <small>{note}</small>
              </span>
              <span className="svc__metric c-text">{val}</span>
            </div>
          ))}
        </div>
        <div
          className="mono c-mint"
          style={{
            fontSize: 10.5,
            marginTop: 10,
            display: 'flex',
            alignItems: 'center',
            gap: 6,
          }}
        >
          <span aria-hidden="true">✓</span> infra fully self-hosted — only
          energy + LLM/API spend cost real money
        </div>
      </div>
    </Panel>
  );
}

/* ─── Audit / live feed ─────────────────────────────────────── */
function AuditFeed({ lines, onOpen, load }) {
  return (
    <Panel
      icon="audit"
      title="EVENT STREAM"
      load={load}
      meta={
        <span>
          <span className="live-dot" style={{ marginRight: 6 }} />
          LIVE
        </span>
      }
      flush
      action="Audit log"
      onAction={onOpen}
    >
      <div className="feed" style={{ maxHeight: 280, overflowY: 'auto' }}>
        {lines.map((l, i) => (
          <div
            key={l.key || i}
            className={`feed__line ${l.fresh ? 'flash' : ''}`}
          >
            <span className="feed__ts">{l.ts}</span>
            <span className={`feed__tag c-${l.tag[0]}`}>{l.tag[1]}</span>
            <span
              className="feed__msg"
              dangerouslySetInnerHTML={{ __html: l.html }}
            />
          </div>
        ))}
      </div>
    </Panel>
  );
}

Object.assign(window, {
  KpiStrip,
  ActionInbox,
  ServiceGrid,
  GpuHud,
  PipelinePanel,
  BrainPanel,
  CostPanel,
  AuditFeed,
});
