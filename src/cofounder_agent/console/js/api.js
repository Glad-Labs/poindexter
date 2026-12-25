/* ══════════════════════════════════════════════════════════════
   Poindexter Operator Console — API ADAPTER (PX.api)
   ──────────────────────────────────────────────────────────────
   This is the ONE place that talks to your stack. Today every method
   returns the mock data the console already uses, so nothing breaks.
   Flip it to live incrementally — endpoint by endpoint — without
   touching any UI code.

   ── How to go live ────────────────────────────────────────────
   1. SERVE THIS CONSOLE FROM THE WORKER (recommended): mount the
      static files behind FastAPI so the page origin == the API
      origin. Then BASE can stay '' (same-origin) and there is no
      CORS to configure. Otherwise add your console's origin to the
      worker's CORSMiddleware allow_origins and set BASE below.
   2. SET OAUTH CREDS: routes use verify_api_token, which now accepts ONLY
      an OAuth2 JWT (static Bearer was removed in #249). Provision a DEDICATED
      console client — `poindexter auth register-client --name
      poindexter-console --scopes "api:read api:write" --grant-type
      client_credentials` (prints the secret once) — and call
      PX.api.setClient('client_id','client_secret'). The adapter mints a
      short-lived JWT from POST /token and refreshes it automatically.
   3. FLIP THE SWITCH: PX.api.setLive(true)  (persists). Or set
      window.PX_API_LIVE = true before this script loads.
   4. GO ONE AT A TIME: each method below has a `live:` branch and a
      `mock:` branch. Implement/verify the live branch for one
      surface, leave the rest on mock, repeat. Search "TODO(live)".

   Endpoint map (VERIFIED against src/cofounder_agent/poindexter/routes/):
     token         POST /token   (grant_type=client_credentials → JWT)
     health        GET  /api/health
     settings      GET  /api/settings           · PUT /api/settings/{id}
     approvals     GET  /api/tasks/pending-approval
                   POST /api/tasks/{id}/{approve|reject|publish}  (approve != publish)
     draft images  POST /api/tasks/{id}/rebuild-images  (queue async all-image rebuild)
                   POST /api/tasks/{id}/regen-image     ({which, prompt} — one image, slow)
     tasks         GET  /api/tasks, /{id}        · PUT /api/tasks/{id}/status  (retry→pending)
                   DELETE /api/tasks/{id}  (cancel)
     events        GET  /api/pipeline/events
     memory        GET  /api/memory/stats, /api/memory/search
     brain         GET  /api/brain/stats  (decisions_24h/7d + knowledge_total + recent 10)
     posts         GET  /api/posts
     analytics     GET  /api/analytics/views
     budget        GET  /api/metrics/costs/budget  (spend vs cap; by-model NOT routed)
     findings      GET  /api/findings  (probe-routing triage, #461; read-only)
     media         GET  /api/media-approval/pending  · POST /{post_id}/{medium}/decide (Gate-2)
                   · GET /reject-reasons (the chips a media reject offers)
                   · GET /{post_id}/{medium}/preview (raw asset bytes, for the drawer player)
                   · GET /{post_id}/{video|video_short}/thumbnail (composed YouTube thumbnail, drawer)
     schedule      GET  /api/scheduling  · PATCH /api/scheduling/shift (reschedule)
     seo           GET  /api/seo  (SEO-refresh queue + outcomes, #1466; read-only)
     gates         GET  /api/gates/pending  (tasks paused at a graph gate, e.g.
                   seo_refresh_gate) · POST /pending/{task_id}/{approve|reject}
                   (approve = 202: records approval + background checkpoint resume)
     social        GET  /api/social/drafts (filterable; per-post per-platform breakdown)
                   POST /api/social/drafts/{id}/{approve|reject}
     voice         GET  /api/settings (voice_agent_public_join_url; operator config)
     rebuild       POST /api/export/rebuild  (full static re-export + ISR revalidate)
     restart       POST /api/services/{container}/restart  (queue) · GET /api/services/restart/{id}  (poll, #909)
     health/svc    Prometheus GET /api/v1/query  (cAdvisor container_* :9091) + /api/health
     gpu           Prometheus GET /api/v1/query  (nvidia_gpu_* :9091)
   NOTE: /api/modules/probes is Module-v1 probe discovery — brain probes
   registered by installed modules, so count follows the module set (0 only
   when no installed module registers one) — NOT service health. Service
   health = cAdvisor container_last_seen (covers all ~39 containers; up{}
   only has the ~12 scrape targets) + /api/health.
   ══════════════════════════════════════════════════════════════ */
