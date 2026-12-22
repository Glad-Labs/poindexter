'use strict';

/* In LIVE mode nothing from the mock seed (js/data.js) may reach the screen.

   The defect (observed 2026-12-22). Open the console in a browser with no
   saved OAuth client. It boots live, every authed read fails inside
   getToken(), and app.jsx then rendered the seed as if it were the stack:
   state was initialised from it (useS(PX.inbox)) and each polled resource
   fell back to it (`xR.data || PX.x`). The operator saw two fake posts
   awaiting approval with APPROVE buttons, a fake failed task, fake alerts and
   "CLOUD SPEND $11.42"; the only cue was a small "stale" chip per panel. The
   same fallback fired per panel whenever one route had never loaded.

   These tests render the REAL console (every script index.html names, JSX
   compiled by the vendored Babel) in a vm realm on first paint and after
   every read has rejected, in every top-level view, and search what came out
   for anything the seed contains. The mock render is the positive control: it
   must contain the seed, or the search is blind. See helpers/render-harness.js
   for what the harness can and cannot see. */

const test = require('node:test');
const assert = require('node:assert/strict');
const { boot, seedStrings } = require('./helpers/render-harness.js');

const MODES = [
  'console',
  'trace',
  'tracedetail',
  'map',
  'wall',
  'settings',
  'cofounder',
];
const CREDS = { px_client_id: 'cid', px_client_secret: 'secret' };
const REJECT = (msg) => ({ type: 'error', error: new Error(msg) });

// Seeds whose every string leaf is DATA. kpis is left out here (its labels
// are config and stay in live; its values are checked on their own below),
// as is launcher (tool links built from the hostname: config, not data).
const DATA_SEEDS = (PX) =>
  PX.baseKeys
    .filter((k) => k !== 'kpis')
    .concat([
      'auditSeed',
      'mediaRendering',
      'traceActive',
      'traceSummary',
      'traceDetail',
      'restarts',
      'chatMock',
    ]);

// Static UI copy that happens to contain a seed string. Removed from the
// render before searching, so each entry is an exact, reviewed exception.
const STATIC_COPY = [
  // The LOGS filter box's placeholder.
  'service (e.g. poindexter-worker)',
];

// Seed strings that are also real, static identifiers the live UI prints on
// its own (never from the seed): none of them is a reading.
const SHARED_IDENTIFIERS = new Set([
  'audit_log', // named in the QA "no live source" notice
]);

function leaks(h, rendered) {
  let text = rendered.text;
  for (const s of STATIC_COPY) text = text.split(s).join(' ');
  const found = [];
  for (const key of DATA_SEEDS(h.PX)) {
    // 14+ characters: long enough to be a title or a log line and not a
    // word the live UI prints anyway ("PIPELINE", "orchestration"). Short
    // seed values that matter are listed in SEED_FIGURES instead.
    for (const s of seedStrings(h.PX[key], 14)) {
      if (SHARED_IDENTIFIERS.has(s)) continue;
      if (text.includes(s)) found.push(`${key}: ${JSON.stringify(s)}`);
    }
  }
  return found;
}

// Figures that exist only in the seed. A leak of any of them is a fabricated
// measurement on screen.
const SEED_FIGURES = [
  '11.42', // cost.monthToDate
  '28.6', // cost.projected
  '16,932', // brain.totalEmbeddings
  '560.94', // gpu.driver
  'RTX 5090', // gpu.name
  'glm-4.7-50b', // seed model name (pipeline tasks, gpu procs, qa.byModel)
  'nomic-embed-text', // brain.model — live shows the API's value or a dash
  '2241', // pipeline task id
  '$50', // cost.budget, and the Wall's old "of $50 budget"
  '+6 vs prev', // kpis[published].deltaLabel, and the Wall's old literal
  'PRE-REVENUE', // revenue panel's hardcoded verdict
  '0.8 / 1.0 per day', // pipeline drawer's typed-in cadence
];

