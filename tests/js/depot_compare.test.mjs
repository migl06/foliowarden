// The comparison of the depots (frontend/src/depots.js) with invented series that start on different days.
// Run by tests/test_depot_marks.py, or: node --test tests/js/depot_compare.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { askedDepots, commonStart, compareDepots, kindOf, windowReturn } from '../../frontend/src/depots.js';

const db = `export const getSettings = async () => globalThis.settings;
  export const setSetting = async (k, v) => { globalThis.settings[k] = v; };`;
registerHooks({
  resolve: (spec, context, next) => (spec === './db' ? { url: 'stub:db', shortCircuit: true } : next(spec, context)),
  load(url, context, next) {
    if (url === 'stub:db') return { format: 'module', source: db, shortCircuit: true };
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});
globalThis.settings = {};
const M = await import('../../frontend/src/local/depotMarks.js');

test('the phone keeps only known depots and kinds', async () => {
  assert.deepEqual((await M.view()).marks, {});
  const saved = await M.save({ ki: 'real', real: 'x', other: 'sim' });
  assert.deepEqual(saved.marks, { ki: 'real' });
  assert.ok(saved.updated_at.endsWith('Z'));
  assert.equal((await M.raw()).updated_at, saved.updated_at);
});

const series = (rows) => rows.map(([date, twr, benchmark]) => ({ date, twr, benchmark }));
const real = series([['2025-01-10', 0], ['2025-03-01', 10], ['2025-04-01', 32], ['2025-05-01', 21]]);
const ki = series([['2025-03-01', 2, 100], ['2025-04-01', 4, 110], ['2025-05-01', 8, 121]]);
const live = series([['2025-04-01', 5, 200], ['2025-05-01', 10, 220]]);
const all = [{ id: 'real', points: real }, { id: 'ki', points: ki }, { id: 'live', points: live }];
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);
const ret = (res, id) => res.rows.find((r) => r.id === id).r.ret;

test('the common period starts with the youngest depot', () => {
  const res = compareDepots(all, 'SIM');
  assert.equal(res.from, '2025-04-01');
  near(ret(res, 'real'), (1.21 / 1.10 - 1) * 100);   // against the last day before the common start
  near(ret(res, 'ki'), (1.08 / 1.02 - 1) * 100);
  near(ret(res, 'live'), 10);                        // the youngest: since its start
  assert.equal(res.index.source, 'ki');              // the longest series with the index
  near(res.index.r.ret, (121 / 100 - 1) * 100);
});

test('a single depot: its own start; a depot without data is not there', () => {
  const res = compareDepots([{ id: 'real', points: real }, { id: 'ki', points: [] }], 'SIM');
  assert.equal(res.from, '2025-01-10');
  assert.deepEqual(res.rows.map((r) => r.id), ['real']);
  near(ret(res, 'real'), 21);
  assert.equal(res.index, null);
  assert.equal(compareDepots([{ id: 'real', points: [] }], 'SIM'), null);
});

test('fixed periods count back from the newest day', () => {
  const res = compareDepots(all, '1M');
  assert.equal(res.from, '2025-04-01');
  assert.equal(compareDepots(all, '3M').from, '2025-02-01');
  near(windowReturn(live, '2025-02-01').ret, 10);
  assert.equal(commonStart([real, [], ki]), '2025-03-01');
});

test('marks: the default follows the depot, the choice of the user wins', () => {
  assert.deepEqual(['real', 'ki', 'regel', 'live'].map((d) => kindOf(undefined, d)), ['real', 'sim', 'sim', 'real']);
  assert.equal(kindOf({ live: 'sim' }, 'live'), 'sim');
  assert.equal(kindOf({ ki: 'nonsense' }, 'ki'), 'sim');
  assert.deepEqual(askedDepots({ ki: true }).map((d) => d.id), ['real', 'ki', 'regel']);
  assert.deepEqual(askedDepots({ live: true }).map((d) => d.id), ['real', 'ki', 'regel', 'live']);
});
