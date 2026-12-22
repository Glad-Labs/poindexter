/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — UI primitives.
   Icons, gauges, sparklines, meters, toasts. Exposes to window.
   ────────────────────────────────────────────────────────────── */
const { useState, useEffect, useRef, useCallback } = React;

/* ─── Icon set (stroked line glyphs, currentColor) ──────────── */
const ICON_PATHS = {
  overview: 'M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z',
  pipeline: 'M4 7h6m4 0h6M4 12h16M4 17h6m4 0h6',
  brain:
    'M12 4a4 4 0 0 0-4 4 3 3 0 0 0-1 5 3 3 0 0 0 3 4 3 3 0 0 0 4 1 3 3 0 0 0 4-1 3 3 0 0 0 3-4 3 3 0 0 0-1-5 4 4 0 0 0-4-4 3 3 0 0 0-4 0zM12 8v9',
  gpu: 'M5 5h14v14H5zM9 9h6v6H9zM5 2v3M19 2v3M5 19v3M19 19v3M2 9h3M2 14h3M19 9h3M19 14h3',
  audit: 'M4 5h16M4 10h16M4 15h10M4 20h7',
  cost: 'M12 2v20M16 6.5c0-1.9-1.8-3-4-3s-4 1-4 3 1.8 2.7 4 3.2 4 1.3 4 3.3-1.8 3-4 3-4-1.1-4-3',
  services: 'M4 4h16v5H4zM4 13h16v5H4zM7 6.5h.01M7 15.5h.01',
  check: 'M5 12l5 5L20 6',
  x: 'M6 6l12 12M18 6L6 18',
  retry: 'M3 12a9 9 0 1 0 3-6.7M3 4v4h4',
  kill: 'M9 3h6l1 3H8zM6 6h12l-1 14H7zM10 10v6M14 10v6',
  bell: 'M6 9a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6M10 21h4',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  close: 'M6 6l12 12M18 6L6 18',
  chevron: 'M9 6l6 6-6 6',
  alert: 'M12 3l9 16H3zM12 9v5M12 17h.01',
  settings:
    'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v3M12 19v3M5 5l2 2M17 17l2 2M2 12h3M19 12h3M5 19l2-2M17 7l2-2',
  play: 'M6 4l14 8-14 8z',
  link: 'M9 15l6-6M10 6l1-1a4 4 0 0 1 6 6l-1 1M14 18l-1 1a4 4 0 0 1-6-6l1-1',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
  refresh: 'M3 12a9 9 0 1 0 3-6.7M3 4v4h4',
  cpu: 'M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3',
  doc: 'M6 2h8l4 4v16H6zM14 2v4h4',
  pulse: 'M3 12h4l2-7 4 14 2-7h6',
  // Circle + hands. Used by the social schedule action; without it, Icon's
  // unknown-name fallback would quietly render the `overview` grid.
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3.5 2',
  // Frame + horizon + sun. Used by the approve drawer's Images action.
  image: 'M4 5h16v14H4zM4 15l4.5-4.5 3 3L16 9l4 4M8.5 8.5h.01',
};

function Icon({ name, size = 18, style, className = '' }) {
  const d = ICON_PATHS[name] || ICON_PATHS.overview;
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      style={style}
      className={className}
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  );
}