// Verdicts the console may only reach from data it has actually read.
const UNEARNED_VERDICTS = [
  'Inbox zero',
  'ALL SYSTEMS NOMINAL',
  '✓ NOMINAL',
  'nothing in production',
  'nothing holding the GPU',
  'no decisions yet',
  'Nothing running right now',
  'No recent runs',
  'No QA rails ran', // trace deep-dive over a record that never loaded
  'decided by the automated QA gates',
  'No cost recorded',
];

function assertClean(h, rendered, label) {
  assert.deepEqual(leaks(h, rendered), [], `${label}: seed strings on screen`);
  for (const fig of SEED_FIGURES) {
    assert.ok(
      !rendered.text.includes(fig),
      `${label}: seed figure ${JSON.stringify(fig)} on screen`
    );
  }
  for (const v of UNEARNED_VERDICTS) {
    assert.ok(
      !rendered.text.includes(v),
      `${label}: says ${JSON.stringify(v)} about data it never read`
    );
  }
}

test('positive control: the mock render DOES contain the seed', () => {
  const h = boot({ live: false });
  const r = h.renderApp();
  assert.equal(h.PX.api.isLive(), false);
  assert.match(r.text, /MOCK DATA — this console is NOT connected/);
  // If these go quiet, every "no leak" assertion below is vacuous.
  const found = leaks(h, r);
  for (const key of ['inbox', 'services', 'findings', 'schedule', 'seo']) {
    assert.ok(
      found.some((f) => f.startsWith(key + ':')),
      `mock render shows the ${key} seed`
    );
  }
  assert.ok(r.text.includes('11.42'), 'mock render shows the seed spend');
  assert.ok(!r.text.includes('NOT SIGNED IN'), 'no sign-in banner in mock');
});

for (const mode of MODES) {
  test(`live, no credentials, first paint [${mode}]: banner up, no seed`, () => {
    const h = boot({ live: true, mode });
    const r = h.renderApp();
    assert.ok(r.classes.includes(`mode-${mode}`), 'rendered the asked view');
    assert.equal(h.PX.api.isLive(), true);
    // The banner is in the very first render: no failed poll is needed.
    assert.match(r.text, /NOT SIGNED IN — no OAuth client is saved/);
    assert.match(r.text, /Open App Settings → Connection/);
    assert.ok(!r.text.includes('MOCK DATA'), 'not the mock banner');
    assert.ok(!r.text.includes('Backend unreachable'), 'not a network fault');
    assertClean(h, r, `first paint [${mode}]`);
  });

  test(`live, no credentials, every read rejected [${mode}]: no seed`, () => {
    const h = boot({
      live: true,
      mode,
      resourceAction: REJECT(
        'No OAuth client configured. Set client_id + client_secret in App Settings → Connection.'
      ),
    });
    const r = h.renderApp();
    assert.match(r.text, /NOT SIGNED IN — no OAuth client is saved/);
    assertClean(h, r, `all rejected [${mode}]`);
  });

  test(`live, signed in, every read failed [${mode}]: no seed, no banner`, () => {
    const h = boot({
      live: true,
      mode,
      ls: CREDS,
      resourceAction: REJECT('GET /api/x → 500 Internal Server Error'),
    });
    const r = h.renderApp();
    assert.ok(!r.text.includes('NOT SIGNED IN'), 'credentials are saved');
    assertClean(h, r, `all failed [${mode}]`);
  });
}

test('console view, signed out: panels say why they are empty', () => {
  const r = boot({ live: true }).renderApp();
  const n = r.text.split('NO DATA — NOT SIGNED IN').length - 1;
  assert.ok(n >= 12, `most panels carry the notice (found ${n})`);
  assert.match(r.text, /NOT SIGNED IN/); // the status chip
  // KPI tiles keep their labels (config) and show a dash, never a value.
  assert.match(r.text, /Published \(30d\)\s+—/);
  assert.match(r.text, /Awaiting Approval\s+—/i);
});