(function () {
  const LS = window.localStorage;
  const cfg = {
    // Same-origin when served from the worker. Else e.g. 'http://localhost:8002'
    base: LS.getItem('px_base') ?? '',
    // Prometheus is a different service/port; GPU + some rates come from here.
    // NOTE: the local stack runs Prometheus on :9091 (not the upstream default :9090).
    // Default to the CURRENT host (not a literal localhost) so the queries resolve
    // from the tailnet IP too — localhost would point at the viewer's own device.
    prometheus:
      LS.getItem('px_prom') ??
      `http://${(window.location && window.location.hostname) || 'localhost'}:9091`,
    // Grafana deeplink base — same host-relative default as prometheus. (No
    // embeds remain — the Telemetry charts are native; see console README §4.)
    grafana:
      LS.getItem('px_grafana') ??
      `http://${(window.location && window.location.hostname) || 'localhost'}:3000`,
    // OAuth2 client-credentials. Static Bearer was removed in #249 — every
    // request now rides a short-lived JWT minted from POST /token. Provision a
    // dedicated client with `poindexter auth register-client --name
    // poindexter-console` (it prints the secret once — paste it below).
    clientId: LS.getItem('px_client_id') ?? '',
    clientSecret: LS.getItem('px_client_secret') ?? '',
    scope: LS.getItem('px_scope') ?? '',
    // A REAL BROWSER ALWAYS BOOTS LIVE. Mock/fallback data is never an
    // acceptable render in front of an operator: it looks exactly like a
    // working stack while showing fabricated numbers (feedback_no_dummy_data).
    // Two incidents earned this: the 2026-07-23 fresh-profile trap (empty
    // localStorage silently defaulted to mock), and 2026-08-20 — a persisted
    // px_live='0' from one fat-fingered Settings toggle locked a phone into
    // the mock simulation indefinitely. localStorage px_live is now INERT at
    // boot (neither '0' nor '1' is read), and there is no path/origin
    // heuristic: file:// and static hosts boot live too, and their panels
    // error loudly instead of demoing. The ONLY mock entries left are
    // (a) window.PX_API_LIVE = false — a page-level dev/demo seam that must
    // be deliberately coded into the serving page and renders an unmissable
    // banner (app.jsx), and (b) a windowless vm harness (no location), which
    // cannot render to a human at all.
    live: (() => {
      if (window.PX_API_LIVE !== undefined && window.PX_API_LIVE !== null)
        return !!window.PX_API_LIVE;
      return !!window.location;
    })(),
    // DEV-ONLY: simulate real-world async on the MOCK branch so we can test
    // loading / error / empty states without a backend. Ignored when live.
    sim: LS.getItem('px_sim') ?? 'normal', // normal | slow | error | empty
  };

  // Client-side request ceiling. A hung backend rejects here instead of leaving
  // a panel's poll pending forever (the poll cadence is the retry).
  const HTTP_TIMEOUT_MS = 8000;

  // In-memory OAuth token cache (never persisted — short-lived JWT).
  let _tok = { value: '', exp: 0 };
  // De-dupes concurrent mints. Going LIVE mounts ~11 panel effects at once, each
  // calling http() -> getToken() against an empty cache; without coalescing,
  // every one would POST /token and trip the worker's rate limiter (429). The
  // first caller starts the mint and parks the promise here; the rest await it.
  // Cleared in finally(), so the next mint after success/expiry/failure is fresh.
  let _tokInflight = null;

  // ── Sign-in state ─────────────────────────────────────────
  // Whether this browser can make an authed call, known WITHOUT waiting for
  // one to fail:
  //   missing     no client_id / client_secret saved. True at boot on a fresh
  //               profile, a new device or a rebuilt PC, so the banner that
  //               reads this is up on first paint.
  //   unverified  credentials are saved but no mint has answered yet.
  //   ok          POST /token accepted them.
  //   rejected    POST /token refused them (400/401/403). A 429 or a 5xx says
  //               nothing about the credentials and leaves the state alone.
  // /api/health needs no auth, so without this a signed-out console reads as
  // "connected" while every panel has nothing to show.
  const hasCreds = () => !!(cfg.clientId && cfg.clientSecret);
  let _auth = { status: hasCreds() ? 'unverified' : 'missing', detail: '' };
  const _authSubs = new Set();
  function setAuth(status, detail) {
    const d = detail || '';
    if (_auth.status === status && _auth.detail === d) return;
    _auth = { status, detail: d };
    _authSubs.forEach((fn) => {
      try {
        fn(_auth);
      } catch (e) {
        // A broken subscriber must not break the request that reported.
        console.error('[PX.api] auth subscriber failed', e);
      }
    });
  }

  // Mint (or reuse) a client-credentials JWT. Refreshes ~60s before expiry.
  async function getToken() {
    const now = Date.now();
    if (_tok.value && now < _tok.exp - 60_000) return _tok.value;
    if (!hasCreds()) {
      setAuth('missing');
      throw new Error(
        'No OAuth client configured. Set client_id + client_secret in App Settings → Connection.'
      );
    }
    // A mint is already in flight — ride it instead of starting a second one.
    if (_tokInflight) return _tokInflight;
    _tokInflight = (async () => {
      const postToken = () => {
        const form = new URLSearchParams({
          grant_type: 'client_credentials',
          client_id: cfg.clientId,
          client_secret: cfg.clientSecret,
        });
        if (cfg.scope) form.set('scope', cfg.scope);
        return fetch((cfg.base || '') + '/token', {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: form.toString(),
        });
      };
      let res = await postToken();
      // Rate-limited (e.g. a burst the in-flight dedup can't cover — multiple
      // tabs, or a token-rotation storm). Back off briefly and retry ONCE
      // before surfacing it, so a transient 429 self-heals instead of leaving
      // a panel red-toasted until the next 5-min poll.
      if (res.status === 429) {
        await new Promise((r) => setTimeout(r, 400));
        res = await postToken();
      }
      if (!res.ok) {
        const raw = await res.text().catch(() => '');
        // OAuth errors are {error, error_description}; show the sentence,
        // not the JSON (this text lands in the sign-in banner).
        let detail = raw;
        try {
          const j = JSON.parse(raw);
          const d = j && (j.error_description || j.error || j.detail);
          if (d) detail = typeof d === 'string' ? d : JSON.stringify(d);
        } catch {
          // Not JSON — use the raw body text as-is.
        }
        const msg =
          `/token → ${res.status} ${res.statusText}${detail ? ' — ' + detail : ''}`.trim();
        if (res.status === 400 || res.status === 401 || res.status === 403)
          setAuth('rejected', msg);
        throw new Error(msg);
      }
      const j = await res.json();
      _tok = {
        value: j.access_token,
        exp: Date.now() + (Number(j.expires_in) || 3600) * 1000,
      };
      setAuth('ok');
      return _tok.value;
    })().finally(() => {
      _tokInflight = null;
    });
    return _tokInflight;
  }

  // Thin fetch wrapper with sane errors + OAuth. Used only by live branches.
  // Mints a JWT, and on a 401 clears the cache and retries once (token rotated
  // or expired early). `opts.timeoutMs` raises the abort ceiling for the few
  // routes that legally run long (regen-image renders on the GPU in-request —
  // the CLI gives it post_edit_regen_image_timeout_s = 300s; the default 8s
  // here would abort the fetch while the server kept rendering, so the swap
  // would land server-side with the console reporting a timeout).
  async function http(method, path, body, root, opts = {}) {
    const url = (root ?? cfg.base) + path;
    const timeoutMs = opts.timeoutMs || HTTP_TIMEOUT_MS;
    const doFetch = async () => {
      const tok = await getToken();
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeoutMs);
      try {
        return await fetch(url, {
          method,
          headers: {
            'Content-Type': 'application/json',
            Authorization: 'Bearer ' + tok,
          },
          signal: ctrl.signal,
          ...(body ? { body: JSON.stringify(body) } : {}),
        });
      } catch (e) {
        if (e && e.name === 'AbortError')
          throw new Error(`${method} ${path} → timed out after ${timeoutMs}ms`);
        throw e;
      } finally {
        clearTimeout(timer);
      }
    };
    let res = await doFetch();
    if (res.status === 401) {
      _tok = { value: '', exp: 0 };
      res = await doFetch();
    }
    if (!res.ok) {
      // Surface the response body's detail (FastAPI's HTTPException shape:
      // {detail: "..."}, or this app's own {error: "..."}) so a toast shows
      // the actual reason instead of a bare "409 Conflict". One read of the
      // body via text() — calling json() first and falling back to text()
      // on parse failure isn't safe, the stream can only be consumed once.
      const bodyText = await res.text().catch(() => '');
      let detail = bodyText;
      try {
        const body = JSON.parse(bodyText);
        // Three envelopes in the wild: FastAPI's {detail}, this app's
        // legacy {error}, and the #745 response contract's
        // {error_code, message, request_id} — read all three so a toast
        // shows the human message, never the raw JSON blob.
        const d = body && (body.detail ?? body.error ?? body.message);
        if (d != null) detail = typeof d === 'string' ? d : JSON.stringify(d);
      } catch {
        // Not JSON — use the raw body text as-is.
      }
      throw new Error(
        `${method} ${path} → ${res.status} ${res.statusText}${detail ? ' — ' + detail : ''}`
      );
    }
    return res.status === 204 ? null : res.json();
  }

  // Streamed POST for the Cofounder chat turn endpoint (poindexter#948).
  // Reads the NDJSON body incrementally and hands each decoded text chunk to
  // `onChunkText`. Deliberately NOT under HTTP_TIMEOUT_MS — a turn legally
  // runs up to console_chat_turn_timeout_s server-side; the ceiling here is a
  // generous outer bound so a dead socket still can't hang the composer
  // forever. Auth mirrors http(): mint, and on a 401 clear + retry once.
  const STREAM_TIMEOUT_MS = 300_000;
  async function httpStream(path, body, onChunkText, signal) {
    const url = cfg.base + path;
    const doFetch = async () => {
      const tok = await getToken();
      return fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer ' + tok,
        },
        body: JSON.stringify(body || {}),
        ...(signal ? { signal } : {}),
      });
    };
    let res = await doFetch();
    if (res.status === 401) {
      _tok = { value: '', exp: 0 };
      res = await doFetch();
    }
    if (!res.ok) {
      const bodyText = await res.text().catch(() => '');
      let detail = bodyText;
      try {
        const b = JSON.parse(bodyText);
        const d = b && (b.detail ?? b.error ?? b.message);
        if (d != null) detail = typeof d === 'string' ? d : JSON.stringify(d);
      } catch {
        // Not JSON — raw text as-is.
      }
      throw new Error(
        `POST ${path} → ${res.status} ${res.statusText}${detail ? ' — ' + detail : ''}`
      );
    }
    if (!res.body || !res.body.getReader)
      throw new Error(`POST ${path} → response is not streamable`);
    const reader = res.body.getReader();
    const dec =
      typeof TextDecoder !== 'undefined'
        ? new TextDecoder()
        : { decode: (b) => String(b) };
    const deadline = Date.now() + STREAM_TIMEOUT_MS;
    for (;;) {
      if (Date.now() > deadline) {
        try {
          reader.cancel();
        } catch (e) {
          /* already closed */
        }
        throw new Error(
          `POST ${path} → stream exceeded ${STREAM_TIMEOUT_MS}ms`
        );
      }
      const { value, done } = await reader.read();
      if (done) break;
      const text =
        typeof value === 'string' ? value : dec.decode(value, { stream: true });
      if (text) onChunkText(text);
    }
  }

  // Prometheus instant query → single scalar (best-effort).
  async function promScalar(promql) {
    try {
      const u =
        cfg.prometheus + '/api/v1/query?query=' + encodeURIComponent(promql);
      const j = await (await fetch(u)).json();
      const v = j?.data?.result?.[0]?.value?.[1];
      return v != null ? Number(v) : null;
    } catch {
      return null; // Prometheus unreachable → honest-empty, never throw.
    }
  }

  // Prometheus instant query → full vector: [{labels, value:Number}]. Used when
  // one query carries a value PER series (e.g. per-container liveness) and we
  // need to key the results by a label instead of taking result[0].
  async function promVector(promql) {
    try {
      const u =
        cfg.prometheus + '/api/v1/query?query=' + encodeURIComponent(promql);
      const j = await (await fetch(u)).json();
      return (j?.data?.result || []).map((r) => ({
        labels: r.metric || {},
        value: r.value ? Number(r.value[1]) : null,
      }));
    } catch {
      return []; // Prometheus unreachable → honest-empty, never throw.
    }
  }

  // Prometheus RANGE query → canonical series {series:[{label,points:[[tMs,v|null]]}]}.
  // The reusable history primitive (sub-projects C/D/E). Best-effort like its
  // instant-query siblings: Prometheus unreachable / non-200 / abort → {series:[]},
  // never throws. Own AbortController — a hung Prometheus can't hang a poll.
  async function promRange(promql, opts) {
    const o = opts || {};
    const end = Math.floor(Date.now() / 1000);
    const start = end - (o.rangeSeconds || 3600);
    const step = o.stepSeconds || 60;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), HTTP_TIMEOUT_MS);
    try {
      const u =
        cfg.prometheus +
        '/api/v1/query_range?query=' +
        encodeURIComponent(promql) +
        '&start=' +
        start +
        '&end=' +
        end +
        '&step=' +
        step;
      const res = await fetch(u, { signal: ctrl.signal });
      if (!res.ok) return { series: [] };
      const j = await res.json();
      const result = (j && j.data && j.data.result) || [];
      return {
        series: window.PX.ts.matrixToSeries(
          result,
          undefined,
          o.labelBy,
          o.labelPrefix
        ),
      };
    } catch {
      return { series: [] }; // unreachable / aborted → honest-empty, never throw.
    } finally {
      clearTimeout(timer);
    }
  }

  // Range key → {rangeSeconds, stepSeconds}: the bucket grid, derived ONCE
  // client-side (PX.ts) so the worker trend endpoints never re-derive it.
  function rangeOpts(range) {
    const rs = window.PX.ts.RANGES[range] || 3600;
    return { rangeSeconds: rs, stepSeconds: window.PX.ts.deriveStep(rs) };
  }
  // Rate/quantile window for rate()/…_bucket — never below 60s.
  function winFor(o) {
    return Math.max(o.stepSeconds, 60) + 's';
  }
  // promRange + force one human label on a single-series aggregate result.
  async function labelledRange(promql, opts, label) {
    const r = await promRange(promql, opts);
    return { series: r.series.map((s) => ({ ...s, label })) };
  }

  // ISO timestamp → compact relative age ('22m', '3h', '2d'). Used to render
  // server-side created_at columns the same way the mock's ago() helper does.
  function relAge(iso) {
    if (!iso) return '—';
    const secs = (Date.now() - new Date(iso).getTime()) / 1000;
    if (!isFinite(secs) || secs < 0) return '—';
    if (secs < 60) return Math.round(secs) + 's';
    if (secs < 3600) return Math.floor(secs / 60) + 'm';
    if (secs < 86400) return Math.floor(secs / 3600) + 'h';
    return Math.floor(secs / 86400) + 'd';
  }

  // HTML-escape an interpolated value. The audit feed renders each line's
  // `html` via dangerouslySetInnerHTML, so any value pulled from audit_log
  // details (reviewer feedback, topic titles, exception text — all
  // LLM/research-derived, NOT trusted markup) MUST pass through here before
  // being embedded. The surrounding <b>/<span class="c-*"> tags are ours.
  function escHtml(s) {
    return String(s == null ? '' : s).replace(
      /[&<>"']/g,
      (c) =>
        ({
          '&': '&amp;',
          '<': '&lt;',
          '>': '&gt;',
          '"': '&quot;',
          "'": '&#39;',
        })[c]
    );
  }

  // Map one /api/pipeline/events row (a flattened audit_log entry) onto the
  // console's feed-line shape {id, ts, tag:[tone,label], html}. Mirrors the
  // mobile pipeline dashboard's colour logic (approved→mint, rejected→red,
  // rewrite→amber) but as a single escaped line. `id` lets the live poll
  // dedup against what's already on the feed.
  function eventToFeedLine(ev) {
    const d = (ev && ev.details) || {};
    const type = (ev && ev.event_type) || 'event';
    const task =
      ev && ev.task_id ? escHtml(String(ev.task_id).slice(0, 8)) : '';
    const ts =
      ev && ev.timestamp
        ? new Date(ev.timestamp).toTimeString().slice(0, 8)
        : '';
    const tail = task ? ` · <b>#${task}</b>` : '';
    let tag, html;
    switch (type) {
      case 'qa_decision': {
        const ok = d.approved !== false;
        tag = [ok ? 'mint' : 'red', 'QA'];
        html = `<b>${escHtml(d.reviewer || 'reviewer')}</b> <span class="c-${ok ? 'mint' : 'red'}">${ok ? 'PASS' : 'FAIL'}</span> · score <b>${escHtml(d.score ?? '?')}</b>${tail}`;
        break;
      }
      case 'qa_aggregate': {
        const ok = d.approved !== false;
        tag = [ok ? 'mint' : 'red', 'QA'];
        const failed =
          Array.isArray(d.failed_reviewers) && d.failed_reviewers.length
            ? ` · failed ${escHtml(d.failed_reviewers.join(', '))}`
            : '';
        html = `multi-model <span class="c-${ok ? 'mint' : 'red'}">${ok ? 'APPROVED' : 'REJECTED'}</span> · <b>${escHtml(d.final_score ?? '?')}</b>/100${failed}${tail}`;
        break;
      }
      case 'qa_passed':
        tag = ['mint', 'QA'];
        html = `<span class="c-mint">passed</span>${tail}`;
        break;
      case 'qa_failed':
        tag = ['red', 'QA'];
        html = `<span class="c-red">failed</span>${tail}`;
        break;
      case 'rewrite_decision':
      case 'qa_rewrite_triggered': {
        tag = ['amber', 'REWRITE'];
        const att =
          d.attempt != null
            ? `attempt <b>${escHtml(d.attempt)}</b>${d.max_attempts ? '/' + escHtml(d.max_attempts) : ''}`
            : 'triggered';
        const iss =
          d.issue_count != null ? ` · ${escHtml(d.issue_count)} issues` : '';
        html = `rewrite ${att}${iss}${tail}`;
        break;
      }
      case 'task_started':
      case 'task_created': {
        tag = ['cyan', 'TASK'];
        const topic = d.topic || d.title;
        const t = topic ? ` · “${escHtml(topic)}”` : '';
        html = `task <span class="c-cyan">${type === 'task_created' ? 'created' : 'started'}</span>${tail}${t}`;
        break;
      }
      case 'pipeline_complete':
      case 'generation_complete':
        tag = ['mint', 'PIPELINE'];
        html = `<span class="c-mint">${type === 'pipeline_complete' ? 'pipeline complete' : 'generation complete'}</span>${tail}`;
        break;
      // ── Modern graph_def pipeline types (post atom-cutover #355) —
      // shapes documented per-emitter; qa_pass_completed is the one
      // schema-validated type (services/audit_event_schemas.py). Keep in
      // sync with the /pipeline HTML dashboard's renderEvent branches.
      case 'qa_pass_completed': {
        const ok = d.approved !== false;
        tag = [ok ? 'mint' : 'red', 'QA'];
        const score = d.final_score != null ? Math.round(d.final_score) : '?';
        const n =
          Array.isArray(d.reviews) && d.reviews.length
            ? d.reviews.length
            : d.reviewer_count;
        const rescued = d.rescued
          ? ' · <span class="c-amber">rescued</span>'
          : '';
        html = `QA <span class="c-${ok ? 'mint' : 'red'}">${ok ? 'APPROVED' : 'REJECTED'}</span> · <b>${escHtml(score)}</b>/100${n ? ` · ${escHtml(n)} reviewers` : ''}${rescued}${tail}`;
        break;
      }
      case 'qa_rescue_scheduled': {
        tag = ['amber', 'REWRITE'];
        const att = `attempt <b>${escHtml(d.attempt ?? '?')}</b>${d.max_attempts ? '/' + escHtml(d.max_attempts) : ''}`;
        const veto =
          Array.isArray(d.vetoed_by) && d.vetoed_by.length
            ? ` · vetoed by ${escHtml(d.vetoed_by.join(', '))}`
            : '';
        html = `QA rescue ${att} · score <b>${escHtml(d.final_score ?? '?')}</b>${veto}${tail}`;
        break;
      }
      case 'qa_flagged_surfaced':
        tag = ['amber', 'QA'];
        html = `flagged for operator review · score <b>${escHtml(d.final_score ?? '?')}</b>${tail}`;
        break;
      case 'writer_self_review_pass': {
        const c = d.contradictions_found;
        tag = [d.revised ? 'amber' : 'cyan', 'WRITER'];
        html = `self-review <span class="c-${d.revised ? 'amber' : 'mint'}">${d.revised ? 'revised' : 'clean'}</span>${c ? ` · ${escHtml(c)} contradictions` : ''}${tail}`;
        break;
      }
      case 'ragas_score': {
        tag = ['cyan', 'QA'];
        const f = (v) => (typeof v === 'number' ? v.toFixed(2) : '?');
        html = `ragas <b>${escHtml(f(d.score))}</b> · faith ${escHtml(f(d.faithfulness))} · relevancy ${escHtml(f(d.answer_relevancy))}${tail}`;
        break;
      }
      case 'image_style_picked':
        tag = ['cyan', 'IMAGE'];
        html = `style <b>“${escHtml(d.style || '?')}”</b>${tail}`;
        break;
      case 'image_ocr_gate_result': {
        const ok = d.passed !== false;
        tag = [ok ? 'mint' : 'amber', 'IMAGE'];
        html = `OCR gate <span class="c-${ok ? 'mint' : 'amber'}">${ok ? 'PASS' : 'FAIL'}</span>${d.attempts != null ? ` · ${escHtml(d.attempts)} attempt(s)` : ''}${tail}`;
        break;
      }
      case 'video_shot_rendered': {
        const ok = d.success !== false;
        tag = [ok ? 'mint' : 'red', 'VIDEO'];
        const shot =
          d.shot_idx != null ? `shot <b>${escHtml(d.shot_idx)}</b>` : 'shot';
        html = `${shot} ${ok ? `<span class="c-mint">${escHtml(d.qa_outcome || 'rendered')}</span>` : '<span class="c-red">failed</span>'}${d.source ? ` · ${escHtml(d.source)}` : ''}${tail}`;
        break;
      }
      case 'template_completed': {
        const ok = d.ok !== false;
        tag = [ok ? 'mint' : 'red', 'PIPELINE'];
        const nodes = Array.isArray(d.records)
          ? ` · ${d.records.length} nodes`
          : '';
        html = `template <span class="c-${ok ? 'mint' : 'red'}">${ok ? 'complete' : 'failed'}</span>${nodes}${tail}`;
        break;
      }
      case 'auto_publish_gate': {
        const fire = d.would_fire === true;
        tag = [fire ? 'mint' : 'cyan', 'PUBLISH'];
        html = `auto-publish <span class="c-${fire ? 'mint' : 'cyan'}">${fire ? 'fires' : 'holds'}</span>${d.gate_state ? ` · ${escHtml(d.gate_state)}` : ''}${d.dry_run ? ' · dry-run' : ''}${tail}`;
        break;
      }
      case 'approval_gate_paused':
        tag = ['amber', 'GATE'];
        html = `paused at <b>${escHtml(d.gate_name || 'gate')}</b> — needs you${tail}`;
        break;
      case 'approval_gate_approved':
        tag = ['mint', 'GATE'];
        html = `<b>${escHtml(d.gate_name || 'gate')}</b> <span class="c-mint">approved</span>${tail}`;
        break;
      default: {
        const sev = (ev && ev.severity) || 'info';
        const tone =
          sev === 'error' ? 'red' : sev === 'warning' ? 'amber' : 'cyan';
        tag = [tone, 'EVENT'];
        html = `${escHtml(type)}${tail}`;
      }
    }
    return { id: ev && ev.id, ts, tag, html };
  }

  const PX = window.PX || (window.PX = {});
  const mock = () => PX; // mock data already lives on window.PX

  // Simulated mock: honors cfg.sim so loading/error/empty states are testable.
  // `empty` is the value returned for the empty case (per-method shape).
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  async function simMock(value, emptyVal) {
    await wait(cfg.sim === 'slow' ? 1600 : 280);
    if (cfg.sim === 'error')
      throw new Error('Simulated API error (dev sim = error)');
    if (cfg.sim === 'empty') return emptyVal !== undefined ? emptyVal : value;
    return value;
  }

  // Choose live vs mock per call. mockFn may return a value or [value, emptyVal].
  const pick = (liveFn, mockFn) => {
    if (cfg.live) return liveFn();
    const m = mockFn();
    return Array.isArray(m) && m.length === 2 && m.__pair
      ? simMock(m[0], m[1])
      : simMock(m);
  };
  // wrap a [value, empty] pair so pick can tell it apart from a real array value
  const pair = (value, emptyVal) => {
    const a = [value, emptyVal];
    a.__pair = true;
    return a;
  };

  // ── settings shape adapter ────────────────────────────────
  // GET /api/settings returns SettingListResponse {total,page,per_page,pages,
  // items:[SettingResponse]} — NOT the {categories,settings} shape the panel
  // reads. Map a SettingResponse row → the console row shape. Secrets arrive
  // pre-masked '********' (is_encrypted / enc: ciphertext) and must never be
  // treated as a real value. data_type ∈ string|int|float|bool|json.
  function adaptSetting(it) {
    const secret = !!it.is_encrypted || it.value === '********';
    let type = 'text';
    if (secret) type = 'secret';
    else if (it.data_type === 'bool') type = 'bool';
    else if (it.data_type === 'int') type = 'int';
    else if (it.data_type === 'float') type = 'float';
    else if (it.data_type === 'json') type = 'textarea';
    return {
      id: it.id,
      key: it.key,
      value: it.value == null ? '' : String(it.value),
      category: it.category || 'general',
      description: it.description || '',
      type,
      is_secret: secret,
      readOnly: !!it.is_read_only,
    };
  }

  // Derive the category sidebar from the distinct categories actually present.
  // Reuse the curated labels + canonical order from PX_SETTINGS.categories
  // (mirror of services/settings_categories.py); Title-Case any unknown id and
  // sink it to the end.
  function deriveCategories(rows) {
    const canon = (window.PX_SETTINGS && window.PX_SETTINGS.categories) || [];
    const known = {};
    canon.forEach((c) => (known[c.id] = c.label));
    const order = canon.map((c) => c.id);
    const seen = {};
    const out = [];
    rows.forEach((r) => {
      if (seen[r.category]) return;
      seen[r.category] = 1;
      out.push({
        id: r.category,
        label:
          known[r.category] ||
          r.category
            .replace(/[_.]/g, ' ')
            .replace(/\b\w/g, (m) => m.toUpperCase()),
      });
    });
    // Canonical sidebar order; unknown ids (not in the taxonomy) sort last.
    out.sort((a, b) => {
      const ia = order.indexOf(a.id);
      const ib = order.indexOf(b.id);
      return (ia < 0 ? 1e9 : ia) - (ib < 0 ? 1e9 : ib);
    });
    return out;
  }

  // Page through GET /api/settings (per_page caps at 100) until all `total`
  // rows are loaded — the console needs the full ~685-key set, not page 1.
  // Page 1 is awaited to learn `total`; the rest fetch in parallel.
  async function loadAllSettings(category) {
    const PAGE = 100;
    const qs = (off) =>
      '/api/settings?limit=' +
      PAGE +
      '&offset=' +
      off +
      (category ? '&category=' + encodeURIComponent(category) : '');
    const first = await http('GET', qs(0));
    // COPY page 1's array — do not alias it. Accumulating into the response's
    // own array mutates the caller's payload, and if any later page resolves to
    // that same object the loop below pushes the array into ITSELF, doubling
    // per page (100 -> 200 -> 400 ...). That is not hypothetical: the contract
    // harness replays one fixture object for every call, so listSettings hit
    // 204,800 entries by page 11 and died on page 12 with "Maximum call stack
    // size exceeded" — console-unit had been red on main because of it.
    const items = [...((first && first.items) || [])];
    const total = (first && first.total) || items.length;
    const offsets = [];
    for (let off = PAGE; off < total && off < 5000; off += PAGE)
      offsets.push(off);
    const more = await Promise.all(offsets.map((off) => http('GET', qs(off))));
    // Append element-wise rather than `push(...page)`. Spreading passes every
    // element as a separate argument, so a large page blows the argument limit
    // with the same RangeError. This form is bounded by array length, not by
    // the call stack.
    for (const p of more) {
      const page = (p && p.items) || [];
      for (const row of page) items.push(row);
    }
    const settings = items.map(adaptSetting);
    return { settings, categories: deriveCategories(settings), total };
  }

  PX.api = {
    // ── config ──────────────────────────────────────────────
    config: cfg,
    // Prometheus instant-query helpers (reused by native hardware/DB panels).
    promScalar,
    promVector,
    promRange,
    isLive: () => cfg.live,
    setLive(on) {
      // Runtime-only flip for dev/test harnesses. Deliberately NOT persisted:
      // a stored px_live='0' once locked a phone into fake data indefinitely
      // (2026-08-20), which is why boot no longer reads the key either.
      cfg.live = !!on;
      return cfg.live;
    },
    setClient(id, secret) {
      cfg.clientId = id || '';
      cfg.clientSecret = secret || '';
      LS.setItem('px_client_id', cfg.clientId);
      // Same-origin local operator tool; the secret lives in this browser's
      // localStorage. Document the trade-off; rotate via `poindexter auth`.
      LS.setItem('px_client_secret', cfg.clientSecret);
      _tok = { value: '', exp: 0 };
      setAuth(hasCreds() ? 'unverified' : 'missing');
    },
    // Sign-in state (see setAuth above). Mock has nothing to sign in to.
    authState: () => (cfg.live ? _auth : { status: 'mock', detail: '' }),
    onAuthChange(fn) {
      _authSubs.add(fn);
      return () => _authSubs.delete(fn);
    },
    // Prove the saved credentials: drop the cached JWT and mint a fresh one.
    // Rejects with the /token error; authState() is updated either way.
    async verifyAuth() {
      if (!cfg.live) return true;
      _tok = { value: '', exp: 0 };
      await getToken();
      return true;
    },
    setScope(s) {
      cfg.scope = s || '';
      LS.setItem('px_scope', cfg.scope);
    },
    setBase(b) {
      cfg.base = b || '';
      LS.setItem('px_base', cfg.base);
    },
    setPrometheus(u) {
      cfg.prometheus = u || '';
      LS.setItem('px_prom', cfg.prometheus);
    },
    setSim(s) {
      cfg.sim = s || 'normal';
      LS.setItem('px_sim', cfg.sim);
    },
    getSim() {
      return cfg.sim;
    },

    // ── health check (heartbeat + Test connection) ──────────
    // Live: hits the worker, unauthenticated. Mock: resolves OK (or fails
    // under sim=error).
    async health() {
      if (!cfg.live) {
        await wait(cfg.sim === 'slow' ? 1200 : 350);
        if (cfg.sim === 'error')
          throw new Error('Simulated: worker unreachable');
        return {
          ok: true,
          mode: 'mock',
          detail: 'mock data (not connected to a worker)',
        };
      }
      const t0 = performance.now();
      // REACHABILITY only, so no token: /api/health is public. It used to go
      // through http(), which mints a JWT first, so a console with no (or
      // wrong) credentials failed its heartbeat and, three polls later, said
      // "Backend unreachable" about a worker that was answering fine. Whether
      // the credentials work is authState() / verifyAuth().
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), HTTP_TIMEOUT_MS);
      let res;
      try {
        res = await fetch((cfg.base || '') + '/api/health', {
          method: 'GET',
          signal: ctrl.signal,
        });
      } catch (e) {
        if (e && e.name === 'AbortError')
          throw new Error(
            `GET /api/health → timed out after ${HTTP_TIMEOUT_MS}ms`
          );
        throw e;
      } finally {
        clearTimeout(timer);
      }
      if (!res.ok)
        throw new Error(`GET /api/health → ${res.status} ${res.statusText}`);
      return {
        ok: true,
        mode: 'live',
        ms: Math.round(performance.now() - t0),
        base: cfg.base || '(same-origin)',
      };
    },

    // ── settings ────────────────────────────────────────────
    listSettings(category) {
      // Live: page through + adapt SettingListResponse → {settings,categories}.
      return pick(
        () => loadAllSettings(category),
        () =>
          pair(window.PX_SETTINGS, {
            categories: window.PX_SETTINGS.categories,
            settings: [],
          })
      );
    },
    // PUT /api/settings/{key} — the path segment is the setting KEY. The numeric
    // row id is unreliable (often just a pagination index server-side), so saves
    // MUST key off `key`. Body = SettingUpdate { value }.
    updateSetting(key, value) {
      return pick(
        () =>
          http('PUT', `/api/settings/${encodeURIComponent(key)}`, {
            value: String(value),
          }),
        () => ({ key, value, ok: true }) // mock: pretend it persisted
      );
    },

    // ── approvals (Action Inbox · approve kind) ─────────────
    // Real endpoints live under /api/tasks — there is NO /api/approvals.
    // pending-approval → {items:[…], total, limit, offset} (canonical envelope,
    // poindexter#745). approve / reject / publish are three distinct operator
    // gates: approve only STAGES (auto_publish defaults false), publish ships.
    // (See feedback_human_approval.)
    listApprovals() {
      return pick(
        () => http('GET', '/api/tasks/pending-approval?limit=50'),
        () => ({ items: mock().inbox.filter((i) => i.kind === 'approve') })
      );
    },
    approve(id, opts = {}) {
      // Stage only — never auto-publish from the approve action. `opts` also
      // carries `publish_at` for the drawer's Schedule action (approve + slot
      // in one call); the route 400s if that arrives alongside auto_publish,
      // so the hardcoded false above is load-bearing, not decorative.
      return pick(
        () =>
          http('POST', `/api/tasks/${id}/approve`, {
            approved: true,
            auto_publish: false,
            ...opts,
          }),
        // Offline mock mirrors the live contract: a scheduled approve echoes
        // back the committed slot as `scheduled_for` + a post_id, because the
        // console branches on exactly those to decide between the "Scheduled"
        // and "approved but NOT scheduled" toasts. Returning a bare {ok:true}
        // here would make mock mode permanently render the failure path.
        () =>
          opts.publish_at
            ? {
                ok: true,
                post_id: `mock-post-${id}`,
                post_slug: `mock-slug-${id}`,
                scheduled_for: opts.publish_at,
              }
            : { ok: true }
      );
    },
    // `opts.final` picks WHICH terminal state the reject lands in — the same
    // fork the CLI exposes as `poindexter tasks reject --retry|--final`:
    //   allow_revisions=true  → rejected_retry: the worker regenerates and the
    //                           task comes back to awaiting_approval.
    //   allow_revisions=false → rejected_final: closed out, never regenerated.
    // Default stays retry (the recoverable one) so no caller that omits opts
    // can silently kill a task; the drawer/deep-dive ask explicitly.
    reject(id, human_feedback = '', opts = {}) {
      // Body contract: RejectionRequest (routes/approval_routes.py) REQUIRES
      // {reason, feedback} — a missing key 400s (VALIDATION_ERROR). The
      // `human_feedback` field this used to send belongs to the APPROVE
      // route's schema, not reject.
      const final = !!opts.final;
      return pick(
        () =>
          http('POST', `/api/tasks/${id}/reject`, {
            reason: final ? 'operator_rejected_final' : 'operator_rejected',
            feedback: human_feedback || '',
            allow_revisions: !final,
          }),
        () => ({ ok: true })
      );
    },
    publishTask(id) {
      // Separate gate after approve. Ships the staged task.
      return pick(
        () => http('POST', `/api/tasks/${id}/publish`),
        () => ({ ok: true })
      );
    },

    // ── draft image surgery (approve drawer · Images action) ─
    // The "text is fine, an image is bad" path — both act on the
    // awaiting_approval draft WITHOUT touching the body, so neither is a
    // reject. (A reject regenerates everything, text included.)
    //
    // rebuildImages: queue the async image_rebuild pipeline — re-plans EVERY
    // image (featured + inline) from the article text and swaps them into the
    // draft. Returns immediately with the queued job's task_id; the draft
    // stays in the inbox and shows fresh images when the job lands. The
    // graph's gate atom fails the rebuild LOUD on stock-photo fallback unless
    // allowStock — a silent Pexels swap is how off-topic heroes ship.
    rebuildImages(id, opts = {}) {
      return pick(
        () =>
          http('POST', `/api/tasks/${id}/rebuild-images`, {
            allow_stock: !!opts.allowStock,
          }),
        () => ({
          ok: true,
          task_id: `mock-rebuild-${id}`,
          target_task_id: id,
          detail: 'mock: image rebuild queued',
        })
      );
    },
    // regenImage: regenerate ONE image (`which` = 'featured' | 'inline:N',
    // 1-based, numbered against the draft's <img> order) from an operator
    // prompt, then swap it in. Synchronous — the render happens in-request,
    // so this rides a 300s ceiling mirroring the CLI's
    // post_edit_regen_image_timeout_s instead of the default 8s.
    regenImage(id, which, prompt) {
      return pick(
        () =>
          http(
            'POST',
            `/api/tasks/${id}/regen-image`,
            { which, prompt },
            undefined,
            { timeoutMs: 300_000 }
          ),
        () => ({
          ok: true,
          field: which,
          new_url: null,
          detail: 'mock: regen is live-only',
        })
      );
    },

    // ── tasks (pipeline) ────────────────────────────────────
    listTasks(params = '') {
      return pick(
        () => http('GET', '/api/tasks' + params),
        () => mock().pipeline.tasks
      );
    },
    getTask(id) {
      return pick(
        () => http('GET', `/api/tasks/${id}`),
        () => mock().pipeline.tasks.find((t) => t.id === id)
      );
    },
    retryTask(id) {
      // No dedicated /retry route — reset to pending so the flow re-claims it
      // (also the moment to clear any poisoned LangGraph checkpoint).
      return pick(
        () => http('PUT', `/api/tasks/${id}/status`, { status: 'pending' }),
        () => ({ ok: true })
      );
    },
    killTask(id) {
      // Cancel == DELETE the task row (there is no POST /cancel).
      return pick(
        () => http('DELETE', `/api/tasks/${id}`),
        () => ({ ok: true })
      );
    },

    // ── topics triage (open discovery batches) ──────────────
    // GET /api/topics/proposals + POST /api/topics/{batch_id}/{rank|resolve|reject}.
    // {batch_id} is a topic BATCH id: resolve advances the operator-ranked
    // rank-1 candidate into the content pipeline; reject discards the batch and
    // frees the niche's one-open-batch slot. (See routes/topics_routes.py.)
    listTopicProposals() {
      return pick(
        () => http('GET', '/api/topics/proposals'),
        // Canonical offset envelope (poindexter#745): {items, total, limit, offset}.
        () => pair(mock().topics, { items: [], total: 0, limit: 0, offset: 0 })
      );
    },
    rankTopicBatch(batchId, orderedCandidateIds) {
      return pick(
        () =>
          http('POST', `/api/topics/${batchId}/rank`, {
            ordered_candidate_ids: orderedCandidateIds,
          }),
        () => ({ ok: true, ranked: orderedCandidateIds.length })
      );
    },
    resolveTopicBatch(batchId) {
      // Advances the rank-1 winner; 400s if the batch wasn't ranked first.
      return pick(
        () => http('POST', `/api/topics/${batchId}/resolve`),
        () => ({ ok: true, status: 'resolved' })
      );
    },
    rejectTopicBatch(batchId, reason = '') {
      return pick(
        () => http('POST', `/api/topics/${batchId}/reject`, { reason }),
        () => ({ ok: true, status: 'expired' })
      );
    },

    // ── findings (probe-routing triage, #461) ───────────────
    // GET /api/findings → {findings[], counts{emitted,pending}, by_kind[],
    // by_severity[], delivery_by_kind{}, watermark, hours}. READ-ONLY: the
    // brain's findings_alert_router delivers findings autonomously (watermark-
    // based), so there is no ack/route HTTP surface to wire — the panel is a
    // triage view, not a mutation surface.
    findings(params = '') {
      return pick(
        () => http('GET', '/api/findings' + params),
        () =>
          pair(mock().findings, {
            counts: { emitted: 0, pending: 0 },
            by_kind: [],
            by_severity: [],
            delivery_by_kind: {},
            findings: [],
            hours: 168,
            watermark: 0,
          })
      );
    },

    // ── telemetry: logs + traces + grafana base ─────────────
    // Loki log proxy (worker GET /api/logs). Mock → PX.logs; empty → no lines.
    logs(params = '') {
      return pick(
        () => http('GET', '/api/logs' + params),
        () => pair(mock().logs, { lines: [], stats: { count: 0, query: '' } })
      );
    },
    // Langfuse trace proxy (worker GET /api/traces). Mock → PX.traces.
    traces(params = '') {
      return pick(
        () => http('GET', '/api/traces' + params),
        () => pair(mock().traces, { traces: [], stats: { count: 0 } })
      );
    },
    // Grafana embed base (client-side, like prometheus). Read + set + persist.
    grafanaBase() {
      return cfg.grafana;
    },
    setGrafanaEmbed(u) {
      cfg.grafana = u || '';
      LS.setItem('px_grafana', cfg.grafana);
    },

    // ── task-trace (console board + per-task deep-dive) ─────
    // Three reads behind the worker's /api/trace/* (services/trace_read.py):
    //   /active  → {runs, recent}   the front-door board
    //   /summary → 24h health strip KPIs
    //   /{id}    → the full per-task deep-dive (spine·corpus·qa·cost·halt)
    // Deliberately mirrors findings()/traces(): the LIVE branch lets http()
    // THROW on transport failure so usePolledResource keeps the last-good board
    // and marks it STALE. Swallowing to an empty shape here would repaint the
    // board blank on every blip — indistinguishable from an idle system, which
    // is the one thing an operator must never be shown as fact. Honest-empty is
    // the MOCK branch's job (sim=empty), and the freshness chip's in live.
    traceActive() {
      return pick(
        () => http('GET', '/api/trace/active'),
        () => pair(mock().traceActive, { runs: [], recent: [] })
      );
    },
    traceSummary() {
      const empty = {
        window_hours: 24,
        tasks: 0,
        by_status: {},
        pass_rate: null,
        avg_quality: null,
        avg_cost_usd: null,
      };
      return pick(
        () => http('GET', '/api/trace/summary'),
        () => pair(mock().traceSummary, empty)
      );
    },
    // taskId → the assembled deep-dive; runId (optional) scopes to one run of
    // the request (default server-side: the latest content run). Both ids are
    // opaque → encodeURIComponent. Mock empty path is a fully honest-empty
    // deep-dive (no fabricated spine, no fabricated cost).
    traceDetail(taskId, runId) {
      const empty = {
        task_id: taskId || '',
        run_id: runId || null,
        runs: [],
        task: null,
        nodes: [],
        corpus: '',
        decisions: [],
        qa: [],
        cost_rollup: { by_model: [], total_usd: 0 },
        final: null,
        halt: null,
        langfuse: { session_id: taskId || '', run_id: runId || null },
      };
      return pick(
        () => {
          const q = runId ? '?run_id=' + encodeURIComponent(runId) : '';
          return http('GET', '/api/trace/' + encodeURIComponent(taskId) + q);
        },
        () => pair(mock().traceDetail, empty)
      );
    },

    // ── live event stream ───────────────────────────────────
    // Worker exposes GET /api/pipeline/events → {count, events[], server_time}.
    // On live we map each event onto the feed-line shape (newest-first; the
    // route orders timestamp DESC) so the audit feed shows REAL QA decisions /
    // rewrites / task lifecycle instead of the mock simulator's fabricated
    // lines. For a true live tail, swap to SSE/WebSocket if you add one;
    // polling works today. Mock keeps the seed (the simulator drives the feed
    // in mock mode, so this branch is only hit if something polls offline).
    pipelineEvents() {
      return pick(
        async () => {
          const r = await http(
            'GET',
            '/api/pipeline/events?limit=50&since_minutes=120'
          );
          const evs = (r && r.events) || [];
          return evs.map(eventToFeedLine);
        },
        () => mock().auditSeed
      );
    },

    // ── voice (operator config, NOT hardcoded) ──────────────
    // The tap-to-join URL is operator-specific tailnet infra, so it lives in
    // app_settings.voice_agent_public_join_url (empty on fresh installs / the
    // public mirror, set on the operator's stack). Hardcoding it would leak
    // operator infra AND trip the mirror redact filter. Returns '' when unset
    // so the caller renders an honest "voice not configured" state.
    voiceJoinUrl() {
      return pick(
        async () => {
          const r = await http(
            'GET',
            '/api/settings?search=voice_agent_public_join_url&limit=10'
          );
          const hit = ((r && r.items) || []).find(
            (s) => s.key === 'voice_agent_public_join_url'
          );
          return (hit && hit.value) || '';
        },
        () => '' // mock: no operator voice URL (honest-empty)
      );
    },

    // ── static-export rebuild ───────────────────────────────
    // POST /api/export/rebuild — full re-export of every static JSON to the
    // CDN + ISR revalidation. The operator "ship it" button.
    rebuildExport() {
      return pick(
        () => http('POST', '/api/export/rebuild'),
        () => ({ ok: true }) // mock: no-op
      );
    },

    // ── brain / memory ──────────────────────────────────────
    // GET /api/memory/stats → {total, embed_model, embed_dim, by_source_table[],
    // by_writer[]}. Map it onto the BrainPanel shape. This mapper owns ONLY the
    // embedding-corpus slice (totalEmbeddings / model / dim / bySource /
    // byWriter): the shared `brain` state has a second writer — brainActivity()
    // below owns decisions/decisions24h/… from /api/brain/stats — and app.jsx
    // spreads this result into that state, so any key emitted outside this
    // slice clobbers the other writer on every 60s resolve. (Stub decisions:[]
    // here predated /api/brain/stats and kept blanking the Brain panel's real
    // decisions; the live-mode wipe of the mock's daemon-internal fields now
    // happens once at state init in app.jsx.) Key set is contract-pinned in
    // contracts.manifest.js — extend both together, deliberately.
    memoryStats() {
      return pick(
        async () => {
          const s = await http('GET', '/api/memory/stats');
          const src = (s && s.by_source_table) || [];
          const wr = (s && s.by_writer) || [];
          return {
            totalEmbeddings: (s && s.total) || 0,
            model: (s && s.embed_model) || null, // unknown beats a guessed name
            dim: (s && s.embed_dim) || null,
            bySource: src.map((r) => [r.key, r.count]),
            byWriter: wr.map((r) => ({
              key: r.key,
              count: r.count,
              age: r.age_seconds,
              stale: !!r.stale,
            })),
          };
        },
        () => mock().brain
      );
    },

    // ── brain daemon activity (brain_routes.py) ──────────────
    // GET /api/brain/stats → { decisions_24h, decisions_7d, avg_confidence_7d,
    //   last_cycle_at, knowledge_total,
    //   recent_decisions: [{id, decision, outcome, confidence, created_at}] }
    // Reads brain_decisions + brain_knowledge — NOT brain_queue (dropped 2026-04-21).
    // Mock returns honest-empty (no fabricated decision rows).
    brainActivity() {
      const empty = {
        decisions_24h: null,
        decisions_7d: null,
        avg_confidence_7d: null,
        last_cycle_at: null,
        knowledge_total: null,
        recent_decisions: [],
      };
      return pick(
        () => http('GET', '/api/brain/stats'),
        () => pair(empty, empty)
      );
    },

    // GET /api/memory/search?q=&source_table=&limit= → {query, count, hits[]}.
    // Semantic recall over the pgvector corpus — also the "recall decision"
    // surface (scope source_table to memory/brain). Read-only. `opts` is an
    // already-encoded query-string tail (e.g. '&source_table=memory&limit=10').
    memorySearch(q, opts = '') {
      return pick(
        () =>
          http('GET', '/api/memory/search?q=' + encodeURIComponent(q) + opts),
        () => ({
          query: q,
          count: mock().brain.recent.length,
          hits: mock().brain.recent.map((r, i) => ({
            source_table: r.src,
            source_id: r.id,
            similarity: Number((0.82 - i * 0.06).toFixed(3)),
            writer: 'worker',
            text_preview: r.preview,
            metadata: {},
          })),
        })
      );
    },

    // ── media Gate-2 (podcast / video approval, #1343) ──────
    // GET /api/media-approval/pending → {items:[{post_id, medium, title, slug,
    // quality_score, created_at}], total, limit, offset} (canonical envelope,
    // poindexter#745). gate2Pending = total; oldestAge = how long the item that
    // has waited longest has waited.
    // Live-activity pulse for the NOW RUNNING band: running work + recent trail
    // + per-kind summary. Live → GET /api/activity; mock → PX.activity.
    activity() {
      return pick(
        async () => {
          const r = await http('GET', '/api/activity');
          return (
            r || { running: [], recent: [], summary: { running_by_kind: {} } }
          );
        },
        () => PX.activity
      );
    },
    mediaQueue() {
      return pick(
        async () => {
          const r = await http('GET', '/api/media-approval/pending');
          const rows = (r && r.items) || [];
          return {
            gate2Pending: r && r.total != null ? r.total : rows.length,
            oldestAge: rows.length
              ? relAge(rows.map((m) => m.created_at).sort()[0])
              : null,
            // subject_id is the id every media-approval route takes: the
            // post, or the task of a standalone video with no post
            // (poindexter#1140). It rides as post_id because the drawer and
            // mediaDecide already route by that field.
            queue: rows.map((m) => {
              const subject = m.subject_id || m.post_id;
              return {
                id: subject + ':' + m.medium,
                post_id: subject,
                standalone: !!m.standalone,
                medium: m.medium,
                title: m.title || m.slug || subject,
                slug: m.standalone ? 'standalone video' : m.slug,
                quality:
                  m.quality_score != null ? Math.round(m.quality_score) : null,
                dur: null,
                age: relAge(m.created_at),
                // A Short's reviewed YouTube package: the title exactly as it
                // uploads and its description's opening lines. Absent → the
                // Short uploads under its narration-derived title.
                youtube_title: m.youtube_title || null,
                youtube_description: m.youtube_description || null,
              };
            }),
          };
        },
        () => mock().media
      );
    },

    // POST /api/media-approval/{post_id}/{medium}/decide {approved, notes?, reason?}.
    // approved=true clears the post for dispatch; approved=false marks it
    // rejected so it regenerates. The Gate-2 mutation (write surface).
    // `reason` is a code from mediaRejectReasons() and only goes with a reject:
    // until 2026-10-18 no reject said why, so nothing could learn from them.
    mediaDecide(postId, medium, approved, notes = '', reason = '') {
      const body = { approved: !!approved, notes: notes || null };
      if (!approved && reason) body.reason = reason;
      return pick(
        () =>
          http(
            'POST',
            `/api/media-approval/${encodeURIComponent(postId)}/${encodeURIComponent(medium)}/decide`,
            body
          ),
        () => ({ ok: true, post_id: postId, medium, approved: !!approved })
      );
    },

    // GET /api/media-approval/reject-reasons → [{code, label}], the
    // media_reject_reasons setting. Mock mode returns the seeded list.
    mediaRejectReasons() {
      return pick(
        () =>
          http('GET', '/api/media-approval/reject-reasons').then(
            (r) => (r && r.reasons) || []
          ),
        () => [
          { code: 'voice', label: 'Voice or narration' },
          { code: 'visuals', label: 'Visuals' },
          { code: 'captions', label: 'Captions or on-screen text' },
          { code: 'hook', label: 'Weak opening' },
          { code: 'pacing', label: 'Too long or slow' },
          { code: 'facts', label: 'Wrong or made-up fact' },
          { code: 'title', label: 'Title or thumbnail' },
          { code: 'topic', label: 'Not worth a video' },
          { code: 'other', label: 'Other (say in the note)' },
        ]
      );
    },

    // GET /api/media-approval/{post_id}/{medium}/preview — the on-disk render,
    // streamed straight from the worker (the asset hasn't reached object
    // storage yet; Gate-2 is the gate that decides whether it's allowed to).
    // Bypasses http() (which always calls res.json()) — this needs the raw
    // bytes as a Blob so the drawer can play it via an inline <video>/<audio>
    // element. Same OAuth auth + 401-retry-once as http(), kept standalone
    // rather than refactored out of it (~30 call sites, JSON-only). Mock mode
    // has no real file to stream, so it rejects with a clear message instead
    // of fabricating one (feedback_no_dummy_data) — the caller shows that as
    // an "unavailable" state, not a fake player.
    async mediaPreviewBlob(postId, medium) {
      if (!cfg.live)
        throw new Error('Preview requires a live worker connection.');
      const path = `/api/media-approval/${encodeURIComponent(postId)}/${encodeURIComponent(medium)}/preview`;
      const doFetch = async () => {
        const tok = await getToken();
        return fetch((cfg.base || '') + path, {
          headers: { Authorization: 'Bearer ' + tok },
        });
      };
      let res = await doFetch();
      if (res.status === 401) {
        _tok = { value: '', exp: 0 };
        res = await doFetch();
      }
      if (!res.ok) {
        const detail = await res.text().catch(() => '');
        throw new Error(
          `GET ${path} → ${res.status} ${res.statusText}${detail ? ' — ' + detail : ''}`
        );
      }
      return res.blob();
    },

    // GET /api/media-approval/{post_id}/{medium}/thumbnail — the composed
    // YouTube thumbnail that uploads with the long video (medium 'video') or
    // the Short ('video_short', 9:16), reviewed beside it (it is public the
    // moment the video is). 404 = no thumbnail composed (an older render, or
    // the feature off) → null, not an error: the drawer then shows the video
    // exactly as before. Same OAuth + 401-retry as mediaPreviewBlob.
    async mediaThumbnailBlob(postId, medium = 'video') {
      if (!cfg.live) return null;
      const path = `/api/media-approval/${encodeURIComponent(postId)}/${encodeURIComponent(medium)}/thumbnail`;
      const doFetch = async () => {
        const tok = await getToken();
        return fetch((cfg.base || '') + path, {
          headers: { Authorization: 'Bearer ' + tok },
        });
      };
      let res = await doFetch();
      if (res.status === 401) {
        _tok = { value: '', exp: 0 };
        res = await doFetch();
      }
      if (res.status === 404) return null;
      if (!res.ok) {
        const detail = await res.text().catch(() => '');
        throw new Error(
          `GET ${path} → ${res.status} ${res.statusText}${detail ? ' — ' + detail : ''}`
        );
      }
      return res.blob();
    },

    // ── scheduled-publish queue (scheduling_routes.py, #1343) ──
    // GET /api/scheduling → {rows:[{post_id, slug, title, published_at, status}],
    // count}. Read; the panel derives depth / next-slot / past-due / upcoming-24h
    // from published_at (calculated, not stored — feedback_calculated_vs_generated).
    schedule() {
      return pick(
        async () => {
          const r = await http('GET', '/api/scheduling');
          const rows = (r && r.rows) || [];
          return { rows, count: r && r.count != null ? r.count : rows.length };
        },
        () => mock().schedule
      );
    },

    // app_settings.publish_spacing_hours — the same cadence the server-side
    // pacing rail uses (publish_service._calculate_scheduled_publish_time).
    // The drawer's slot picker reads it so its "next free slot" suggestion
    // matches the house cadence instead of hardcoding one in the UI
    // (feedback_db_first_config). Returns null rather than a guessed
    // interval when the setting is missing or non-numeric, so the caller
    // can drop the suggestion instead of offering a made-up slot.
    publishSpacingHours() {
      return pick(
        async () => {
          const r = await http(
            'GET',
            '/api/settings?search=publish_spacing_hours&limit=10'
          );
          const hit = ((r && r.items) || []).find(
            (s) => s.key === 'publish_spacing_hours'
          );
          const v = hit && Number(hit.value);
          return v && isFinite(v) && v > 0 ? v : null;
        },
        () => 4
      );
    },

    // PATCH /api/scheduling/shift {by_delta, post_ids?} — nudge slot(s) by a
    // duration string ('1 hour', '-1 hour'). post_ids null = shift the whole
    // schedule. The reschedule mutation (write surface).
    scheduleShift(byDelta, postIds) {
      return pick(
        () =>
          http('PATCH', '/api/scheduling/shift', {
            by_delta: byDelta,
            post_ids: postIds && postIds.length ? postIds : null,
          }),
        () => ({ ok: true, by_delta: byDelta, post_ids: postIds || [] })
      );
    },

    // ── SEO refresh pipeline (seo_routes.py, #1466) ─────────
    // GET /api/seo → {queue, refreshes, by_status, by_tier}. The live shape
    // already matches the panel, so no mapping. Read-only — the seo.refresh
    // loop runs autonomously; the console observes the opportunity queue + the
    // baseline→outcome position deltas.
    seo() {
      return pick(
        () => http('GET', '/api/seo'),
        () => mock().seo
      );
    },

    // ── graph approval gates (gates_routes.py) ──────────────
    // GET /api/gates/pending → canonical {items,…} envelope of tasks paused
    // at an interrupt() gate (awaiting_gate IS NOT NULL): task_id, gate_name,
    // artifact (the operator-review payload — for seo_refresh_gate that's the
    // proposed seo_title/seo_description), gate_paused_at, status, topic,
    // title. Feeds the NEEDS YOU kind='gate' lane. Mock: honest-empty.
    gatesPending() {
      return pick(
        () => http('GET', '/api/gates/pending?limit=50'),
        () => pair({ items: [] }, { items: [] })
      );
    },

    // POST /api/gates/pending/{task_id}/approve — records the approval and
    // resumes the paused LangGraph from its checkpoint in the background
    // (202 accepted; a failed resume rolls the approval back, so the row
    // reappears on the next gatesPending poll). Body: optional feedback note.
    gateApprove(taskId, feedback = '') {
      return pick(
        () =>
          http(
            'POST',
            `/api/gates/pending/${encodeURIComponent(taskId)}/approve`,
            { feedback: feedback || '' }
          ),
        () => ({ ok: true })
      );
    },

    // POST /api/gates/pending/{task_id}/reject — rejects the paused task.
    // Body: optional reason. For seo_refresh_gate the server also dismisses
    // the linked seo_opportunities row so the post isn't re-proposed.
    gateReject(taskId, reason = '') {
      return pick(
        () =>
          http(
            'POST',
            `/api/gates/pending/${encodeURIComponent(taskId)}/reject`,
            { reason: reason || '' }
          ),
        () => ({ ok: true })
      );
    },

    // ── social / Postiz draft queue (social_routes.py) ───────
    // GET /api/social/drafts → {drafts:[…], total, limit, offset,
    // status_counts:{status→n}} — filterable by post_id/task_id/status and
    // paged by limit (default 50, max 500) / offset. Each draft returns id,
    // pipeline_task_id, post_id, platform, content, platform_config, status,
    // postiz_post_id, error, retry_count, title, resolved_post_id, and four
    // timestamps (created_at / approved_at / posted_at / scheduled_at).
    // Per-post + per-platform granularity the aggregate Prometheus counters
    // can't provide. `drafts` is a capped window, so read status_counts/total
    // for any count — they span the whole table. Live rows
    // (pending/scheduled/failed) sort ahead of created_at DESC, so the cap
    // only ever drops posted/rejected tombstones. Status 'scheduled' means
    // queued to fire at scheduled_at (UTC), not awaiting review.
    // Mock returns honest-empty (no fabricated draft rows).
    socialDrafts(params = '') {
      return pick(
        () => http('GET', '/api/social/drafts' + params),
        () => pair({ drafts: [] }, { drafts: [] })
      );
    },

    // POST /api/social/drafts/{id}/approve    — posts via Postiz now
    //   /api/social/drafts/{id}/reject      — marks rejected (won't retry)
    //   /api/social/drafts/{id}/unschedule  — pulls it back to pending
    // action is 'approve', 'reject', or 'unschedule'. `body` carries the
    // payload for actions that take one (schedule's {when, force}); the
    // bodyless actions pass undefined, matching the previous signature.
    socialDraftAction(draftId, action, body) {
      return pick(
        () =>
          http(
            'POST',
            `/api/social/drafts/${encodeURIComponent(draftId)}/${action}`,
            body
          ),
        () => ({ ok: true })
      );
    },

    // ── newsletter (newsletter_routes.py) ────────────────────
    // GET /api/newsletter/stats → { subscriber_count, unsubscribed_count,
    //   last_30d: {sent, failed, total, delivery_rate, last_send_at},
    //   recent_campaigns: [{subject, date, sent, failed, total}, ...] }
    // Data from newsletter_subscribers + campaign_email_logs tables.
    // Mock returns honest-empty (no fabricated subscriber counts).
    newsletter() {
      const empty = {
        subscriber_count: 0,
        unsubscribed_count: 0,
        last_30d: {
          sent: 0,
          failed: 0,
          total: 0,
          delivery_rate: null,
          last_send_at: null,
        },
        recent_campaigns: [],
      };
      return pick(
        () => http('GET', '/api/newsletter/stats'),
        () => pair(empty, empty)
      );
    },

    // ── service health (real liveness from cAdvisor) ────────
    // Service health is NOT /api/modules/probes (that's module discovery and
    // returns {count:0}). The real per-container signal is cAdvisor's
    // container_last_seen — it covers ALL ~39 containers, whereas Prometheus
    // up{} only has the ~12 scrape targets. From one instant query per metric
    // (keyed by the `name` label) we derive:
    //   status  ← age = time() - container_last_seen (<60s ok · ≥60s stale · absent down)
    //   img     ← the series' `image` label
    //   uptime  ← the brain's `docker inspect` StartedAt (host-health below).
    //             NOT container_start_time_seconds alone: that is when the
    //             container was CREATED, so a restart never moves it. It only
    //             caps the answer for a container recreated since the brain's
    //             last cycle.
    //   cpu     ← rate(container_cpu_usage_seconds_total[1m]) * 100
    //   mem     ← container_memory_usage_bytes / 1e6 (MB)
    // plus a worker /api/health overlay — the container can be up while FastAPI
    // is wedged. host:true rows (ollama at :11434) have no cAdvisor series;
    // their liveness comes from GET /api/services/host-health, which reads the
    // brain daemon's own probe of them and AGES it — a reading past
    // `host_probe_staleness_seconds` reads neutral, never green, because the
    // probe row outlives its writer.
    //
    // The returned list is the UNION of the data.js roster and whatever
    // cAdvisor actually reports, so a container that exists but was never added
    // to the roster still appears (flagged `discovered:true`) rather than being
    // silently dropped. See the union note inside.
    serviceHealth() {
      return pick(
        async () => {
          const byName = (vec) => {
            const m = {};
            vec.forEach((s) => {
              if (s.labels.name) m[s.labels.name] = s;
            });
            return m;
          };
          const sel = '{name=~"poindexter.+"}';
          const [age, cpu, mem, up] = await Promise.all([
            promVector('time() - container_last_seen' + sel)
              .then(byName)
              .catch(() => ({})),
            promVector(
              'rate(container_cpu_usage_seconds_total' + sel + '[1m]) * 100'
            )
              .then(byName)
              .catch(() => ({})),
            promVector('container_memory_usage_bytes' + sel)
              .then(byName)
              .catch(() => ({})),
            promVector('time() - container_start_time_seconds' + sel)
              .then(byName)
              .catch(() => ({})),
          ]);
          // The unauthenticated probe (PX.api.health): this asks "is the
          // worker answering", and going through http() made a signed-out
          // console mark the worker "api unreachable" because the token
          // mint, not the worker, had failed.
          let workerOk = null;
          try {
            await PX.api.health();
            workerOk = true;
          } catch (e) {
            workerOk = false;
          }
          // Host processes have no cAdvisor series. The brain daemon probes
          // them every cycle and mirrors the result into brain_knowledge;
          // /api/services/host-health is the read side. Failure here is
          // honest-empty — the host rows fall back to 'not scraped' rather
          // than inventing a status.
          let hostHealth = {};
          let startedAt = {};
          try {
            const hh = await http('GET', '/api/services/host-health');
            hostHealth = (hh && hh.services) || {};
            startedAt = (hh && hh.container_started_at) || {};
          } catch (e) {
            hostHealth = {};
            startedAt = {};
          }
          // Game mode parks the GPU sidecars on purpose. Without this the
          // console rendered five deliberately-stopped containers as five
          // faults — a red "5 SERVICE DOWN" banner for a mode the operator
          // switched on themselves, which is exactly the kind of false alarm
          // that trains an operator to stop reading red.
          //
          // Fail SAFE, not quiet: any failure here leaves the set empty, so an
          // unreachable endpoint makes a stopped sidecar read `down` (today's
          // behaviour) rather than silently excusing a real outage. The server
          // also returns an empty list whenever game mode is inactive, so the
          // suppression cannot outlive the mode.
          let parkedContainers = new Set();
          try {
            const gm = await http('GET', '/api/game-mode/status');
            if (gm && gm.active && Array.isArray(gm.parked_containers)) {
              parkedContainers = new Set(gm.parked_containers);
            }
          } catch (e) {
            parkedContainers = new Set();
          }
          // Probe-age wording, distinct from fmtUptime: a 41s-old reading
          // should read "41s ago", not "0m".
          const fmtAgo = (secs) => {
            if (secs == null) return '';
            if (secs < 90) return Math.round(secs) + 's ago';
            if (secs < 5400) return Math.round(secs / 60) + 'm ago';
            return Math.round(secs / 3600) + 'h ago';
          };
          const fmtUptime = (secs) => {
            if (secs == null) return '—';
            const d = Math.floor(secs / 86400);
            const h = Math.floor((secs % 86400) / 3600);
            const m = Math.floor((secs % 3600) / 60);
            return d > 0 ? `${d}d ${h}h` : h > 0 ? `${h}h ${m}m` : `${m}m`;
          };
          // Seconds since the container last started; null when the brain has
          // no fresh reading for it, which renders as a dash.
          const uptimeSecs = (container) => {
            const t = Date.parse(startedAt[container]);
            if (Number.isNaN(t)) return null;
            const secs = Math.max(0, (Date.now() - t) / 1000);
            const created = up[container]?.value;
            return created != null ? Math.min(secs, created) : secs;
          };
          // The data.js roster is curated — display order, ports, subs — but it
          // is NOT the authority on what is RUNNING. This used to `.map()` over
          // it and drop the rest of the cAdvisor vector, so every container
          // added to compose after the roster was last hand-edited was
          // invisible here, LIVE MODE INCLUDED: comfyui, rife, stable-audio,
          // nut-exporter and grafana-renderer were all up and all unseeable.
          // Union instead — roster first (keeping its order and metadata), then
          // anything cAdvisor reports that the roster doesn't know, synthesized
          // from the container name. A new sidecar now surfaces on its own
          // instead of waiting for someone to notice it's missing.
          //
          // CONFIG ONLY: the roster rows double as the mock dataset and carry
          // demo readings (status, metric, uptime, cpu, mem, probe). Blank
          // every one before a live row is built from them, so a field this
          // function fails to overwrite reads unknown. Host rows are the
          // case that earned this: cAdvisor cannot see them, so ollama's
          // drawer showed the seed's CPU, memory and uptime in live mode.
          const rosterConfig = mock().services.map((s) => ({
            ...s,
            status: 'off',
            metric: '',
            uptime: '—',
            cpu: null,
            mem: null,
            probe: '',
          }));
          const known = new Set(
            rosterConfig.map((s) => s.container).filter(Boolean)
          );
          // One container missing from the readings is down. ALL of them
          // missing means the instrument is: Prometheus or cAdvisor did not
          // answer, and "47 SERVICE DOWN" would be a verdict nobody measured.
          const noReadings = Object.keys(age).length === 0;
          // Host services the roster doesn't declare (a second, vision-pinned
          // Ollama on an install that configured one). Same union idea as the
          // containers below: the endpoint only reports host services that
          // actually exist here, so an install without one gets no row at all
          // rather than a permanently grey placeholder.
          const rosterHostNames = new Set(
            rosterConfig.filter((s) => s.host).map((s) => s.name)
          );
          const discoveredHosts = Object.keys(hostHealth)
            .filter((n) => !rosterHostNames.has(n))
            .sort()
            .map((name) => ({
              name,
              container: null,
              host: true,
              port: null,
              sub: hostHealth[name].label || 'host process',
              probe: '',
              img: '',
              cpu: null,
              mem: null,
              uptime: '—',
              discovered: true,
            }));
          const discovered = Object.keys(age)
            .filter((c) => !known.has(c))
            .sort()
            .map((container) => ({
              name: container.replace(/^poindexter-/, ''),
              container,
              port: null,
              // Honest about provenance: this row was FOUND, not declared. A
              // curated `sub` is exactly what it's missing.
              sub: 'discovered · not in roster',
              probe: '',
              img: '',
              cpu: null,
              mem: null,
              uptime: '—',
              discovered: true,
            }));
          return [...rosterConfig, ...discoveredHosts, ...discovered].map(
            (s) => {
              if (s.host) {
                // cAdvisor can't see host processes, so this row used to be a
                // flat 'off' forever — which meant Ollama, the runtime every LLM
                // call goes through, rendered permanently dark on the Services
                // page and the System Map whether it was serving or stopped.
                // The brain has always probed it; this is the read side.
                //
                // `stale` and `unknown` deliberately stay NEUTRAL, not green:
                // the probe row outlives its writer (ON CONFLICT DO UPDATE), so
                // a stopped brain daemon must read as "I no longer know", never
                // as the last thing it happened to see.
                const hh = hostHealth[s.name];
                if (!hh) {
                  return { ...s, status: 'off', metric: 'host · not scraped' };
                }
                const age =
                  hh.age_seconds == null ? null : Math.round(hh.age_seconds);
                if (hh.status === 'ok' || hh.status === 'err') {
                  const parts = [hh.detail, age == null ? null : fmtAgo(age)]
                    .filter(Boolean)
                    .join(' · ');
                  return {
                    ...s,
                    status: hh.status,
                    metric: parts || (hh.status === 'ok' ? 'up' : 'down'),
                    probe: 'brain probe ' + (hh.status === 'ok' ? '✓' : '✕'),
                  };
                }
                return {
                  ...s,
                  status: 'off',
                  metric:
                    hh.status === 'stale'
                      ? 'probe stale' + (age == null ? '' : ' · ' + fmtAgo(age))
                      : 'host · never probed',
                  probe: 'brain probe —',
                };
              }
              const a = age[s.container];
              let status, metric;
              if (!a || a.value == null) {
                // Absent from cAdvisor. Parked-by-game-mode is the one case where
                // that is expected, so it reads NEUTRAL rather than red — never
                // `ok`: the container really is stopped, we simply know why.
                // Only reachable while game mode is active (the server empties
                // the list otherwise) and only for containers on its park list;
                // a parked service that is actually RUNNING has a series and
                // never enters this branch.
                if (parkedContainers.has(s.container)) {
                  status = 'off';
                  metric = 'parked · game mode';
                } else if (noReadings) {
                  status = 'warn';
                  metric = 'no reading';
                } else {
                  status = 'err';
                  metric = 'down';
                }
              } else if (a.value < 60) {
                status = 'ok';
                // Show how long it's been UP (see uptimeSecs), not the
                // scrape-freshness age — the latter is always ~2-15s and tells
                // the operator nothing when the service is healthy. Freshness
                // still drives ok/stale below and the LED, so nothing is lost.
                const secs = uptimeSecs(s.container);
                metric = secs == null ? 'up' : 'up ' + fmtUptime(secs);
              } else {
                status = 'warn';
                // Stale: here the scrape-age IS the point — surface how stale.
                metric = 'stale · ' + Math.round(a.value) + 's';
              }
              if (workerOk === false && s.container === 'poindexter-worker') {
                status = 'warn';
                metric = 'api unreachable';
              }
              const cpuV = cpu[s.container]?.value;
              const memV = mem[s.container]?.value;
              return {
                ...s,
                status,
                metric,
                unmeasured: noReadings,
                img: (a && a.labels.image) || s.img,
                uptime: fmtUptime(uptimeSecs(s.container)),
                // null, not 0: no series means not measured (a stopped
                // container), and the drawer draws a dash for it.
                cpu: cpuV != null ? Math.round(cpuV) : null,
                mem: memV != null ? Math.round(memV / 1e6) : null,
                probe:
                  status === 'off'
                    ? 'parked ⏸'
                    : noReadings
                      ? 'cAdvisor: no data'
                      : status === 'ok'
                        ? 'cAdvisor ✓'
                        : status === 'warn'
                          ? 'cAdvisor ⚠'
                          : 'absent ✕',
              };
            }
          );
        },
        () => mock().services
      );
    },
    // ── operator-triggered container restart (poindexter#909) ──
    // Restart is a poindexter/brain/docker.sock action — the worker container has NO
    // docker.sock mount (only poindexter-brain-daemon does), so it can't
    // restart containers directly. POST queues an intent row; brain's own
    // poll loop (services/service_restart_requests.py ->
    // poindexter/brain/service_restart.py) claims + executes it via the SAME
    // docker_restart_container helper the self-healing firefighter uses.
    // The live branch polls GET /api/services/restart/{id} until the row
    // reaches a terminal status (or times out — the restart may still be
    // in flight; the caller's own honest-'pending' handling covers that),
    // so the caller gets a REAL outcome instead of an optimistic guess.
    restartService(container) {
      return pick(
        async () => {
          const queued = await http(
            'POST',
            `/api/services/${encodeURIComponent(container)}/restart`
          );
          const id = queued && queued.id;
          if (!id) return queued;
          const POLL_MS = 1500;
          const MAX_ATTEMPTS = 12; // ~18s — comfortably past the 10s brain poll
          for (let i = 0; i < MAX_ATTEMPTS; i++) {
            await wait(POLL_MS);
            let row;
            try {
              row = await http(
                'GET',
                `/api/services/restart/${encodeURIComponent(id)}`
              );
            } catch {
              continue; // transient poll failure — try again, don't abandon
            }
            if (row && (row.status === 'done' || row.status === 'failed')) {
              return row;
            }
          }
          // Still pending/claimed after the poll window — honest "not sure
          // yet" rather than a fabricated success. The next serviceHealth()
          // poll will reflect reality regardless.
          return { id, container, status: 'pending' };
        },
        () => ({
          id: 'mock',
          container,
          status: 'done',
          detail: `restarted ${container} (mock)`,
        })
      );
    },

    // ── posts / analytics (KPIs) ────────────────────────────
    // `params` is an already-encoded query tail (e.g. '?limit=100' /
    // '?days=1'). Live shapes (VERIFIED in cms_routes.py): posts →
    // {posts:[{published_at,…}], total, offset, limit}; analyticsViews →
    // {period_days, daily:[{day, views}], top_posts, top_referrers}. Mock
    // returns the same empty shapes (honest-empty, never fabricated rows) —
    // the KPI strip only consumes the live branch (kpisFromLive).
    posts(params = '') {
      return pick(
        () => http('GET', '/api/posts' + params),
        () => ({ posts: [], total: 0, offset: 0, limit: 0 })
      );
    },
    analyticsViews(params = '') {
      return pick(
        () => http('GET', '/api/analytics/views' + params),
        () => ({ period_days: 0, daily: [], top_posts: [], top_referrers: [] })
      );
    },

    // ── cost / budget (real LLM/API spend vs cap) ───────────
    // GET /api/metrics/costs/budget → {amount_spent, monthly_budget,
    // percent_used, daily_burn_rate, projected_final_cost, alerts, status}.
    // This is the ONE cost read with an HTTP surface. The by-model + daily-series
    // breakdowns (CostAggregationService.get_breakdown_by_model / get_daily) are
    // NOT routed, so the live CostPanel renders those as "backend read pending"
    // (empty, not mocked — feedback_no_dummy_data).
    budget() {
      return pick(
        () => http('GET', '/api/metrics/costs/budget'),
        () => {
          const c = mock().cost;
          return {
            amount_spent: c.monthToDate,
            monthly_budget: c.budget,
            percent_used: (c.monthToDate / c.budget) * 100,
            daily_burn_rate: c.dailyBurn,
            projected_final_cost: c.projected,
            alerts: c.alerts,
            status: c.status,
          };
        }
      );
    },

    // ── GPU (Prometheus :9091, not the worker) ──────────────
    // Verified against the local poindexter-gpu-exporter series (the same ones
    // the Hardware & Power dashboard reads). VRAM is exported in MiB → /1024 for
    // the GB the gauges expect. driver/procs/name aren't in nvidia_gpu_* so they
    // are left empty in live rather than carrying mock values (no fabricated
    // data — the panel labels a card by its `gpu` index instead).
    // utilHist/tempHist are not built here: the GPU poll in app.jsx appends one
    // real sample per tick.
    //
    // GPU scheduler queue (poindexter#914 P0): holder + waiters + rolling
    // hold-duration stats from the worker's GET /api/gpu/queue. Feeds the
    // GPU panel's "holder / waiting" strip. Mock + empty: honest-empty —
    // never a fabricated queue.
    gpuQueue() {
      const empty = { holder: null, holders: [], waiters: [], stats: [] };
      return pick(
        () => http('GET', '/api/gpu/queue'),
        () => pair(empty, empty)
      );
    },

    // Per-card by construction (poindexter#921). These used to be promScalar,
    // which takes result[0] — fine while the exporter published one card, but
    // once it published both (poindexter#919) result[0] became "whichever series
    // Prometheus returned first", an order the HTTP API does not guarantee. That
    // hid the 2nd card entirely AND risked pairing one card's memory_used with
    // another's memory_total (two independent queries) to yield a VRAM % that
    // described no real card. Keying every family by the `gpu` label makes a
    // card's gauges structurally come from that card.
    async gpu() {
      if (!cfg.live) return mock().gpu;
      const [util, temp, power, powerMax, vu, vt, fan, clock] =
        await Promise.all([
          promVector('nvidia_gpu_utilization_percent').catch(() => []),
          promVector('nvidia_gpu_temperature_celsius').catch(() => []),
          promVector('nvidia_gpu_power_draw_watts').catch(() => []),
          promVector('nvidia_gpu_power_limit_watts').catch(() => []),
          promVector('nvidia_gpu_memory_used_mib').catch(() => []),
          promVector('nvidia_gpu_memory_total_mib').catch(() => []),
          promVector('nvidia_gpu_fan_speed_percent').catch(() => []),
          promVector('nvidia_gpu_clock_graphics_mhz').catch(() => []),
        ]);
      const mibToGb = (m) =>
        m == null ? null : Math.round((m / 1024) * 10) / 10;
      // {gpu-index -> value} for one metric family. A series with no `gpu`
      // label is dropped rather than guessed at.
      const byGpu = (vec) => {
        const m = new Map();
        (vec || []).forEach((s) => {
          const k = s && s.labels ? s.labels.gpu : null;
          if (k != null && s.value != null) m.set(String(k), s.value);
        });
        return m;
      };
      const fam = {
        util: byGpu(util),
        temp: byGpu(temp),
        power: byGpu(power),
        powerMax: byGpu(powerMax),
        vu: byGpu(vu),
        vt: byGpu(vt),
        fan: byGpu(fan),
        clock: byGpu(clock),
      };
      // Union of indices seen in ANY family, numerically ascending — so a card
      // missing one metric still gets a row instead of vanishing.
      const indices = [
        ...new Set(
          Object.keys(fam).reduce(
            (acc, k) => acc.concat([...fam[k].keys()]),
            []
          )
        ),
      ].sort((a, b) => Number(a) - Number(b));
      const rnd = (v) => (v != null ? Math.round(v) : null);
      const gpus = indices.map((idx) => ({
        index: Number(idx),
        name: `GPU ${idx}`, // real model isn't in nvidia_gpu_* — index, not a guess
        util: rnd(fam.util.get(idx)),
        temp: rnd(fam.temp.get(idx)),
        power: rnd(fam.power.get(idx)),
        powerMax: rnd(fam.powerMax.get(idx)),
        vramUsed: mibToGb(fam.vu.get(idx) ?? null),
        vramTotal: mibToGb(fam.vt.get(idx) ?? null),
        fan: rnd(fam.fan.get(idx)),
        clock: rnd(fam.clock.get(idx)),
      }));
      // Top-level scalars stay for back-compat (modes.jsx tile, drawer detail,
      // the sparkline history). They now mean "the lowest-indexed card" as a
      // deliberate choice rather than whatever Prometheus happened to sort first.
      // A metric Prometheus did not return is null, never the demo seed's
      // value: this used to fall back to mock().gpu field by field, so an
      // exporter outage drew "71% · 67° · 412 W" for a card nobody had read.
      // No history here either. The caller appends one real sample per poll;
      // the old flat pre-fill drew an hour of readings that were never taken.
      const p = gpus[0] || {};
      const orNull = (v) => (v == null ? null : v);
      return {
        gpus,
        name: '', // model isn't exported — panel falls back to the index label
        driver: '', // not exported by nvidia_gpu_* — don't fabricate a version
        procs: [], // no per-process VRAM series — empty beats fake rows
        util: orNull(p.util),
        temp: orNull(p.temp),
        power: orNull(p.power),
        powerMax: orNull(p.powerMax),
        vramUsed: orNull(p.vramUsed),
        vramTotal: orNull(p.vramTotal),
        fan: orNull(p.fan),
        clock: orNull(p.clock),
        clockMax: null, // no max-clock series is exported
      };
    },

    // ── time-series trends (Prometheus, via promRange) ──────────
    // Verified metric names/labels: poindexter_http_requests_total {method,route,
    // status}; poindexter_http_request_duration_seconds_bucket {le};
    // poindexter_posts_total Gauge by status; poindexter_daily_spend_usd.
    // pick-wrapped like gpu(): mock mode shows "no data" (never hits Prometheus).
    httpRateSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          labelledRange(
            `sum(rate(poindexter_http_requests_total[${winFor(o)}]))`,
            o,
            'req/s'
          ),
        () => ({ series: [] })
      );
    },
    httpErrorSeries(range) {
      const o = rangeOpts(range);
      const w = winFor(o);
      return pick(
        () =>
          labelledRange(
            `sum(rate(poindexter_http_requests_total{status=~"5.."}[${w}])) ` +
              `/ sum(rate(poindexter_http_requests_total[${w}])) * 100`,
            o,
            '5xx %'
          ),
        () => ({ series: [] })
      );
    },
    httpLatencySeries(range) {
      const o = rangeOpts(range);
      const ql = (q) =>
        `histogram_quantile(${q}, sum(rate(` +
        `poindexter_http_request_duration_seconds_bucket[${winFor(o)}])) by (le))`;
      return pick(
        async () => {
          const [p95, p99] = await Promise.all([
            labelledRange(ql('0.95'), o, 'p95'),
            labelledRange(ql('0.99'), o, 'p99'),
          ]);
          return { series: [...p95.series, ...p99.series] };
        },
        () => ({ series: [] })
      );
    },
    throughputSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          labelledRange(
            'poindexter_posts_total{status="published"}',
            o,
            'published'
          ),
        () => ({ series: [] })
      );
    },
    costSeries(range) {
      // Two axes, never blended: on the total gauge a paid-provider leak
      // hides under the ~$1.4/day electricity baseline.
      const o = rangeOpts(range);
      return pick(
        async () => {
          const [apiUsd, elecUsd] = await Promise.all([
            labelledRange('poindexter_daily_api_spend_usd', o, 'API'),
            labelledRange(
              'poindexter_daily_electricity_spend_usd',
              o,
              'electricity'
            ),
          ]);
          return { series: [...apiUsd.series, ...elecUsd.series] };
        },
        () => ({ series: [] })
      );
    },

    // ── time-series trends (GPU / hardware / power — Prometheus) ─
    // Gauges: no rate() window, so query_range samples them at each step and
    // the PromQL is range-independent. max by (gpu) strips instance/job so the
    // per-GPU label seam legends them "GPU 0" / "GPU 1" (colorblind-safe via
    // TimeChart's dash + end-label).
    gpuUtilSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange('max by (gpu) (nvidia_gpu_utilization_percent)', {
            ...o,
            labelBy: 'gpu',
            labelPrefix: 'GPU ',
          }),
        () => ({ series: [] })
      );
    },
    gpuTempSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange('max by (gpu) (nvidia_gpu_temperature_celsius)', {
            ...o,
            labelBy: 'gpu',
            labelPrefix: 'GPU ',
          }),
        () => ({ series: [] })
      );
    },
    vramUsedSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange('max by (gpu) (nvidia_gpu_memory_used_mib) / 1024', {
            ...o,
            labelBy: 'gpu',
            labelPrefix: 'GPU ',
          }),
        () => ({ series: [] })
      );
    },
    gpuPowerSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange('max by (gpu) (nvidia_gpu_power_draw_watts)', {
            ...o,
            labelBy: 'gpu',
            labelPrefix: 'GPU ',
          }),
        () => ({ series: [] })
      );
    },
    systemPowerSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          labelledRange(
            'psu_total_power_watts or system_total_power_estimate_watts',
            o,
            'total'
          ),
        () => ({ series: [] })
      );
    },
    // Live electricity rate ($/kWh), same settings-read pattern as
    // voiceJoinUrl(). Returns null (never a fabricated rate) when the
    // setting is missing or non-numeric.
    electricityRateKwh() {
      return pick(
        async () => {
          const r = await http(
            'GET',
            '/api/settings?search=electricity_rate_kwh&limit=10'
          );
          const hit = ((r && r.items) || []).find(
            (s) => s.key === 'electricity_rate_kwh'
          );
          const v = hit && Number(hit.value);
          return v && isFinite(v) && v > 0 ? v : null;
        },
        () => null
      );
    },
    // $/day time series, Shelly-first (same fallback as systemPowerSeries),
    // scaled by the live rate. Honest-empty when the rate is unavailable —
    // never assumes $0.
    electricityCostSeries(range) {
      const o = rangeOpts(range);
      return pick(
        async () => {
          const rate = await this.electricityRateKwh();
          if (!rate) return { series: [] };
          return labelledRange(
            `(psu_total_power_watts or system_total_power_estimate_watts) / 1000 * ${rate} * 24`,
            o,
            'total'
          );
        },
        () => ({ series: [] })
      );
    },
    // Maps cost_ledger's electricity_source (+ coverage) to an
    // operator-legible note for the Cost Control card's Energy row.
    electricitySourceNote(source, coveragePct) {
      if (source === 'measured') return 'measured, live wall power';
      if (source === 'estimated' || source === 'mixed') {
        const pct = coveragePct != null ? Math.round(coveragePct) : 0;
        return `estimated — ${pct}% sensor coverage this window`;
      }
      return '— pending';
    },

    // ── time-series trends (Postgres internals — postgres_exporter) ─
    // Cluster-wide sums except size (per real DB) + state (per state). The
    // two 2-series merges mirror httpLatencySeries. datname is matched exactly
    // to skip ephemeral unit/e2e test DBs.
    dbConnectionsSeries(range) {
      const o = rangeOpts(range);
      return pick(
        async () => {
          const [inUse, max] = await Promise.all([
            labelledRange('sum(pg_stat_database_numbackends)', o, 'in use'),
            labelledRange('pg_settings_max_connections', o, 'max'),
          ]);
          return { series: [...inUse.series, ...max.series] };
        },
        () => ({ series: [] })
      );
    },
    dbConnStateSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange(
            'sum by (state) (pg_stat_activity_count{state=~"active|idle|idle in transaction"})',
            { ...o, labelBy: 'state' }
          ),
        () => ({ series: [] })
      );
    },
    dbCacheHitSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          labelledRange(
            'sum(pg_stat_database_blks_hit) / ' +
              '(sum(pg_stat_database_blks_hit) + sum(pg_stat_database_blks_read)) * 100',
            o,
            'hit %'
          ),
        () => ({ series: [] })
      );
    },
    dbTxnRateSeries(range) {
      const o = rangeOpts(range);
      const w = winFor(o);
      return pick(
        async () => {
          const [c, r] = await Promise.all([
            labelledRange(
              `sum(rate(pg_stat_database_xact_commit[${w}]))`,
              o,
              'commits/s'
            ),
            labelledRange(
              `sum(rate(pg_stat_database_xact_rollback[${w}]))`,
              o,
              'rollbacks/s'
            ),
          ]);
          return { series: [...c.series, ...r.series] };
        },
        () => ({ series: [] })
      );
    },
    dbSizeSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          promRange(
            'pg_database_size_bytes{datname=~"poindexter|poindexter_brain"} / 1073741824',
            { ...o, labelBy: 'datname' }
          ),
        () => ({ series: [] })
      );
    },
    dbDeadTuplesSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          labelledRange(
            'sum(pg_stat_user_tables_n_dead_tup)',
            o,
            'dead tuples'
          ),
        () => ({ series: [] })
      );
    },

    // ── time-series trends (worker / audit_log) ─────────────────
    // Frontend derives the bucket grid once (rangeOpts) and passes it explicitly,
    // so the grid is never re-derived server-side (no drift). The route clamps.
    qaTrend(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          http(
            'GET',
            `/api/qa/trend?range_seconds=${o.rangeSeconds}&step_seconds=${o.stepSeconds}`
          ),
        () => ({ series: [] })
      );
    },
    findingsTrend(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          http(
            'GET',
            `/api/findings/trend?range_seconds=${o.rangeSeconds}&step_seconds=${o.stepSeconds}`
          ),
        () => ({ series: [] })
      );
    },
    // Per-model LLM throughput over cost_logs (worker; services/llm_throughput.py).
    // speed = effective output tok/s (wall-clock call time, so prompt
    // processing counts — the throughput the pipeline actually experiences);
    // decode = TRUE decode tok/s from Ollama's eval_duration split (cloud
    // models report none → their lines stay empty); volume = output tok/min.
    // One line per model, top-N capped server-side
    // (app_settings.llm_throughput_trend_max_models).
    llmThroughputSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          http(
            'GET',
            `/api/metrics/llm-throughput/trend?metric=speed&range_seconds=${o.rangeSeconds}&step_seconds=${o.stepSeconds}`
          ),
        () => ({ series: [] })
      );
    },
    llmDecodeSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          http(
            'GET',
            `/api/metrics/llm-throughput/trend?metric=decode&range_seconds=${o.rangeSeconds}&step_seconds=${o.stepSeconds}`
          ),
        () => ({ series: [] })
      );
    },
    llmTokenVolumeSeries(range) {
      const o = rangeOpts(range);
      return pick(
        () =>
          http(
            'GET',
            `/api/metrics/llm-throughput/trend?metric=volume&range_seconds=${o.rangeSeconds}&step_seconds=${o.stepSeconds}`
          ),
        () => ({ series: [] })
      );
    },

    // ── Cofounder chat (poindexter#948; backend P1 = #947) ────
    // Live shapes mirror routes/chat_routes.py exactly; mock rides
    // PX.chatMock (data.js) and stays behaviourally identical — the
    // scripted send streams the same NDJSON event kinds and persists
    // the turn into the mock thread via the same PXChat fold the UI
    // uses, so the zero-backend demo exercises the real render paths.
    chatTools() {
      return pick(
        () => http('GET', '/api/chat/tools'),
        () => {
          const m = window.PX.chatMock;
          return { persona: m.persona, tools: m.tools };
        }
      );
    },
    chatList(status) {
      const st = status || 'active';
      return pick(
        () => http('GET', `/api/chat/conversations?status=${st}`),
        () => {
          const rows = window.PX.chatMock.conversations.filter(
            (c) => c.status === st
          );
          return pair(
            { conversations: rows, count: rows.length },
            { conversations: [], count: 0 }
          );
        }
      );
    },
    chatGet(id) {
      return pick(
        () => http('GET', `/api/chat/conversations/${encodeURIComponent(id)}`),
        () => {
          const m = window.PX.chatMock;
          const conversation = m.conversations.find((c) => c.id === id);
          if (!conversation) throw new Error(`Unknown conversation: ${id}`);
          return {
            conversation,
            messages: m.threads[id] || [],
            task_links: (m.links && m.links[id]) || [],
          };
        }
      );
    },
    chatCreate(title) {
      return pick(
        () => http('POST', '/api/chat/conversations', { title: title || '' }),
        () => {
          const m = window.PX.chatMock;
          const conv = {
            id: 'mock-conv-' + Date.now(),
            title: title || '',
            brain: 'local',
            status: 'active',
            message_count: 0,
            created_at: new Date().toISOString(),
            last_message_at: new Date().toISOString(),
          };
          m.conversations.unshift(conv);
          m.threads[conv.id] = [];
          return conv;
        }
      );
    },
    chatArchive(id) {
      return pick(
        () =>
          http(
            'POST',
            `/api/chat/conversations/${encodeURIComponent(id)}/archive`
          ),
        () => {
          const m = window.PX.chatMock;
          const conv = m.conversations.find((c) => c.id === id);
          if (conv) conv.status = 'archived';
          return { archived: !!conv, conversation_id: id };
        }
      );
    },
    // One agent turn. Streams NDJSON events into `onEvent(ev)` as they
    // arrive; resolves when the stream ends. Mock plays the scripted
    // event sequence through the SAME callback path, then persists the
    // exchange into the mock thread (fold parity with the server).
    // `opts.signal` (AbortSignal) is the composer's Stop button (P3):
    // aborting cancels the fetch → the worker cancels the turn and
    // finalizes it 'interrupted'.
    async chatSend(id, text, onEvent, opts = {}) {
      const emit = typeof onEvent === 'function' ? onEvent : () => {};
      if (cfg.live) {
        let carry = '';
        await httpStream(
          `/api/chat/conversations/${encodeURIComponent(id)}/messages`,
          { text },
          (chunkText) => {
            const r = window.PXChat.splitNdjson(carry, chunkText);
            carry = r.rest;
            r.events.forEach(emit);
          },
          opts.signal
        );
        // Flush a trailing line the stream ended without \n on.
        const tail = window.PXChat.splitNdjson(carry, '\n');
        tail.events.forEach(emit);
        return;
      }
      // Mock: scripted playback with per-event delays (sim=slow stretches,
      // sim=error fails the turn honestly after it starts).
      const m = window.PX.chatMock;
      const thread = m.threads[id] || (m.threads[id] = []);
      const conv = m.conversations.find((c) => c.id === id);
      const stretch = cfg.sim === 'slow' ? 3 : 1;
      let view = window.PXChat.newTurnView();
      const script =
        cfg.sim === 'error'
          ? [
              [120, { event: 'turn_started', message_id: 'mock-err' }],
              [
                300,
                {
                  event: 'error',
                  reason: 'turn_crashed',
                  detail: 'Simulated API error (dev sim = error)',
                },
              ],
              [
                60,
                {
                  event: 'done',
                  turn_status: 'failed',
                  prompt_tokens: 0,
                  completion_tokens: 0,
                  cost_usd: 0,
                },
              ],
            ]
          : m.scriptFor(text, id);
      for (const [delay, ev] of script) {
        await wait(delay * stretch);
        view = window.PXChat.foldEvent(view, ev);
        emit(ev);
      }
      thread.push({
        id: 'mock-u-' + Date.now(),
        role: 'user',
        turn_status: 'complete',
        parts: [{ type: 'markdown', text }],
        created_at: new Date().toISOString(),
      });
      thread.push({
        id: view.messageId || 'mock-a-' + Date.now(),
        role: 'assistant',
        turn_status: view.status,
        model: 'qwen2.5:7b',
        prompt_tokens: view.stats.promptTokens,
        completion_tokens: view.stats.completionTokens,
        cost_usd: view.stats.costUsd,
        parts: view.parts,
        created_at: new Date().toISOString(),
      });
      // Stamp mock approvals/plans with their owning conversation so the
      // cards' buttons can find + rewrite this thread (P3/P4) — and
      // overlay any state already resolved MID-STREAM, mirroring the
      // server's finalize card-state merge: without this, a resolve that
      // landed before the persist is clobbered back to pending/draft.
      for (const p of view.parts) {
        if (p.type === 'card' && p.card && p.card.kind === 'approval') {
          const a = m.approvals[p.card.approval_id];
          if (a) {
            a.conversationId = id;
            if (a.state && a.state !== 'pending') {
              p.card.state = a.state;
              p.card.executed_ok = a.state === 'approved' ? true : null;
              p.card.result_digest =
                a.state === 'approved' ? a.tool + ' executed (mock).' : '';
            }
          }
        }
        if (p.type === 'card' && p.card && p.card.kind === 'plan') {
          const pl = m.plans && m.plans[p.card.plan_id];
          if (pl) {
            pl.conversationId = id;
            if (pl.state && pl.state !== 'draft') {
              p.card.state = pl.state;
              if (pl.task_id) p.card.task_id = pl.task_id;
            }
          }
        }
      }
      // Persist task links so the rail's watch poll survives the turn
      // ending (mirrors chat_task_links).
      if (view.taskIds.length) {
        m.links = m.links || {};
        const links = (m.links[id] = m.links[id] || []);
        for (const taskId of view.taskIds)
          links.push({ pipeline_task_id: taskId, purpose: 'created' });
      }
      if (conv) {
        conv.message_count = thread.length;
        conv.last_message_at = new Date().toISOString();
        if (!conv.title) conv.title = text.slice(0, 60);
      }
    },
    // Approval-card resolution (P3 poindexter#949). One-shot server-side;
    // the resolved approval comes back for immediate card stamping, and the
    // caller re-GETs the thread for the appended system message.
    chatApprove(approvalId) {
      return pick(
        () =>
          http(
            'POST',
            `/api/chat/approvals/${encodeURIComponent(approvalId)}/approve`
          ),
        () => window.PX.chatMock.resolveApproval(approvalId, true)
      );
    },
    chatDeny(approvalId) {
      return pick(
        () =>
          http(
            'POST',
            `/api/chat/approvals/${encodeURIComponent(approvalId)}/deny`
          ),
        () => window.PX.chatMock.resolveApproval(approvalId, false)
      );
    },
    // Chat drafting: a cast or screenplay draft (creative_drafts). The
    // draft card polls chatDraft while the draft is working.
    chatDraft(draftId) {
      return pick(
        () => http('GET', `/api/chat/drafts/${encodeURIComponent(draftId)}`),
        () => window.PX.chatMock.getDraft(draftId)
      );
    },
    chatDraftKeep(draftId) {
      return pick(
        () =>
          http('POST', `/api/chat/drafts/${encodeURIComponent(draftId)}/keep`),
        () => window.PX.chatMock.setDraftStatus(draftId, 'kept')
      );
    },
    chatDraftDiscard(draftId) {
      return pick(
        () =>
          http(
            'POST',
            `/api/chat/drafts/${encodeURIComponent(draftId)}/discard`
          ),
        () => window.PX.chatMock.setDraftStatus(draftId, 'discarded')
      );
    },
    // Architect plan card: one-shot Run (P4 poindexter#950). Creates the
    // pipeline task from the cached plan template; the thread reload picks
    // up the stamped card + system message, and the watch rail follows the
    // linked task.
    chatPlanRun(planId, topic, params) {
      // params: per-run values (e.g. {post_id}) merged into task metadata
      // server-side and flattened onto the initial pipeline state — how a
      // plan built on load_existing_post learns WHICH post at run time.
      const body = {};
      if (topic) body.topic = topic;
      if (params && Object.keys(params).length) body.params = params;
      return pick(
        () =>
          http(
            'POST',
            `/api/chat/plans/${encodeURIComponent(planId)}/run`,
            body
          ),
        () => window.PX.chatMock.runPlan(planId)
      );
    },
    // Watched-run progress snapshot for the activity rail (5s poll while a
    // linked task is live).
    chatWatch(taskId) {
      return pick(
        () => http('GET', `/api/chat/watch/${encodeURIComponent(taskId)}`),
        () => window.PX.chatMock.watchSnapshot(taskId)
      );
    },
    // Director's notes on a finished render (chat drafting phase 8). The
    // notes card polls chatNotes while the review is working; mock mode has
    // no render to review, so it reports none rather than inventing notes.
    chatNotes(taskId) {
      return pick(
        () =>
          http('GET', `/api/chat/renders/${encodeURIComponent(taskId)}/notes`),
        () => Promise.resolve({ status: 'none' })
      );
    },
    chatNotesStart(taskId) {
      return pick(
        () =>
          http('POST', `/api/chat/renders/${encodeURIComponent(taskId)}/notes`),
        () => Promise.reject(new Error('Notes need a live worker connection.'))
      );
    },
  };

  // Tiny boot hint in the console for whoever wires this up.
  if (!cfg.live) {
    console.warn(
      '[PX.api] MOCK mode (demo data — NOT your stack). Browsers always boot live now; mock only happens via window.PX_API_LIVE=false (dev/demo page seam) or a windowless test harness. The UI shows a persistent MOCK banner in this state.'
    );
  } else if (!cfg.clientId || !cfg.clientSecret) {
    console.warn(
      '[PX.api] LIVE mode without OAuth creds — panels will error until you set them: App Settings → Connection (client from `poindexter auth register-client --name poindexter-console`).'
    );
  }
})();