/* ─── Sparkline (filled area) ───────────────────────────────── */
function Sparkline({
  data,
  color = 'var(--gl-cyan)',
  height = 22,
  fill = true,
  strokeW = 1.4,
}) {
  const w = 100,
    h = height;
  const gid = useRef('sg' + Math.random().toString(36).slice(2, 8)).current;
  // Need ≥2 finite points to form a line/area. With 0 points the area string
  // becomes ` L${w},${h} L0,${h} Z` — a `d` with no leading M, which SVG
  // rejects ("Expected moveto path command"); with 1 point, i/(len-1) divides
  // by zero → NaN coords. Both happen on honest-empty series (e.g. a KPI with
  // no data yet, or every panel at once when the API briefly returns nothing).
  // Render an empty but valid svg box so the layout height still holds.
  const series = Array.isArray(data)
    ? data.filter((v) => Number.isFinite(v))
    : [];
  if (series.length < 2) {
    return (
      <svg
        viewBox={`0 0 ${w} ${h}`}
        preserveAspectRatio="none"
        width="100%"
        height={h}
        style={{ display: 'block' }}
      />
    );
  }
  const min = Math.min(...series),
    max = Math.max(...series);
  const range = max - min || 1;
  const pts = series.map((v, i) => {
    const x = (i / (series.length - 1)) * w;
    const y = h - ((v - min) / range) * (h - 3) - 1.5;
    return [x, y];
  });
  const line = pts
    .map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`)
    .join(' ');
  const area = `${line} L${w},${h} L0,${h} Z`;
  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      width="100%"
      height={h}
      style={{ display: 'block' }}
    >
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.28" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {fill && <path d={area} fill={`url(#${gid})`} />}
      <path
        d={line}
        fill="none"
        stroke={color}
        strokeWidth={strokeW}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

/* ─── Arc gauge (270° HUD dial, gap at bottom) ──────────────── */
function ArcGauge({
  value,
  max = 100,
  label,
  unit = '',
  color,
  warnAt = 0.75,
  dangerAt = 0.9,
}) {
  // A missing reading draws a dash and an empty dial; a reading with no known
  // ceiling draws the number and an empty dial. Neither becomes 0 (null / max
  // is 0 in JS), which would read as a measurement.
  const known = Number.isFinite(value);
  const pct =
    known && Number.isFinite(max) && max > 0
      ? Math.max(0, Math.min(1, value / max))
      : 0;
  const auto =
    pct >= dangerAt
      ? 'var(--gl-red)'
      : pct >= warnAt
        ? 'var(--gl-amber)'
        : 'var(--gl-cyan)';
  const stroke = color || auto;
  // Fixed 100×88 viewBox so the dial always fits its box (no clipping).
  const cx = 50,
    cy = 46,
    r = 37,
    sw = 7;
  // Screen angles (0°=3 o'clock, +y down). Gap is the bottom 90°.
  const START = 135,
    SWEEP = 270;
  const pol = (deg) => {
    const a = (deg * Math.PI) / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };
  const arcPath = (from, to) => {
    const [x1, y1] = pol(from),
      [x2, y2] = pol(to);
    const large = to - from > 180 ? 1 : 0;
    return `M${x1.toFixed(2)} ${y1.toFixed(2)} A${r} ${r} 0 ${large} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
  };
  return (
    <div className="gauge">
      <svg
        viewBox="0 0 100 88"
        style={{
          width: '100%',
          maxWidth: 112,
          height: 'auto',
          display: 'block',
        }}
      >
        <path
          d={arcPath(START, START + SWEEP)}
          fill="none"
          stroke="var(--gl-hairline-strong)"
          strokeWidth={sw}
          strokeLinecap="round"
        />
        {pct > 0 && (
          <path
            d={arcPath(START, START + SWEEP * pct)}
            fill="none"
            stroke={stroke}
            strokeWidth={sw}
            strokeLinecap="round"
            style={{ transition: 'stroke .3s' }}
          />
        )}
        <text
          x="50"
          y="52"
          textAnchor="middle"
          fontFamily="var(--gl-font-display)"
          fontWeight="700"
          fontSize="22"
          fill="var(--gl-text)"
          style={{ fontVariantNumeric: 'tabular-nums' }}
        >
          {known ? value : '—'}
          {known && unit && (
            <tspan fontSize="11" fill="var(--gl-text-muted)">
              {unit}
            </tspan>
          )}
        </text>
      </svg>
      <div className="gauge__label">{label}</div>
    </div>
  );
}

/* ─── Mini bar chart ────────────────────────────────────────── */
function MiniBars({ data: raw, color = 'amber', labels, height = 90 }) {
  const data = Array.isArray(raw) ? raw : [];
  // Math.max() of nothing is -Infinity, which made every bar height NaN%.
  const max = (data.length ? Math.max(...data) : 0) || 1;
  return (
    <div>
      <div className="barchart" style={{ height }}>
        {data.map((v, i) => (
          <div
            key={i}
            className={`barchart__bar ${color === 'amber' ? 'amber' : ''}`}
            style={{ height: `${(v / max) * 100}%` }}
            title={String(v)}
          />
        ))}
      </div>
      {labels && (
        <div className="barchart-axis">
          <span>{labels[0]}</span>
          <span>{labels[1]}</span>
        </div>
      )}
    </div>
  );
}

/* ─── Meter bar ─────────────────────────────────────────────── */
function Meter({ value, max = 100, color = '' }) {
  const raw = (value / max) * 100;
  // Unknown value or ceiling → an empty bar, not a NaN% width.
  const pct = Number.isFinite(raw) ? Math.max(0, Math.min(100, raw)) : 0;
  return (
    <div className="meter">
      <div className={`meter__fill ${color}`} style={{ width: pct + '%' }} />
    </div>
  );
}

/* ─── Status glyph (colorblind-safe: glyph carries signal) ──── */
const STATUS_GLYPH = { ok: '✓', warn: '⚠', err: '✕', run: '◐', off: '○' };
function StatusText({ kind = 'ok', children }) {
  const cls =
    {
      ok: 'c-mint',
      warn: 'c-amber',
      err: 'c-red',
      run: 'c-cyan',
      off: 'c-dim',
    }[kind] || 'c-muted';
  return (
    <span className={`mono ${cls}`} style={{ fontSize: 11 }}>
      <span aria-hidden="true">{STATUS_GLYPH[kind]}</span> {children}
    </span>
  );
}

/* ─── Toast system ──────────────────────────────────────────── */
function useToasts() {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((msg, tone = 'cyan', glyph = '✓') => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, msg, tone, glyph }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3400);
  }, []);
  const node = (
    <div className="toasts">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast--${t.tone}`}>
          <span className="glyph" aria-hidden="true">
            {t.glyph}
          </span>
          <span>{t.msg}</span>
        </div>
      ))}
    </div>
  );
  return [node, push];
}