test('console view, signed in, a read failed: the panel shows that error', () => {
  const r = boot({
    live: true,
    ls: CREDS,
    resourceAction: REJECT('GET /api/findings → 500 Internal Server Error'),
  }).renderApp();
  assert.match(r.text, /NO DATA — LOAD FAILED/);
  assert.match(r.text, /GET \/api\/findings → 500 Internal Server Error/);
  // …and not a count of zero.
  assert.ok(!/0 EMITTED · 0 PENDING/.test(r.text));
  assert.ok(!/0 CONTAINERS/.test(r.text));
});

test('console view, signed in, first paint: panels say loading, not zero', () => {
  const r = boot({ live: true, ls: CREDS }).renderApp();
  assert.match(r.text, /LOADING…/);
  assert.match(r.text, /NO DATA YET/); // the status chip
  assert.ok(!/0 EMITTED · 0 PENDING/.test(r.text));
});

test('the no-live-source panels say so and point at the real numbers', () => {
  const r = boot({ live: true, ls: CREDS }).renderApp();
  const n = r.text.split('NO LIVE SOURCE YET').length - 1;
  assert.equal(n, 2, 'QA rails and Revenue');
  assert.match(r.text, /Grafana QA Rails board/);
  assert.match(r.text, /Grafana Revenue board/);
  // The seed's hand-copied rail list is gone from live.
  assert.ok(!r.text.includes('qa.programmatic'));
  assert.ok(!/\d+ RAILS · \d+ HARD/.test(r.text));
});

test('one unloaded panel does not borrow the seed while the rest are live', () => {
  const h = boot({ live: true, ls: CREDS });
  const failed = {
    data: null,
    lastUpdatedAt: null,
    error: new Error('GET /api/findings → 500'),
    stale: true,
  };
  const r = h.renderComponent('FindingsPanel', {
    findings: h.PX.base('findings'),
    fresh: failed,
    onOpen() {},
  });
  assert.match(r.text, /NO DATA — LOAD FAILED/);
  assert.match(r.text, /GET \/api\/findings → 500/);
  assert.ok(!r.text.includes('EMITTED'), 'no header count');
  assert.ok(!r.text.includes('Detail'), 'no drawer onto an empty record');
  assert.deepEqual(leaks(h, r), []);

  // Loaded → the panel renders the data it was given.
  const loaded = h.renderComponent('FindingsPanel', {
    findings: {
      findings: [],
      counts: { emitted: 7, pending: 2 },
    },
    fresh: { data: {}, lastUpdatedAt: Date.now(), error: null, stale: false },
    onOpen() {},
  });
  assert.match(loaded.text, /7 EMITTED · 2 PENDING/);
});

test('the inbox names reads that have not loaded instead of "inbox zero"', () => {
  const h = boot({ live: true, ls: CREDS });
  const never = { lastUpdatedAt: null, error: new Error('GET /a → 500') };
  const ok = { lastUpdatedAt: Date.now(), error: null };
  const props = (loads) => ({
    items: [],
    loads,
    filter: 'all',
    setFilter() {},
  });
  const part = h.renderComponent(
    'ActionInbox',
    props([
      ['approvals', never],
      ['gates', ok],
    ])
  );
  assert.match(part.text, /Not loaded: approvals/);
  assert.ok(!part.text.includes('Inbox zero'));

  const all = h.renderComponent(
    'ActionInbox',
    props([
      ['approvals', ok],
      ['gates', ok],
    ])
  );
  assert.match(all.text, /Inbox zero/, 'earned once every read has loaded');
});

