'use strict';

// Host-process liveness in serviceHealth().
//
// A host process (ollama at :11434) has no container and so no cAdvisor
// series. serviceHealth() used to return a flat `off` / 'host · not scraped'
// for those rows — correct in that it fabricated nothing, but it meant the
// runtime every LLM call in the pipeline goes through rendered permanently
// dark on the Services page and the System Map, whether it was serving or
// stopped. The brain daemon has probed it on every 5-minute cycle all along;
// GET /api/services/host-health is the read side that was missing.
//
// The rule these tests exist to hold: `stale` and `unknown` must stay NEUTRAL,
// never green. The probe row is ON CONFLICT DO UPDATE, so it outlives its
// writer — rendering its last value as current would turn a stopped brain
// daemon into a permanently healthy Ollama, which is worse than the dark node
// it replaced.
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadApiWithRecorder } = require('./contracts/contract-runtime.js');

const OPTS = { preload: ['data.js'] };

function responder(hostServices, opts = {}) {
  return ({ url }) => {
    if (url.includes('/api/services/host-health')) {
      if (opts.hostHealthFails) return { status: 500 };
      return { payload: { services: hostServices, staleness_seconds: 900 } };
    }
    if (url.includes('/api/health')) return { payload: { ok: true } };
    // No cAdvisor data unless a test asks for some — container rows aren't
    // what most of these are about.
    const q = new URL(url, 'http://local').searchParams.get('query') || '';
    const present = q.startsWith('time() - container_last_seen')
      ? opts.present || []
      : [];
    return {
      payload: {
        data: {
          result: present.map((name) => ({
            metric: { name },
            value: [0, '5'],
          })),
        },
      },
    };
  };
}

async function ollamaRow(hostServices, opts) {
  const { api } = loadApiWithRecorder(responder(hostServices, opts), {}, OPTS);
  const rows = await api.serviceHealth();
  return rows.find((r) => r.name === 'ollama');
}

test('a live host probe lights the row up with its detail', async () => {
  const row = await ollamaRow({
    ollama: {
      status: 'ok',
      detail: '13 models',
      probe: 'ollama_models',
      age_seconds: 41,
    },
  });
  assert.equal(row.status, 'ok');
  assert.match(row.metric, /13 models/);
  assert.match(row.metric, /41s ago/, 'the reading carries its own age');
});

test('a failing host probe reports down', async () => {
  const row = await ollamaRow({
    ollama: {
      status: 'err',
      detail: 'Ollama unreachable: connection refused',
      probe: 'ollama_models',
      age_seconds: 12,
    },
  });
  assert.equal(row.status, 'err');
  assert.match(row.metric, /unreachable/);
});

test('a STALE probe is neutral, never healthy', async () => {
  // The load-bearing case: the brain daemon stopped, the row froze at ok.
  const row = await ollamaRow({
    ollama: {
      status: 'stale',
      detail: '13 models',
      probe: 'ollama_models',
      age_seconds: 4200,
    },
  });
  assert.notEqual(row.status, 'ok', 'a frozen row must not read as up');
  assert.equal(row.status, 'off');
  assert.match(row.metric, /stale/);
  assert.match(
    row.metric,
    /70m ago/,
    'says how long ago, so staleness is legible rather than just labelled'
  );
});

test('a never-probed host says so rather than going green or red', async () => {
  const row = await ollamaRow({
    ollama: {
      status: 'unknown',
      detail: '',
      probe: 'ollama_models',
      age_seconds: null,
    },
  });
  assert.equal(row.status, 'off');
  assert.match(row.metric, /never probed/);
});

test('an unreachable host-health endpoint falls back, it does not fabricate', async () => {
  const row = await ollamaRow({}, { hostHealthFails: true });
  assert.equal(row.status, 'off');
  assert.equal(row.metric, 'host · not scraped');
});

test('a host row the endpoint does not cover keeps the honest fallback', async () => {
  const row = await ollamaRow({ 'some-other-host-thing': { status: 'ok' } });
  assert.equal(row.status, 'off');
  assert.equal(row.metric, 'host · not scraped');
});

test('host rows are still never given a cAdvisor-derived status', async () => {
  // Regression guard: the host branch must return before the container path,
  // or a host row would read `down` off a missing container series.
  const row = await ollamaRow({
    ollama: {
      status: 'ok',
      detail: '2 models',
      probe: 'ollama_models',
      age_seconds: 5,
    },
  });
  assert.equal(row.status, 'ok');
  assert.ok(!/down/.test(row.metric));
});

test('container rows are untouched by the host-health overlay', async () => {
  const { api } = loadApiWithRecorder(
    responder(
      { ollama: { status: 'ok', detail: 'x', age_seconds: 1 } },
      { present: ['poindexter-loki'] }
    ),
    {},
    OPTS
  );
  const rows = await api.serviceHealth();
  const worker = rows.find((r) => r.container === 'poindexter-worker');
  // cAdvisor reports others but not this one, so the container path says down.
  assert.equal(worker.status, 'err');
  assert.equal(worker.metric, 'down');
});

// ── a host service the roster does not declare (2026-09-20) ───────────────
//
// An install that pins its judge to a second Ollama (":11434 all-GPU + :11435
// vision-pinned") was running the model that grades every article behind no
// probe at all. The endpoint only reports host services that exist on THIS
// install, so the console can surface one it has no roster entry for — and an
// install without a second endpoint gets no row rather than a grey placeholder.

test('a host service absent from the roster still surfaces', async () => {
  const { api } = loadApiWithRecorder(
    responder({
      ollama: {
        status: 'ok',
        detail: '13 models',
        age_seconds: 5,
        label: 'LLM runtime · host',
      },
      'ollama-vision': {
        status: 'ok',
        detail: '1 model',
        age_seconds: 7,
        label: 'vision/judge runtime · host',
      },
    }),
    {},
    OPTS
  );
  const rows = await api.serviceHealth();
  const vision = rows.find((r) => r.name === 'ollama-vision');
  assert.ok(vision, 'a configured second Ollama must appear');
  assert.equal(vision.status, 'ok');
  assert.match(vision.metric, /1 model/);
  assert.equal(vision.host, true, 'it is a host process, not a container');
  assert.equal(
    vision.sub,
    'vision/judge runtime · host',
    'uses the served label'
  );
  assert.equal(vision.discovered, true);
});

test('an install with no second endpoint gets no row for it', async () => {
  const rows = await (async () => {
    const { api } = loadApiWithRecorder(
      responder({
        ollama: { status: 'ok', detail: '13 models', age_seconds: 5 },
      }),
      {},
      OPTS
    );
    return api.serviceHealth();
  })();
  assert.equal(
    rows.find((r) => r.name === 'ollama-vision'),
    undefined,
    'omitted, not rendered grey'
  );
});

test('a discovered host service is never given a container status', async () => {
  // It has no container, so the cAdvisor path must not claim it is down.
  const { api } = loadApiWithRecorder(
    responder({
      'ollama-vision': {
        status: 'err',
        detail: 'connection refused',
        age_seconds: 9,
      },
    }),
    {},
    OPTS
  );
  const rows = await api.serviceHealth();
  const vision = rows.find((r) => r.name === 'ollama-vision');
  assert.equal(vision.status, 'err');
  assert.match(
    vision.metric,
    /refused/,
    'the probe reason survives, not "down"'
  );
  assert.equal(vision.container, null);
});