/* ─── Panel wrapper ─────────────────────────────────────────── */
/* `fresh` is a polled resource and draws the freshness badge. `load` is the
   same shape for panels fed by a hand-rolled effect (no badge). While either
   has never loaded in live mode the panel has nothing true to show, so the
   body is the no-data notice and the meta + action are dropped: a header
   reading "0 CONTAINERS · 0 DOWN" or a Detail button onto an empty record
   would be the same false claim in a smaller font. */
function Panel({
  icon,
  title,
  meta,
  action,
  onAction,
  accent,
  flush,
  fresh,
  load,
  children,
  style,
}) {
  const pending = [fresh, load].find((r) => window.PXR.unloaded(r));
  if (pending) {
    return (
      <section
        className={`panel ${accent === 'amber' ? 'panel--amber' : ''}`}
        style={style}
      >
        <header className="panel__head">
          <span className="panel__title">
            {icon && <Icon name={icon} size={14} className="panel__ico" />}
            {title}
          </span>
          <span className="panel__spacer" />
        </header>
        <div className="panel__body panel__body--flush">
          <NoData res={pending} />
        </div>
      </section>
    );
  }
  return (
    <section
      className={`panel ${accent === 'amber' ? 'panel--amber' : ''}`}
      style={style}
    >
      <header className="panel__head">
        <span className="panel__title">
          {icon && <Icon name={icon} size={14} className="panel__ico" />}
          {title}
        </span>
        <span className="panel__spacer" />
        {meta && <span className="panel__meta">{meta}</span>}
        {/* Per-panel freshness (migrated live panels pass their resource here). */}
        {fresh && (
          <Freshness lastUpdatedAt={fresh.lastUpdatedAt} stale={fresh.stale} />
        )}
        {action && (
          <button className="head-act" onClick={onAction}>
            {action}
            <Icon name="chevron" size={11} />
          </button>
        )}
      </header>
      <div className={`panel__body ${flush ? 'panel__body--flush' : ''}`}>
        {children}
      </div>
    </section>
  );
}

/* ─── Relative-age label ('just now' | '8s' | '3m' | '2h') ──── */
function agoLabel(ms) {
  if (ms == null) return '—';
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 5) return 'just now';
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  return `${Math.floor(s / 3600)}h`;
}

/* ─── Per-panel freshness badge (colorblind-safe: text+icon+opacity) ─── */
function Freshness({ lastUpdatedAt, stale }) {
  const [, tick] = useState(0);
  // Re-render every 5s so the age label counts up even without new data.
  useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 5000);
    return () => clearInterval(t);
  }, []);
  return (
    <span className={`freshness ${stale ? 'freshness--stale' : ''}`}>
      {stale && <Icon name="alert" size={10} />}
      {stale ? 'stale ' : 'updated '}
      {agoLabel(lastUpdatedAt)}
    </span>
  );
}

/* ─── "No live data" notice ─────────────────────────────────── */
/* The body of anything whose live read has never loaded. It never shows a
   number, and its wording comes from PXR.noDataText so every panel names the
   same cause (not signed in / credentials rejected / this read failed /
   still loading). `res` is the resource or load record; `label` overrides
   the detail line for a surface with no read at all. */
