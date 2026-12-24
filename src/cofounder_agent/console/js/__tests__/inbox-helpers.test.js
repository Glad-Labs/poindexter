'use strict';

// "Needs you" is fed by four loaders on their own timers. The approvals one
// used to replace the whole list, so media, social and gate cards vanished on
// page load and every five minutes until their next poll (2026-12-24).

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const JS = path.join(__dirname, '..');
const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');

function load() {
  const sandbox = {};
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(read('inbox-helpers.js'), sandbox);
  return sandbox.PXInbox;
}

const ids = (list) => Array.from(list, (i) => i.id);
const row = (kind, id) => ({ kind, id });

test('a loader leaves the other kinds alone', () => {
  const { replaceKind } = load();
  const list = [row('approve', 'a1'), row('media', 'm1'), row('social', 's1')];
  assert.deepEqual(ids(replaceKind(list, 'approve', [row('approve', 'a2')])), [
    'a2',
    'm1',
    's1',
  ]);
});

test('an empty reload clears its own kind only', () => {
  const { replaceKind } = load();
  const list = [row('approve', 'a1'), row('media', 'm1')];
  assert.deepEqual(ids(replaceKind(list, 'approve', [])), ['m1']);
});

test('the order does not depend on which loader answered last', () => {
  const { replaceKind } = load();
  const loads = [
    ['approve', [row('approve', 'a1'), row('approve', 'a2')]],
    ['media', [row('media', 'm1')]],
    ['social', [row('social', 's1')]],
    ['gate', [row('gate', 'g1')]],
  ];
  const run = (order) =>
    ids(order.reduce((l, n) => replaceKind(l, ...loads[n]), []));
  const want = ['g1', 'a1', 'a2', 'm1', 's1'];
  assert.deepEqual(run([0, 1, 2, 3]), want);
  assert.deepEqual(run([3, 2, 1, 0]), want);
  assert.deepEqual(run([1, 3, 0, 2]), want);
});

test('missing lists read as empty', () => {
  const { replaceKind } = load();
  assert.deepEqual(ids(replaceKind(undefined, 'media', undefined)), []);
});

test('no loader sets the whole inbox', () => {
  // Allowed: an updater function, or restoring a snapshot (`prev`) when an
  // optimistic action failed.
  const calls = [...read('app.jsx').matchAll(/setInbox\(\s*([^\n]*)/g)].map(
    (m) => m[1]
  );
  assert.ok(calls.length >= 10, `only ${calls.length} setInbox calls found`);
  const whole = calls.filter(
    (arg) => !/^(prev\)|\(?(prev|x|rows)\)? =>)/.test(arg)
  );
  assert.deepEqual(whole, []);
});

test('the page loads the helper before the app', () => {
  const html = fs.readFileSync(path.join(JS, '..', 'index.html'), 'utf8');
  const helper = html.indexOf('js/inbox-helpers.js');
  assert.ok(helper > 0 && helper < html.indexOf('js/app.jsx'));
});
