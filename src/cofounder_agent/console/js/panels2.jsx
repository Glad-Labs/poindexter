/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — gap-closing panels.
   Revenue · Media (Stage 2) · QA Rails · Sub-tool Launcher · Social · Newsletter.
   ────────────────────────────────────────────────────────────── */

/* ─── Social Distribution — per-post per-platform draft queue ── */
// GET /api/social/drafts → {drafts:[…]}. Shows every draft's status, error,
// retry count, Postiz post ID, and the article it promotes (title +
// resolved post/task id — resolved server-side since post_id itself stays
// null until the linked post publishes) — granularity the Grafana aggregate
// stats don't have. Pending drafts surface here AND in the action inbox
// (kind='social'), but only once their post is published (see draftToInbox
// in app.jsx); this table is the only place to identify a draft before that.
// No mock data: honest-empty in mock mode (no fabricated draft rows).
const SOCIAL_STATUS_TAG = {
  pending: 'amber',
  approved: 'cyan',
  // Decided and waiting on its slot — not amber, because it is not asking
  // the operator for anything.
  scheduled: 'cyan',
  posted: 'mint',
  failed: 'red',
  rejected: 'red',
};
const SOCIAL_PLAT_TAG = {
  twitter: 'cyan',
  x: 'cyan',
  linkedin: 'cyan',
  reddit: 'amber',
  mastodon: 'mint',
  instagram: 'amber',
  tiktok: 'red',
};
// Status chips, in queue order (what needs you → what happened → what didn't).
// 'all' stays the default: the scroll cap already fixes the height, so nothing
// should vanish from the operator's view without them asking for it.
const SOCIAL_FILTERS = [
  ['all', 'All'],
  ['pending', 'Pending'],
  ['scheduled', 'Scheduled'],
  ['approved', 'Approved'],
  ['posted', 'Posted'],
  ['failed', 'Failed'],
  ['rejected', 'Rejected'],
];
// Render a fire time in the viewer's locale. Stored UTC, shown local — the
// same store-UTC/present-local split the backend uses.
function formatSlot(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
function SocialPanel({
  social,
  onApprove,
  onReject,
  onSchedule,
  onUnschedule,
  load,
}) {
  const PX = window.PX;
  const [filter, setFilter] = React.useState('all');
  const drafts = (social && social.drafts) || [];
  // Two different numbers, each correct for its own job:
  //   `counts`/`total` — server-sent, span every row in the table. The KPI row
  //     summarises the table, so it reads these; counting the returned page
  //     instead would report the window and call it the table.
  //   `windowCounts` — derived from the returned page. A filter chip is a
  //     control, so its number must predict what clicking it shows, and the
  //     filter applies client-side to the page.
  // They agree until the page is truncated, and truncation can only ever drop
  // posted/rejected tombstones (the server sorts live rows —
  // pending/scheduled/failed — first), so the numbers an operator acts on
  // never diverge. `withheld` reconciles the two.
  const counts =
    (social && social.status_counts) ||
    drafts.reduce((a, d) => ((a[d.status] = (a[d.status] || 0) + 1), a), {});
  const total =
    social && typeof social.total === 'number' ? social.total : drafts.length;
  const windowCounts = drafts.reduce(
    (a, d) => ((a[d.status] = (a[d.status] || 0) + 1), a),
    {}
  );
  const pending = counts.pending || 0;
  const scheduled = counts.scheduled || 0;
  const posted = counts.posted || 0;
  const failed = counts.failed || 0;
  const withheld = Math.max(0, total - drafts.length);
  const shown =
    filter === 'all' ? drafts : drafts.filter((d) => d.status === filter);
  return (
    <Panel
      icon="pulse"
      title="SOCIAL DISTRIBUTION"
      meta={`${pending} PENDING · ${scheduled} QUEUED · ${posted} POSTED · ${failed} FAILED`}
      flush
      load={load}
    >
      <div
        style={{
          padding: 12,
          borderBottom: '1px solid var(--gl-hairline)',
          display: 'flex',
          gap: 24,
          alignItems: 'flex-end',
        }}
      >
        <div>
          <span
            className={`kpi__value ${pending > 0 ? 'is-amber' : ''}`}
            style={{ fontSize: 26 }}
          >
            {pending}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            pending approval
          </div>
        </div>
        <div>
          <span className="kpi__value is-cyan" style={{ fontSize: 26 }}>
            {scheduled}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            queued
          </div>
        </div>
        <div>
          <span className="kpi__value is-mint" style={{ fontSize: 26 }}>
            {posted}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            posted
          </div>
        </div>
        <div>
          <span
            className={`kpi__value ${failed > 0 ? 'is-red' : ''}`}
            style={{ fontSize: 26 }}
          >
            {failed}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            failed
          </div>
        </div>
        {!PX.api.isLive() && (
          <span
            className="mono c-dim"
            style={{ fontSize: 10, marginLeft: 'auto' }}
          >
            live only · no mock data
          </span>
        )}
      </div>
      {drafts.length > 0 && (
        <div
          style={{
            display: 'flex',
            gap: 6,
            padding: '8px 12px',
            borderBottom: '1px solid var(--gl-hairline)',
            flexWrap: 'wrap',
          }}
        >
          {SOCIAL_FILTERS.map(([id, lbl]) => (
            <button
              key={id}
              className={`tag ${filter === id ? 'tag--cyan' : ''}`}
              style={{
                cursor: 'pointer',
                background: filter === id ? 'var(--gl-cyan-bg)' : 'transparent',
              }}
              onClick={() => setFilter(id)}
            >
              {lbl} · {id === 'all' ? drafts.length : windowCounts[id] || 0}
            </button>
          ))}
          {withheld > 0 && (
            <span
              className="mono c-dim"
              style={{ fontSize: 10, marginLeft: 'auto', alignSelf: 'center' }}
              title={
                'Older posted/rejected drafts beyond the fetch limit. ' +
                'Pending, scheduled and failed drafts always sort first, ' +
                'so nothing awaiting a decision — or awaiting its slot — ' +
                'is hidden here.'
              }
            >
              +{withheld} older not shown
            </span>
          )}
        </div>
      )}
      {drafts.length === 0 ? (
        <div className="empty">
          <span className="glyph" aria-hidden="true">
            ◌
          </span>
          {PX.api.isLive()
            ? 'No social drafts found'
            : 'Connect live to see drafts'}
        </div>
      ) : shown.length === 0 ? (
        <div className="empty">
          <span className="glyph" aria-hidden="true">
            ◌
          </span>
          No {filter} drafts
        </div>
      ) : (
        <div className="tblscroll">
          <table className="tbl tbl--social">
            <thead>
              <tr>
                {[
                  'Platform',
                  'Status',
                  'Article',
                  'Scheduled',
                  'Error',
                  'Retries',
                  'Postiz ID',
                  'Posted',
                  '',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((d) => (
                <tr key={d.id}>
                  <td>
                    <span
                      className={`tag tag--${SOCIAL_PLAT_TAG[d.platform] || 'cyan'}`}
                    >
                      {d.platform}
                    </span>
                  </td>
                  <td>
                    <span
                      className={`tag tag--${SOCIAL_STATUS_TAG[d.status] || 'cyan'}`}
                    >
                      {d.status}
                    </span>
                  </td>
                  <td style={{ maxWidth: 200 }}>
                    <div className="truncate" title={d.title || ''}>
                      {d.title || '—'}
                    </div>
                    <div
                      className="mono c-dim"
                      style={{ fontSize: 9, marginTop: 2 }}
                      title={d.resolved_post_id || d.pipeline_task_id || ''}
                    >
                      {d.resolved_post_id
                        ? `POST ${String(d.resolved_post_id).slice(0, 8)}`
                        : `TASK ${String(d.pipeline_task_id).slice(0, 8)}`}
                    </div>
                  </td>
                  <td
                    className="mono c-dim"
                    style={{ fontSize: 10, whiteSpace: 'nowrap' }}
                    title={d.scheduled_at || ''}
                  >
                    {formatSlot(d.scheduled_at)}
                  </td>
                  <td
                    className="truncate"
                    style={{
                      maxWidth: 180,
                      color: d.error ? 'var(--gl-red)' : 'var(--gl-text-dim)',
                      fontSize: 10,
                    }}
                    title={d.error || ''}
                  >
                    {d.error || '—'}
                  </td>
                  <td className="mono c-dim">{d.retry_count || 0}</td>
                  <td
                    className="mono c-dim truncate"
                    style={{ fontSize: 10, maxWidth: 100 }}
                    title={d.postiz_post_id || ''}
                  >
                    {d.postiz_post_id
                      ? String(d.postiz_post_id).slice(0, 14)
                      : '—'}
                  </td>
                  <td className="mono c-dim" style={{ fontSize: 10 }}>
                    {d.posted_at
                      ? new Date(d.posted_at).toLocaleDateString()
                      : '—'}
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {d.status === 'pending' && (
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button
                          className="mbtn mbtn--primary"
                          style={{ padding: '2px 8px', fontSize: 10 }}
                          onClick={() => onApprove && onApprove(d)}
                        >
                          <Icon name="check" size={10} />
                          Post
                        </button>
                        <button
                          className="mbtn mbtn--ghost"
                          style={{ padding: '2px 6px', fontSize: 10 }}
                          onClick={() => onSchedule && onSchedule(d)}
                          title="Schedule for later"
                        >
                          <Icon name="clock" size={10} />
                        </button>
                        <button
                          className="mbtn mbtn--ghost"
                          style={{ padding: '2px 6px', fontSize: 10 }}
                          onClick={() => onReject && onReject(d)}
                          title="Reject"
                        >
                          <Icon name="x" size={10} />
                        </button>
                      </div>
                    )}
                    {d.status === 'scheduled' && (
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button
                          className="mbtn mbtn--ghost"
                          style={{ padding: '2px 8px', fontSize: 10 }}
                          onClick={() => onApprove && onApprove(d)}
                          title="Skip the wait and post now"
                        >
                          <Icon name="check" size={10} />
                          Now
                        </button>
                        <button
                          className="mbtn mbtn--ghost"
                          style={{ padding: '2px 6px', fontSize: 10 }}
                          onClick={() => onSchedule && onSchedule(d)}
                          title="Change the time"
                        >
                          <Icon name="clock" size={10} />
                        </button>
                        <button
                          className="mbtn mbtn--ghost"
                          style={{ padding: '2px 6px', fontSize: 10 }}
                          onClick={() => onUnschedule && onUnschedule(d)}
                          title="Cancel the schedule (back to pending)"
                        >
                          <Icon name="x" size={10} />
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

/* ─── Findings — probe-routing triage (#461) ────────────────── */
// Read-only: findings are audit_log rows the brain's findings_alert_router
// delivers autonomously (watermark-based). There is no ack/route HTTP surface,
// so this panel surfaces "what fired, how it routed, what's still pending" —
// no fabricated mutation buttons (matches the self-heal-not-suppress model).
const SEV_TAG = {
  critical: 'red',
  warn: 'amber',
  warning: 'amber',
  info: 'cyan',
};
const SEV_LED = {
  critical: 'led-err',
  warn: 'led-warn',
  warning: 'led-warn',
  info: 'led-off',
};
const FINDING_STATUS_TAG = {
  PENDING: 'amber',
  routed: 'mint',
  'log-only': 'cyan',
};
function FindingsPanel({ findings, onOpen, fresh }) {
  const f = findings || {};
  const rows = f.findings || [];
  const emitted = (f.counts && f.counts.emitted) || 0;
  const pending = (f.counts && f.counts.pending) || 0;
  return (
    <Panel
      icon="alert"
      title="FINDINGS"
      meta={`${emitted} EMITTED · ${pending} PENDING`}
      fresh={fresh}
      flush
      action="Detail"
      onAction={onOpen}
    >
      <div
        style={{ padding: 12, borderBottom: '1px solid var(--gl-hairline)' }}
      >
        <div style={{ display: 'flex', gap: 20 }}>
          <div>
            <span className="kpi__value" style={{ fontSize: 26 }}>
              {emitted}
            </span>
            <div className="mono c-dim" style={{ fontSize: 10 }}>
              emitted · {f.hours || 168}h
            </div>
          </div>
          <div>
            <span
              className={`kpi__value ${pending ? 'is-amber' : ''}`}
              style={{ fontSize: 26 }}
            >
              {pending}
            </span>
            <div className="mono c-dim" style={{ fontSize: 10 }}>
              pending delivery
            </div>
          </div>
        </div>
        <div
          style={{ display: 'flex', gap: 6, marginTop: 8, flexWrap: 'wrap' }}
        >
          {(f.by_severity || []).map((s) => (
            <span
              key={s.severity}
              className={`tag tag--${SEV_TAG[s.severity] || 'cyan'}`}
            >
              {s.severity} · {s.count}
            </span>
          ))}
        </div>
      </div>
      <div>
        {rows.length === 0 ? (
          <div className="empty">
            <span className="glyph" aria-hidden="true">
              ✓
            </span>
            No findings in the last {f.hours || 168}h.
          </div>
        ) : (
          rows.slice(0, 8).map((row) => (
            <div
              key={row.id}
              className="svc"
              style={{
                gridTemplateColumns: 'auto 1fr auto',
                cursor: 'default',
              }}
            >
              <span
                className={`svc__led ${SEV_LED[row.severity] || 'led-off'}`}
                title={row.severity}
              />
              <span className="svc__name truncate">
                {row.kind}
                <small>{row.title || row.source}</small>
              </span>
              <span className="act-item__acts">
                <span
                  className={`tag tag--${FINDING_STATUS_TAG[row.status] || 'cyan'}`}
                >
                  {row.status}
                </span>
                <span className="tag" title="delivery policy">
                  {row.delivery}
                </span>
              </span>
            </div>
          ))
        )}
      </div>
    </Panel>
  );
}

/* ─── Memory recall — semantic search over the pgvector corpus ───
   GET /api/memory/search?q=&source_table=&limit= . This is the recall surface
   the Brain drawer hosts — and doubles as "recall decision" (scope to
   memory/brain to pull decision-log embeddings). Read-only. `sources` is the
   live by_source_table list ([key,count]) so the scope select stays
   data-driven; the embedded mock returns canned hits offline. */
function MemorySearch({ sources }) {
  const [q, setQ] = React.useState('');
  const [scope, setScope] = React.useState('');
  const [s, setS] = React.useState({ status: 'idle', hits: [], err: '' });
  const keys = (sources || []).map(([k]) => k);
  const inputStyle = {
    background: 'var(--gl-surface-2)',
    color: 'var(--gl-text)',
    border: '1px solid var(--gl-hairline)',
    borderRadius: 4,
    padding: '6px 8px',
    fontSize: 12,
  };
  const run = async () => {
    const query = q.trim();
    if (!query) return;
    setS({ status: 'loading', hits: [], err: '' });
    try {
      const opts =
        '&limit=10' +
        (scope ? '&source_table=' + encodeURIComponent(scope) : '');
      const res = await PX.api.memorySearch(query, opts);
      const hits = (res && res.hits) || [];
      setS({ status: hits.length ? 'done' : 'empty', hits, err: '' });
    } catch (e) {
      setS({ status: 'error', hits: [], err: e.message });
    }
  };
  return (
    <>
      <div className="section-label">Recall — semantic search</div>
      <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
        <input
          type="text"
          style={{ ...inputStyle, flex: 1, minWidth: 0 }}
          placeholder='e.g. "why cost tiers over hardcoded models"'
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyUp={(e) => e.key === 'Enter' && run()}
        />
        {keys.length > 0 && (
          <select
            style={inputStyle}
            value={scope}
            onChange={(e) => setScope(e.target.value)}
            title="scope to a source_table (memory / brain = decisions)"
          >
            <option value="">all</option>
            {keys.map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
        )}
        <button className="mbtn mbtn--primary" onClick={run}>
          <Icon name="search" size={11} />
          Search
        </button>
      </div>
      {s.status === 'loading' && (
        <div className="mono c-dim" style={{ fontSize: 11 }}>
          Searching…
        </div>
      )}
      {s.status === 'error' && (
        <div className="mono c-red" style={{ fontSize: 11 }}>
          Search failed — {s.err}
        </div>
      )}
      {s.status === 'empty' && (
        <div className="mono c-dim" style={{ fontSize: 11 }}>
          No matches.
        </div>
      )}
      {s.status === 'done' &&
        s.hits.map((h, i) => (
          <div
            key={i}
            style={{
              background: 'var(--gl-surface)',
              border: '1px solid var(--gl-hairline)',
              borderRadius: 4,
              padding: '6px 8px',
              marginBottom: 6,
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 8,
              }}
            >
              <span className="mono c-cyan" style={{ fontSize: 10 }}>
                {h.source_table}#{h.source_id}
                {h.writer ? ' · ' + h.writer : ''}
              </span>
              <span className="mono c-mint tnum" style={{ fontSize: 10 }}>
                {(h.similarity != null ? h.similarity : 0).toFixed(3)}
              </span>
            </div>
            <div
              className="c-text"
              style={{ fontSize: 11, marginTop: 3, lineHeight: 1.4 }}
            >
              {(h.text_preview || '').slice(0, 240)}
            </div>
          </div>
        ))}
    </>
  );
}

/* ─── Revenue ───────────────────────────────────────────────── */
function RevenuePanel({ revenue, onOpen }) {
  // Live passes null: the console has no revenue read. Say so and point at the
  // board that has one, instead of printing "$0 · PRE-REVENUE" and three zero
  // counters that nobody fetched.
  if (!revenue) {
    return (
      <Panel icon="pulse" title="REVENUE" flush>
        <NoSource>
          The console has no revenue read (no /api/revenue route). Real figures,
          from <span className="c-cyan">revenue_events</span>, are on the{' '}
          <a
            href={window.PX.api.grafanaBase() + '/d/revenue'}
            target="_blank"
            rel="noopener noreferrer"
          >
            Grafana Revenue board
          </a>
          .
        </NoSource>
      </Panel>
    );
  }
  const r = revenue;
  // Pre-revenue until the engine records a real sale. No fabricated figures
  // (feedback_no_dummy_data) — render an honest $0 / "billing not live yet"
  // and drop the MoM delta / daily chart / top-posts (all meaningless at $0).
  const live = !!r.live && r.month > 0;
  const delta =
    live && r.prevMonth > 0
      ? Math.round(((r.month - r.prevMonth) / r.prevMonth) * 100)
      : null;
  return (
    <Panel
      icon="pulse"
      title="REVENUE"
      meta={live ? `MRR $${r.mrr} · LEMON SQUEEZY` : 'PRE-REVENUE'}
      flush
      action="Detail"
      onAction={onOpen}
    >
      <div
        style={{ padding: 12, borderBottom: '1px solid var(--gl-hairline)' }}
      >
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
          <span
            className={`kpi__value ${live ? 'is-mint' : 'c-dim'}`}
            style={{ fontSize: 32 }}
          >
            <span className="unit" style={{ fontSize: 16 }}>
              $
            </span>
            {r.month.toLocaleString()}
          </span>
          {delta != null && (
            <span
              className={`delta ${delta >= 0 ? 'delta--up' : 'delta--down'}`}
            >
              {delta >= 0 ? '+' : ''}
              {delta}% MoM
            </span>
          )}
        </div>
        <div className="mono c-dim" style={{ fontSize: 10, marginTop: 2 }}>
          {live
            ? `month to date · $${r.today} today · net $${r.net.toLocaleString()}`
            : 'billing not live yet · Lemon Squeezy store gated'}
        </div>
        {live && (
          <div style={{ marginTop: 10 }}>
            <MiniBars
              data={r.daily}
              color="cyan"
              labels={['30d', 'today']}
              height={48}
            />
          </div>
        )}
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(3,1fr)',
          gap: 1,
          background: 'var(--gl-hairline)',
        }}
      >
        {[
          ['Orders', r.orders, ''],
          ['Subs', r.subscriptions, live ? 'is-mint' : ''],
          ['Refunds', r.refunds, r.refunds > 0 ? 'is-amber' : ''],
        ].map(([l, v, c]) => (
          <div
            key={l}
            style={{ background: 'var(--gl-surface)', padding: '9px 12px' }}
          >
            <div className="kpi__label">{l}</div>
            <div className={`kpi__value ${c}`} style={{ fontSize: 22 }}>
              {v}
            </div>
          </div>
        ))}
      </div>
      <div style={{ padding: '10px 12px' }}>
        <div className="kpi__label" style={{ marginBottom: 8 }}>
          Top earning posts
        </div>
        {live && r.topPosts.length ? (
          r.topPosts.slice(0, 3).map((p) => (
            <div
              key={p.title}
              className="svc"
              style={{
                gridTemplateColumns: '1fr auto',
                padding: '6px 0',
                cursor: 'default',
              }}
            >
              <span
                className="svc__name truncate"
                style={{ fontSize: 11 }}
                title={p.title}
              >
                {p.title}
              </span>
              <span className="svc__metric c-mint">${p.rev}</span>
            </div>
          ))
        ) : (
          <div className="c-dim" style={{ fontSize: 11 }}>
            No sales yet — the first order lights this up.
          </div>
        )}
      </div>
    </Panel>
  );
}

/* ─── Media pipeline (Stage 2) ──────────────────────────────── */
const MEDIUM_TAG = { video: 'cyan', podcast: 'amber', short: 'mint' };
function MediaPanel({ media, onOpenItem, onApprove, onReject, fresh }) {
  const m = media || {};
  const queue = m.queue || [];
  // Render-rate KPIs have no read on the media-approval route → '—' in live
  // (feedback_no_dummy_data); gate2Pending + the queue are the real signals.
  const dash = (v, suffix = '') => (v == null ? '—' : v + suffix);
  const meta =
    m.renderSuccess24h != null
      ? `RENDER ${m.renderSuccess24h}% · ${m.dispatched} DISPATCHED`
      : `${m.gate2Pending ?? 0} GATE-2 PENDING`;
  return (
    <Panel
      icon="play"
      title="MEDIA PIPELINE · STAGE 2"
      meta={meta}
      fresh={fresh}
      flush
    >
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(3,1fr)',
          gap: 1,
          background: 'var(--gl-hairline)',
          borderBottom: '1px solid var(--gl-hairline)',
        }}
      >
        {[
          ['Render OK 24h', dash(m.renderSuccess24h, '%'), ''],
          [
            'Gate-2 pending',
            dash(m.gate2Pending),
            m.gate2Pending > 0 ? 'is-amber' : '',
          ],
          ['Videos total', dash(m.videosPersisted), ''],
        ].map(([l, v, c]) => (
          <div
            key={l}
            style={{ background: 'var(--gl-surface)', padding: '9px 12px' }}
          >
            <div className="kpi__label">{l}</div>
            <div className={`kpi__value ${c}`} style={{ fontSize: 20 }}>
              {v}
            </div>
          </div>
        ))}
      </div>
      <div>
        {queue.length === 0 ? (
          <div className="mono c-dim" style={{ padding: 12, fontSize: 11 }}>
            No media awaiting Gate-2.
          </div>
        ) : (
          queue.map((it) => (
            <div
              key={it.id}
              className="svc"
              style={{
                gridTemplateColumns: 'auto 1fr auto auto',
                cursor: 'pointer',
              }}
              onClick={() => onOpenItem(it)}
            >
              <span className={`tag tag--${MEDIUM_TAG[it.medium] || 'cyan'}`}>
                {it.medium}
              </span>
              <span
                className="svc__name truncate"
                style={{ fontSize: 11 }}
                title={it.title}
              >
                {it.title}
                <small>
                  {it.dur ? it.dur + ' · ' : ''}Q{it.quality ?? '—'}
                </small>
              </span>
              <span className="svc__metric c-dim">{it.age}</span>
              <span
                className="act-item__acts"
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  className="mbtn mbtn--ghost"
                  title="Watch the render before deciding"
                  onClick={() => onOpenItem(it)}
                >
                  <Icon name="play" size={11} />
                </button>
                <button
                  className="mbtn mbtn--primary"
                  title="Approve · clear for dispatch"
                  onClick={() => onApprove(it)}
                >
                  <Icon name="check" size={11} />
                </button>
                {onReject && (
                  <button
                    className="mbtn mbtn--danger mbtn--ghost"
                    title="Reject · regenerate"
                    onClick={() => onReject(it)}
                  >
                    <Icon name="x" size={11} />
                  </button>
                )}
              </span>
            </div>
          ))
        )}
      </div>
    </Panel>
  );
}

/* ─── Scheduled-publish queue ───────────────────────────────────
   Read from GET /api/scheduling; depth / next-slot / past-due / upcoming-24h
   are DERIVED from each row's published_at (calculated, not stored). Per-row
   shift (+1h / −1h) reschedules via PATCH /api/scheduling/shift. */
function relWhen(ms) {
  const past = ms < 0;
  const s = Math.abs(ms) / 1000;
  let v;
  if (s < 3600) v = Math.max(1, Math.round(s / 60)) + 'm';
  else if (s < 86400) v = Math.round(s / 3600) + 'h';
  else v = Math.round(s / 86400) + 'd';
  return past ? v + ' overdue' : 'in ' + v;
}
function SchedulePanel({ schedule, onShift, fresh }) {
  const s = schedule || {};
  const now = Date.now();
  const rows = (s.rows || [])
    .map((r) => ({ ...r, _t: new Date(r.published_at).getTime() }))
    .filter((r) => isFinite(r._t))
    .sort((a, b) => a._t - b._t);
  const depth = s.count != null ? s.count : rows.length;
  const future = rows.filter((r) => r._t >= now);
  const pastDue = rows.length - future.length;
  const upcoming24 = future.filter((r) => r._t < now + 86400000).length;
  const nextSlot = future.length ? relWhen(future[0]._t - now) : '—';
  const clock = (t) =>
    new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  return (
    <Panel
      icon="refresh"
      title="SCHEDULED PUBLISH · QUEUE"
      meta={`${depth} QUEUED · ${pastDue} PAST-DUE`}
      fresh={fresh}
      flush
    >
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4,1fr)',
          gap: 1,
          background: 'var(--gl-hairline)',
          borderBottom: '1px solid var(--gl-hairline)',
        }}
      >
        {[
          ['Depth', depth, ''],
          ['Next slot', nextSlot, ''],
          ['Past-due', pastDue, pastDue > 0 ? 'is-amber' : ''],
          ['Upcoming 24h', upcoming24, ''],
        ].map(([l, v, c]) => (
          <div
            key={l}
            style={{ background: 'var(--gl-surface)', padding: '9px 12px' }}
          >
            <div className="kpi__label">{l}</div>
            <div className={`kpi__value ${c}`} style={{ fontSize: 18 }}>
              {v}
            </div>
          </div>
        ))}
      </div>
      <div>
        {rows.length === 0 ? (
          <div className="mono c-dim" style={{ padding: 12, fontSize: 11 }}>
            Nothing scheduled.
          </div>
        ) : (
          rows.slice(0, 6).map((r) => {
            const overdue = r._t < now;
            return (
              <div
                key={r.post_id}
                className="svc"
                style={{ gridTemplateColumns: 'auto 1fr auto auto' }}
              >
                <span
                  className={`svc__led ${overdue ? 'led-warn' : 'led-ok'}`}
                  title={overdue ? 'past-due' : 'scheduled'}
                />
                <span
                  className="svc__name truncate"
                  style={{ fontSize: 11 }}
                  title={r.title}
                >
                  {r.title}
                  <small>
                    {clock(r._t)} · {relWhen(r._t - now)}
                  </small>
                </span>
                <span className="svc__metric c-dim">{r.status}</span>
                {onShift && (
                  <span
                    className="act-item__acts"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <button
                      className="mbtn mbtn--ghost"
                      title="Push back 1 hour"
                      onClick={() => onShift(r.post_id, '1 hour')}
                    >
                      +1h
                    </button>
                    <button
                      className="mbtn mbtn--ghost"
                      title="Pull forward 1 hour"
                      onClick={() => onShift(r.post_id, '-1 hour')}
                    >
                      −1h
                    </button>
                  </span>
                )}
              </div>
            );
          })
        )}
      </div>
    </Panel>
  );
}

/* ─── SEO refresh pipeline ───────────────────────────────────────
   Read from GET /api/seo. The opportunity queue (open+queued, highest gap_score
   first) is what the seo.refresh loop will act on; recent refreshes show the
   baseline→outcome SERP-position delta (positive = moved up). Read-only — the
   loop is autonomous, so the panel observes (no buttons). */
const SEO_TIER_TAG = {
  quick_win: 'mint',
  high_value: 'cyan',
  long_tail: 'amber',
};
function seoAgo(iso) {
  if (!iso) return '';
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (!isFinite(s) || s < 0) return '';
  if (s < 3600) return Math.round(s / 60) + 'm';
  if (s < 86400) return Math.round(s / 3600) + 'h';
  return Math.round(s / 86400) + 'd';
}
function SeoPanel({ seo, fresh }) {
  const s = seo || {};
  const queue = s.queue || [];
  const refreshes = s.refreshes || [];
  const byStatus = {};
  (s.by_status || []).forEach((r) => {
    byStatus[r.status] = r.count;
  });
  const num = (v, d = 1) => (v != null ? Number(v).toFixed(d) : '—');
  return (
    <Panel
      icon="search"
      title="SEO REFRESH · OPPORTUNITIES"
      meta={`${byStatus.open || 0} OPEN · ${byStatus.queued || 0} QUEUED · ${byStatus.refreshed || 0} REFRESHED`}
      fresh={fresh}
      flush
    >
      <div>
        {queue.length === 0 ? (
          <div className="mono c-dim" style={{ padding: 12, fontSize: 11 }}>
            No open opportunities.
          </div>
        ) : (
          queue.slice(0, 5).map((o) => (
            <div
              key={o.id}
              className="svc"
              style={{ gridTemplateColumns: 'auto 1fr auto auto' }}
            >
              <span className={`tag tag--${SEO_TIER_TAG[o.tier] || 'cyan'}`}>
                {o.tier}
              </span>
              <span
                className="svc__name truncate"
                style={{ fontSize: 11 }}
                title={o.target_query || o.slug}
              >
                {o.target_query || o.slug}
                <small>
                  pos {num(o.position)} · {o.impressions} impr
                </small>
              </span>
              <span
                className="mono c-mint tnum"
                style={{ fontSize: 11 }}
                title="gap score — est. clicks left on the table"
              >
                {Math.round(o.gap_score || 0)}
              </span>
              <span className="svc__metric c-dim">{seoAgo(o.detected_at)}</span>
            </div>
          ))
        )}
      </div>
      {refreshes.length > 0 && (
        <div
          style={{
            borderTop: '1px solid var(--gl-hairline)',
            padding: '8px 12px',
          }}
        >
          <div className="kpi__label" style={{ marginBottom: 6 }}>
            Recent refreshes — baseline → outcome
          </div>
          {refreshes.slice(0, 4).map((r) => {
            const up = r.delta != null && r.delta > 0;
            const down = r.delta != null && r.delta < 0;
            return (
              <div
                key={r.id}
                className="mono"
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: 8,
                  fontSize: 10,
                  padding: '2px 0',
                  color: 'var(--gl-text-muted)',
                }}
              >
                <span
                  className="truncate"
                  style={{ maxWidth: '60%' }}
                  title={r.target_query || r.slug}
                >
                  {r.target_query || r.slug}
                </span>
                <span className={up ? 'c-mint' : down ? 'c-amber' : 'c-dim'}>
                  {num(r.baseline_position)} → {num(r.outcome_position)}
                  {r.delta != null
                    ? ` (${up ? '▲' : down ? '▼' : '–'}${Math.abs(r.delta).toFixed(1)})`
                    : ''}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </Panel>
  );
}

/* ─── QA Rails ──────────────────────────────────────────────── */
function QAPanel({ qa, onOpen }) {
  // Live passes null: the console reads neither qa_gates nor per-pass results.
  // The rail list this used to print in live mode was the seed's hand copy
  // (13 rails, 2 "hard") and its drawer showed the seed's pass rates.
  if (!qa) {
    return (
      <Panel icon="check" title="QA RAILS · MULTI-MODEL REVIEW" flush>
        <NoSource>
          The console has no read for the rail list, which rails gate, or pass
          rates. See the{' '}
          <a
            href={window.PX.api.grafanaBase() + '/d/qa-rails'}
            target="_blank"
            rel="noopener noreferrer"
          >
            Grafana QA Rails board
          </a>{' '}
          (from <span className="c-cyan">audit_log · qa_pass_completed</span>)
          or run <span className="c-cyan">poindexter qa-gates list</span>. The
          score trend is in History below.
        </NoSource>
      </Panel>
    );
  }
  const live = window.PX.api.isLive();
  const rails = qa.rails || [];
  const hardCount = rails.filter((r) => r.gate === 'hard').length;
  const maxReason = Math.max(...qa.reasons.map((r) => r[1]));
  return (
    <Panel
      icon="check"
      title="QA RAILS · MULTI-MODEL REVIEW"
      meta={
        live
          ? `${rails.length} RAILS · ${hardCount} HARD`
          : `PASS ${qa.passRate}% · REJECT ${qa.rejectionRate}%`
      }
      flush
      action="Quality detail"
      onAction={onOpen}
    >
      {/* Rails — real config (modules/content/atoms/qa_*.py → qa.aggregate). */}
      <div
        style={{ padding: 12, borderBottom: '1px solid var(--gl-hairline)' }}
      >
        <div className="kpi__label" style={{ marginBottom: 8 }}>
          Rails · {rails.length} → qa.aggregate
        </div>
        {rails.map((r) => (
          <div
            key={r.rail}
            className="svc"
            style={{
              gridTemplateColumns: '1fr auto',
              padding: '4px 0',
              cursor: 'default',
            }}
          >
            <span
              className="mono"
              style={{ fontSize: 10.5, color: 'var(--gl-text-muted)' }}
            >
              {r.rail}
            </span>
            <span
              className="mono tnum"
              style={{
                fontSize: 9,
                padding: '1px 5px',
                borderRadius: 3,
                border: '1px solid var(--gl-hairline-strong)',
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                color:
                  r.gate === 'hard' ? 'var(--gl-red)' : 'var(--gl-text-dim)',
              }}
            >
              {r.gate}
            </span>
          </div>
        ))}
      </div>

      {live && (
        <div style={{ padding: 12 }}>
          <div className="empty" style={{ padding: '18px 8px', fontSize: 11 }}>
            Per-pass QA metrics (pass-rate, rejection reasons, by-model) come
            from <span className="c-cyan">audit_log · qa_pass_completed</span> —
            see the QA Rails Grafana board. A console read is pending.
          </div>
        </div>
      )}

      {!live && (
        <>
          <div
            style={{
              padding: 12,
              borderBottom: '1px solid var(--gl-hairline)',
            }}
          >
            <div className="kpi__label" style={{ marginBottom: 8 }}>
              Rejection reasons · 7d
            </div>
            {qa.reasons.map(([name, n]) => (
              <div key={name} style={{ marginBottom: 7 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 2,
                  }}
                >
                  <span className="c-muted">{name}</span>
                  <span className="c-text tnum">{n}</span>
                </div>
                <Meter value={n} max={maxReason} color="amber" />
              </div>
            ))}
          </div>
          <div
            style={{
              padding: '10px 12px',
              borderBottom: '1px solid var(--gl-hairline)',
            }}
          >
            <div className="kpi__label" style={{ marginBottom: 8 }}>
              ⚠ Hallucination guardrails · rate/5m
            </div>
            {qa.hallucination.map((h) => (
              <div
                key={h.rule}
                className="svc"
                style={{
                  gridTemplateColumns: '1fr auto',
                  padding: '5px 0',
                  cursor: 'default',
                }}
              >
                <span
                  className="mono"
                  style={{ fontSize: 10.5, color: 'var(--gl-text-muted)' }}
                >
                  {h.rule}
                </span>
                <span
                  className={`mono c-${h.tone} tnum`}
                  style={{ fontSize: 11 }}
                >
                  {h.rate.toFixed(1)}
                </span>
              </div>
            ))}
          </div>
          <div style={{ padding: '10px 12px' }}>
            <div className="kpi__label" style={{ marginBottom: 8 }}>
              Approval rate by writer model
            </div>
            {qa.byModel.map((m) => (
              <div key={m.model} style={{ marginBottom: 7 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 2,
                  }}
                >
                  <span className="c-muted">
                    {m.model}
                    <span className="c-dim"> · {m.tasks}</span>
                  </span>
                  <span className="c-text tnum">{m.appr}%</span>
                </div>
                <Meter
                  value={m.appr}
                  max={100}
                  color={m.appr >= 85 ? 'mint' : 'amber'}
                />
              </div>
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}

/* ─── Sub-tool launcher + voice ─────────────────────────────── */
function LauncherPanel({ tools, onVoice }) {
  return (
    <Panel icon="bolt" title="LAUNCH" meta="EXTERNAL TOOLS" flush>
      <button className="voice-cta" onClick={onVoice}>
        <span className="voice-cta__dot">
          <span />
        </span>
        <span className="voice-cta__txt">
          <b>Talk to Poindexter</b>
          <small>LiveKit voice · ask anything</small>
        </span>
        <Icon name="play" size={15} />
      </button>
      <div className="launch-grid">
        {tools.map((t) => (
          <a
            key={t.name}
            className="launch-tile"
            href={t.url || '#'}
            target="_blank"
            rel="noopener noreferrer"
          >
            <span
              className={`svc__led ${{ ok: 'led-ok', warn: 'led-warn', err: 'led-err' }[t.status] || 'led-off'}`}
            />
            <span className="launch-tile__name">{t.name}</span>
            <span className="launch-tile__sub">{t.sub}</span>
            <Icon name="link" size={12} className="launch-tile__arr" />
          </a>
        ))}
      </div>
    </Panel>
  );
}

/* ─── Topics triage (open discovery batches) ────────────────── */
// One open batch per niche; each holds the ranked candidates a discovery
// sweep produced. The operator Picks a winner (operator_rank #1), then
// Resolves (advance winner → content pipeline) or Rejects (discard the batch,
// free the niche for a fresh sweep). Resolve is disabled until something is
// ranked — the backend 400s an unranked resolve, so we gate it in the UI too.
const CAND_KIND_TAG = { external: 'cyan', internal: 'amber' };
function TopicsPanel({ topics, onPick, onResolve, onReject, fresh }) {
  // Canonical offset envelope (poindexter#745): the list lives under `.items`.
  const batches = (topics && topics.items) || [];
  return (
    <Panel
      icon="overview"
      title="TOPICS · DISCOVERY BATCHES"
      meta={`${batches.length} OPEN · AWAITING DECISION`}
      fresh={fresh}
      flush
    >
      {batches.length === 0 && (
        <div className="empty" style={{ padding: '20px 12px', fontSize: 11 }}>
          No open topic batches. Discovery sweeps queue candidates per niche;
          when one is pending you’ll rank + resolve it here.
        </div>
      )}
      {batches.map((b) => {
        const cands = b.candidates || [];
        const ranked = cands.some((c) => c.operator_rank === 1);
        return (
          <div
            key={b.batch_id}
            style={{ borderBottom: '1px solid var(--gl-hairline)' }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '9px 12px',
              }}
            >
              <span className="tag tag--cyan">{b.niche_slug || 'niche'}</span>
              <span className="mono c-dim" style={{ fontSize: 10, flex: 1 }}>
                {b.candidate_count} candidates ·{' '}
                {String(b.batch_id).slice(0, 8)}
              </span>
              <button
                className="mbtn mbtn--primary"
                disabled={!ranked}
                title={
                  ranked
                    ? 'Advance the rank-1 winner into the content pipeline'
                    : 'Pick a winner first'
                }
                onClick={() => onResolve(b)}
              >
                <Icon name="play" size={11} />
                Resolve
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                title="Discard this batch — frees the niche for a fresh sweep"
                onClick={() => onReject(b)}
              >
                <Icon name="kill" size={11} />
              </button>
            </div>
            <div>
              {cands.map((c) => {
                const isWinner = c.operator_rank === 1;
                return (
                  <div
                    key={c.id}
                    className="svc"
                    style={{
                      gridTemplateColumns: 'auto 1fr auto',
                      cursor: 'default',
                      padding: '5px 12px',
                      background: isWinner
                        ? 'var(--gl-mint-dim, rgba(80,220,160,0.06))'
                        : 'transparent',
                    }}
                  >
                    <span
                      className="mono tnum c-dim"
                      style={{ fontSize: 10, minWidth: 34 }}
                    >
                      {c.operator_rank
                        ? `#${c.operator_rank}`
                        : `sys${c.rank_in_batch}`}
                    </span>
                    <span
                      className="svc__name truncate"
                      style={{ fontSize: 11 }}
                      title={c.operator_edited_topic || c.title}
                    >
                      {c.operator_edited_topic || c.title}
                      <small>
                        <span className={`c-${CAND_KIND_TAG[c.kind] || 'dim'}`}>
                          {c.kind}
                        </span>{' '}
                        · eff {Number(c.effective_score).toFixed(1)}
                      </small>
                    </span>
                    <span
                      className="act-item__acts"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        className={`mbtn ${isWinner ? 'mbtn--primary' : 'mbtn--ghost'}`}
                        title="Make this the winner (operator rank #1)"
                        onClick={() => onPick(b, c)}
                      >
                        <Icon name="check" size={10} />
                        {isWinner ? 'Winner' : 'Pick'}
                      </button>
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </Panel>
  );
}

/* ─── Newsletter — subscriber count + campaign delivery summary ── */
// GET /api/newsletter/stats → {subscriber_count, unsubscribed_count,
//   last_30d:{sent,failed,total,delivery_rate,last_send_at}, recent_campaigns:[…]}
// Data from newsletter_subscribers + campaign_email_logs. Honest-empty in mock.
function NewsletterPanel({ newsletter, fresh }) {
  const PX = window.PX;
  const data = newsletter || {};
  const sub = data.subscriber_count || 0;
  const unsub = data.unsubscribed_count || 0;
  const d30 = data.last_30d || {};
  const campaigns = data.recent_campaigns || [];
  const deliveryRate =
    d30.delivery_rate != null ? `${d30.delivery_rate}%` : '—';
  const lastSend = d30.last_send_at
    ? new Date(d30.last_send_at).toLocaleDateString()
    : '—';

  return (
    <Panel
      icon="doc"
      title="NEWSLETTER"
      meta={`${sub} subscribers · last send ${lastSend}`}
      fresh={fresh}
      flush
    >
      <div
        style={{
          padding: 12,
          borderBottom: '1px solid var(--gl-hairline)',
          display: 'flex',
          gap: 24,
          alignItems: 'flex-end',
        }}
      >
        <div>
          <span className="kpi__value is-cyan" style={{ fontSize: 26 }}>
            {sub}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            active subscribers
          </div>
        </div>
        <div>
          <span className="kpi__value" style={{ fontSize: 26 }}>
            {d30.sent || 0}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            sent (30d)
          </div>
        </div>
        <div>
          <span
            className={`kpi__value ${(d30.failed || 0) > 0 ? 'is-red' : ''}`}
            style={{ fontSize: 26 }}
          >
            {d30.failed || 0}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            failed (30d)
          </div>
        </div>
        <div>
          <span className="kpi__value is-mint" style={{ fontSize: 26 }}>
            {deliveryRate}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            delivery rate
          </div>
        </div>
        <div>
          <span className="kpi__value c-dim" style={{ fontSize: 18 }}>
            {unsub}
          </span>
          <div className="mono c-dim" style={{ fontSize: 10 }}>
            unsubscribed
          </div>
        </div>
        {!PX.api.isLive() && (
          <span
            className="mono c-dim"
            style={{ fontSize: 10, marginLeft: 'auto' }}
          >
            live only · no mock data
          </span>
        )}
      </div>
      {campaigns.length === 0 ? (
        <div className="empty">
          <span className="glyph" aria-hidden="true">
            ◌
          </span>
          {PX.api.isLive()
            ? 'No campaigns sent yet'
            : 'Connect live to see campaigns'}
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table
            style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}
          >
            <thead>
              <tr style={{ borderBottom: '1px solid var(--gl-hairline)' }}>
                {['Date', 'Subject', 'Sent', 'Failed', 'Total', 'Rate'].map(
                  (h) => (
                    <th
                      key={h}
                      style={{
                        padding: '5px 10px',
                        textAlign: 'left',
                        fontFamily: 'var(--gl-font-mono)',
                        fontSize: 9,
                        letterSpacing: '.12em',
                        color: 'var(--gl-text-dim)',
                        fontWeight: 500,
                      }}
                    >
                      {h}
                    </th>
                  )
                )}
              </tr>
            </thead>
            <tbody>
              {campaigns.map((c, i) => {
                const rate =
                  c.total > 0
                    ? `${Math.round((c.sent / c.total) * 100)}%`
                    : '—';
                return (
                  <tr
                    key={i}
                    style={{ borderBottom: '1px solid var(--gl-hairline)' }}
                  >
                    <td
                      className="mono c-dim"
                      style={{ padding: '6px 10px', fontSize: 10 }}
                    >
                      {c.date}
                    </td>
                    <td
                      style={{
                        padding: '6px 10px',
                        maxWidth: 280,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={c.subject || ''}
                    >
                      {c.subject || '—'}
                    </td>
                    <td className="mono" style={{ padding: '6px 10px' }}>
                      {c.sent}
                    </td>
                    <td
                      className="mono"
                      style={{
                        padding: '6px 10px',
                        color: c.failed > 0 ? 'var(--gl-red)' : 'inherit',
                      }}
                    >
                      {c.failed}
                    </td>
                    <td className="mono c-dim" style={{ padding: '6px 10px' }}>
                      {c.total}
                    </td>
                    <td
                      className="mono"
                      style={{
                        padding: '6px 10px',
                        color:
                          c.failed > 0 ? 'var(--gl-amber)' : 'var(--gl-mint)',
                      }}
                    >
                      {rate}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

// ── Telemetry: Loki logs (native) ─────────────────────────────
function LogsPanel({ logs, onFilter, service, level, fresh }) {
  const lines = (logs && logs.lines) || [];
  // Loki returns the level label UPPERCASE (INFO/WARNING/ERROR); compare
  // case-insensitively so error lines colour red and warnings amber (a bare
  // lv === 'error' silently fell through to c-dim on real data).
  const tone = (lv) => {
    const v = (lv || '').toLowerCase();
    return v === 'error'
      ? 'c-red'
      : v === 'warn' || v === 'warning'
        ? 'c-amber'
        : 'c-dim';
  };
  return (
    <div className="panel" id="sec-logs">
      <div className="panel__head">
        <span className="panel__title">
          <Icon name="audit" size={14} className="panel__ico" />
          LOGS
        </span>
        <span className="panel__spacer" style={{ flex: 1 }} />
        {!window.PXR.unloaded(fresh) && (
          <span className="panel__meta">{lines.length} lines · Loki</span>
        )}
        {fresh && (
          <Freshness lastUpdatedAt={fresh.lastUpdatedAt} stale={fresh.stale} />
        )}
      </div>
      <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
        <input
          className="tinput"
          placeholder="service (e.g. poindexter-worker)"
          defaultValue={service || ''}
          onKeyDown={(e) => {
            if (e.key === 'Enter') onFilter({ service: e.target.value });
          }}
        />
        {['', 'info', 'warn', 'error'].map((lv) => (
          <button
            key={lv || 'all'}
            className={`chip ${level === lv ? 'is-active' : ''}`}
            onClick={() => onFilter({ level: lv })}
          >
            {lv || 'all'}
          </button>
        ))}
      </div>
      {window.PXR.unloaded(fresh) ? (
        <NoData res={fresh} />
      ) : lines.length === 0 ? (
        <div className="empty">no log lines — adjust filters or check Loki</div>
      ) : (
        <div className="logfeed">
          {lines.map((l, i) => (
            <div className="logline" key={i}>
              <span className="c-dim tnum">{(l.ts || '').slice(11, 19)}</span>{' '}
              <span className="c-cyan">{l.service}</span>{' '}
              <span className={tone(l.level)}>
                {(l.level || '').toUpperCase()}
              </span>{' '}
              <span>{l.line}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Telemetry: Langfuse traces (native list, deeplink waterfall) ──
function TracesPanel({ traces, fresh }) {
  const rows = (traces && traces.traces) || [];
  return (
    <div className="panel" id="sec-traces">
      <div className="panel__head">
        <span className="panel__title">
          <Icon name="link" size={14} className="panel__ico" />
          LLM TRACES
        </span>
        <span className="panel__spacer" style={{ flex: 1 }} />
        {!window.PXR.unloaded(fresh) && (
          <span className="panel__meta">{rows.length} · Langfuse</span>
        )}
        {fresh && (
          <Freshness lastUpdatedAt={fresh.lastUpdatedAt} stale={fresh.stale} />
        )}
      </div>
      {window.PXR.unloaded(fresh) ? (
        <NoData res={fresh} />
      ) : rows.length === 0 ? (
        <div className="empty">
          no traces — set langfuse keys or widen the window
        </div>
      ) : (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
            // Cap the height so a full 50-trace window scrolls inside the card
            // instead of stretching the Telemetry tab. Matches .logfeed's 460px
            // so the two Telemetry list-cards (LOGS + LLM TRACES) are the same
            // height — the columns:3 masonry balancer packs them evenly instead
            // of leaving one column short. overflowX MUST be explicit: a lone
            // overflowY:auto makes overflowX compute to 'auto' too (CSS
            // visible→auto quirk) — the dual-axis scrollbar thrash the pulse
            // band hit (#2285); .logfeed clips x for the same reason.
            maxHeight: 460,
            overflowY: 'auto',
            overflowX: 'hidden',
          }}
        >
          {rows.map((t) => (
            <div
              className="traceRow"
              key={t.id}
              style={{ display: 'flex', gap: 10, alignItems: 'center' }}
            >
              <span
                style={{
                  flex: 1,
                  minWidth: 0,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {t.name} <span className="c-dim">· {t.model || '—'}</span>
              </span>
              <span className="c-dim tnum">
                {t.latency_ms != null ? Math.round(t.latency_ms) + 'ms' : '—'}
              </span>
              <span className="c-dim tnum">
                {t.qa_score != null ? 'Q' + Math.round(t.qa_score) : '—'}
              </span>
              <button
                className="mbtn"
                disabled={!t.web_url}
                onClick={() =>
                  t.web_url &&
                  window.open(t.web_url, '_blank', 'noopener,noreferrer')
                }
                title={
                  t.web_url ? 'Open waterfall in Langfuse' : 'No Langfuse URL'
                }
              >
                waterfall ↗
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

Object.assign(window, {
  RevenuePanel,
  MediaPanel,
  SchedulePanel,
  SeoPanel,
  QAPanel,
  LauncherPanel,
  TopicsPanel,
  SocialPanel,
  NewsletterPanel,
  LogsPanel,
  TracesPanel,
});