function NoData({ res, label, compact }) {
  const t = window.PXR.noDataText(res);
  return (
    <div
      className="empty empty--nodata"
      style={compact ? { padding: '10px 12px', textAlign: 'left' } : undefined}
    >
      {!compact && (
        <span className="glyph" aria-hidden="true">
          —
        </span>
      )}
      <div className="empty__title">{t.title}</div>
      <div>{label || t.detail}</div>
    </div>
  );
}

/* A surface the console has NO read for yet (as opposed to one whose read
   has not loaded). Says where the real numbers are instead of drawing any. */
function NoSource({ children }) {
  return (
    <div className="empty empty--nodata">
      <span className="glyph" aria-hidden="true">
        —
      </span>
      <div className="empty__title">NO LIVE SOURCE YET</div>
      <div>{children}</div>
    </div>
  );
}

/* '—' for a value the stack has not reported; otherwise fmt(value). */
function dash(v, fmt) {
  if (v == null || (typeof v === 'number' && !Number.isFinite(v))) return '—';
  return fmt ? fmt(v) : v;
}

/* ─── Sign-in banner (fixed, unmissable) ────────────────────── */
/* Live, but this browser cannot make an authed call: no OAuth client saved
   (a fresh profile, a new device, a rebuilt PC) or POST /token refused it.
   The state is known synchronously (PX.api.authState), so this is up on the
   FIRST paint. /api/health is public, so the connection banner below stays
   quiet in exactly this case, and before this existed the only cue was a
   small "stale" chip on panels full of demo data (2026-12-22). */
function AuthBanner({ onOpenSettings }) {
  const api = window.PX.api;
  const [auth, setAuth] = useState(api.authState());
  useEffect(() => api.onAuthChange(setAuth), []);
  if (!api.isLive()) return null;
  if (auth.status !== 'missing' && auth.status !== 'rejected') return null;
  return (
    <div className="connbanner connbanner--auth" role="alert">
      <Icon name="alert" size={13} />
      <span>
        {auth.status === 'missing'
          ? 'NOT SIGNED IN — no OAuth client is saved in this browser, so the console cannot read your stack. Nothing below is live until you add one.'
          : 'SIGN-IN REJECTED — the worker refused the saved OAuth client, so the console cannot read your stack.'}
        {auth.status === 'rejected' && auth.detail ? ` (${auth.detail})` : ''}
      </span>
      <button className="connbanner__btn" onClick={onOpenSettings}>
        Open App Settings → Connection
      </button>
    </div>
  );
}

/* ─── Mock-mode banner (fixed, unmissable) ──────────────────── */
/* Rendered whenever PX.api is in mock mode. Mock is now reachable ONLY via
   the window.PX_API_LIVE=false dev/demo page seam (browsers always boot
   live), and this banner is the contract that fake data can never pass as a
   working stack again — a phone spent a session on the silently ticking mock
   simulation before this existed (2026-08-20, feedback_no_dummy_data). */
function MockModeBanner() {
  if (window.PX.api.isLive()) return null;
  return (
    <div
      className="connbanner"
      role="alert"
      style={{ background: '#7c2d12', color: '#fff' }}
    >
      <Icon name="alert" size={13} />
      <span>
        MOCK DATA — this console is NOT connected to your stack. Every number on
        this page is fabricated (dev/demo seam: window.PX_API_LIVE=false).
      </span>
    </div>
  );
}

/* ─── Global connection banner (fixed, non-blocking) ────────── */
function ConnectionBanner() {
  const [st, setSt] = useState(window.PXR.ConnectionState.getState());
  useEffect(() => window.PXR.ConnectionState.subscribe(setSt), []);
  const [, tick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 5000);
    return () => clearInterval(t);
  }, []);
  if (!window.PXR.isDisconnected(st)) return null;
  return (
    <div className="connbanner" role="status">
      <Icon name="alert" size={13} />
      <span>
        Backend unreachable — reconnecting… (last seen {agoLabel(st.lastSeenAt)}
        )
      </span>
    </div>
  );
}

Object.assign(window, {
  Icon,
  Sparkline,
  ArcGauge,
  MiniBars,
  Meter,
  StatusText,
  StatusGlyph: STATUS_GLYPH,
  useToasts,
  Panel,
  agoLabel,
  Freshness,
  NoData,
  NoSource,
  dash,
  ConnectionBanner,
  MockModeBanner,
  AuthBanner,
});