test('drawers render the live-empty records without a seed value or a crash', () => {
  const h = boot({ live: true, ls: CREDS });
  const PX = h.PX;
  const svc = {
    name: 'ollama',
    host: true,
    port: 11434,
    sub: 'LLM runtime · host',
    status: 'off',
    metric: 'host · not scraped',
    img: '',
    uptime: '—',
    probe: '',
    cpu: null,
    mem: null,
  };
  const entities = [
    ['gpu', PX.base('gpu')],
    ['pipeline', PX.base('pipeline')],
    ['brain', PX.base('brain')],
    ['cost', PX.base('cost')],
    ['findings', PX.base('findings')],
    ['service', svc],
    ['kpi', PX.base('kpis')[0]],
  ];
  for (const [type, data] of entities) {
    const r = h.renderComponent('Drawer', {
      entity: { type, data },
      onClose() {},
      actions: {},
      schedule: PX.base('schedule'),
      spacingHours: null,
    });
    assert.deepEqual(leaks(h, r), [], `${type} drawer`);
    for (const fig of SEED_FIGURES) {
      assert.ok(!r.text.includes(fig), `${type} drawer shows ${fig}`);
    }
    assert.ok(
      !/\bNaN\b|undefined|null/.test(r.text),
      `${type} drawer: ${r.text.match(/.{0,30}(NaN|undefined|null).{0,30}/)}`
    );
  }
  // Unmeasured is a dash, not "0%" / "0 MB".
  const s = h.renderComponent('Drawer', {
    entity: { type: 'service', data: svc },
    onClose() {},
    actions: {},
    schedule: PX.base('schedule'),
    spacingHours: null,
  });
  assert.ok(!/\b0%|\b0 MB/.test(s.text));
});

test('PX.base: seed in mock, a numberless shape in live, loud on an unknown key', () => {
  const mock = boot({ live: false });
  for (const key of mock.PX.baseKeys) {
    assert.equal(mock.PX.base(key), mock.PX[key], `${key}: mock gets the seed`);
  }
  const live = boot({ live: true });
  assert.ok(live.PX.baseKeys.length >= 17);
  const numbers = [];
  const walk = (v, where) => {
    if (typeof v === 'number') numbers.push(where);
    else if (Array.isArray(v)) v.forEach((x, i) => walk(x, `${where}[${i}]`));
    else if (v && typeof v === 'object')
      Object.keys(v).forEach((k) => walk(v[k], `${where}.${k}`));
  };
  for (const key of live.PX.baseKeys) {
    const v = live.PX.base(key);
    assert.notEqual(v, live.PX[key], `${key}: live never gets the seed object`);
    walk(v, key);
  }
  assert.deepEqual(numbers, [], 'no number anywhere in a live-empty shape');
  // Config that IS kept: the graph_def node → block map, and KPI ids/labels.
  assert.equal(
    live.PX.base('pipeline').stages.length,
    live.PX.pipeline.stages.length
  );
  assert.ok(live.PX.base('pipeline').stages[0].nodes.length > 0);
  assert.equal(live.PX.base('kpis').length, live.PX.kpis.length);
  // A fresh copy per call: one caller's mutation cannot reach another.
  live.PX.base('inbox').push({ id: 'x' });
  assert.equal(live.PX.base('inbox').length, 0);
  assert.throws(() => live.PX.base('nope'), /no live-empty shape/);
  assert.throws(() => mock.PX.base('nope'), /no live-empty shape/);
});

test('banners are in the page flow and do not paint over the drawer', () => {
  // Found in a real browser, not by the harness (it has no layout): the
  // sign-in banner was first a fixed overlay hiding the topbar, then an
  // in-flow flex item that kept .connbanner's z-index 9999 and so covered
  // the drawer's close button. Both are CSS, so the CSS is what is pinned.
  const fs = require('node:fs');
  const path = require('node:path');
  const css = fs.readFileSync(
    path.join(__dirname, '..', '..', 'css', 'console.css'),
    'utf8'
  );
  const rule = (sel) => {
    const m = css.match(
      new RegExp(
        sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*\\{([^}]*)\\}'
      )
    );
    assert.ok(m, `console.css has a ${sel} rule`);
    return m[1];
  };
  const banner = rule('.bannerstack .connbanner');
  assert.match(banner, /position:\s*static/);
  assert.match(banner, /z-index:\s*auto/);
  assert.doesNotMatch(rule('.bannerstack'), /position:\s*fixed/);
  // …and the app renders them inside that stack, above the app grid.
  const r = boot({ live: true }).renderApp();
  const order = r.classes.split(/\s+/);
  assert.ok(order.indexOf('shell') < order.indexOf('bannerstack'));
  assert.ok(order.indexOf('bannerstack') < order.indexOf('app'));
});
