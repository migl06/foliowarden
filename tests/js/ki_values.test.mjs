// The AI cards' values on the phone (frontend/src/local/kiValues.js), through the real sync of backup.js.
// Run by tests/test_ki_phone.py, or: node --test tests/js/ki_values.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `const m = globalThis.store;
    export const kvGet = async (k, d = null) => (m.has(k) ? structuredClone(m.get(k)) : d);
    export const kvSet = async (k, v) => { if (k === globalThis.full) throw new Error('disk full'); m.set(k, structuredClone(v)); };
    export const kvDel = async (k) => { m.delete(k); };
    export const kvReplace = async (keys, make) => { for (const [k, v] of Object.entries(await make())) if (v === undefined) m.delete(k); else m.set(k, structuredClone(v)); };
    export const txDateKey = (d) => d;`,
  './net': `export const isNative = true; export const Native = {};
    export const pcSync = async (args) => { globalThis.asked = JSON.parse(args.request); return { body: JSON.stringify(globalThis.reply) }; };`,
  './watchlists': 'export const merge = (a, b) => b;',
  './alertRules': 'export const merge = (a, b) => b;',
  './notify': 'export const raw = async () => null; export const deliver = async () => {};',
  './surprise': 'export const raw = async () => null; export const events = async () => ({}); export const receive = async () => {}; export const migrate = async () => {};',
  './depotMarks': 'export const raw = async () => null;',
  './currency': "export const KEY = 'currency_config'; export const raw = async () => null;",
  './comparisons': 'export const raw = async () => null;',
};
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs) return { url: `stub:${spec}`, shortCircuit: true };
    return next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});
globalThis.store = new Map();
const BK = await import('../../frontend/src/local/backup.js');
const KI = await import('../../frontend/src/local/kiValues.js');

const def = (title) => ({ title, kind: 'bar', filters: [{ field: 'a', op: '>' }] });
const value = (v) => ({ columns: [{ key: 'a' }], rows: [{ a: v }], note: '' });
const entry = (title, v, saved_at = 1000) => ({ card: def(title), saved_at, value: v });
const part = (hash, ...cards) => ({ hash, saved_at: 5000, late: cards.some((c) => c.value?.late), cards });
const packed = (ki_values) => ({ ok: true, stamp: 's', depot_at: 1, data: { app: 'DepotLive', positions: [], transactions: [], settings: {} }, ...(ki_values && { ki_values }) });
const sync = (reply) => { globalThis.reply = reply; return BK.autoSync('open'); };
const show = async (title) => (await KI.data([{ ...def(title), id: 'x' }])).x;

beforeEach(() => { store.clear(); store.set('pc_link', { id: 'x' }); globalThis.full = null; });

test('a card gets its own value, wherever it sits and in whatever order its settings are', async () => {
  await sync(packed(part('h', entry('one', value(1)), entry('two', value(2)))));
  const { title, kind, filters } = def('two');
  const got = await KI.data([{ id: 'k9', filters: [{ op: '>', field: 'a' }], kind, title, width: 4, group: 'g' }, { ...def('three'), id: 'k1' }]);
  assert.deepEqual(got.k9, { ...value(2), saved_at: 1000 });
  assert.deepEqual(got.k1, { missing: true });       // changed on the PC since, or never sent
});

test('an older PC sends no values: the sync works, the cards say so', async () => {
  assert.equal((await sync(packed())).imported, true);
  assert.deepEqual(await show('one'), { missing: true });
  assert.equal((await sync({ ok: true, unchanged: true, stamp: 's' })).ki_values, false);
  assert.deepEqual(asked.ki_values, { hash: null, saved_at: null, late: false });
});

test('new values without a new depot, or only their time', async () => {
  await sync(packed(part('h', entry('one', value(1)))));
  const r = await sync({ ok: true, unchanged: true, stamp: 's', ki_values: { hash: 'h', saved_at: 9000, late: false, times: [8000] } });
  assert.deepEqual([asked.ki_values.hash, r.ki_values], ['h', true]);
  assert.deepEqual(await show('one'), { ...value(1), saved_at: 8000 });
  await sync({ ok: true, unchanged: true, stamp: 's', ki_values: { hash: 'other', saved_at: 9500, late: false, times: [9500] } });
  assert.equal((await show('one')).saved_at, 8000);   // belongs to values this phone does not have
  await sync({ ok: true, unchanged: true, stamp: 's', ki_values: part('i', entry('one', value(3), 9900)) });
  assert.deepEqual(await show('one'), { ...value(3), saved_at: 9900 });
});

test('a card the PC did not finish keeps its older value and time, a real error replaces it', async () => {
  await sync(packed(part('h', entry('one', value(1)))));
  const late = { error: 'too slow', late: true };
  await sync(packed(part('i', entry('one', late, 7000), entry('two', late, 7000))));
  assert.deepEqual(await show('one'), { ...value(1), saved_at: 1000 });
  assert.equal((await show('two')).error, 'too slow');
  await sync({ ok: true, unchanged: true, stamp: 's', ki_values: { hash: 'i', saved_at: 9000, late: true, times: [null, null] } });
  assert.equal(asked.ki_values.late, true);
  assert.equal((await show('one')).saved_at, 1000);
  await sync(packed(part('j', entry('one', { error: 'gone' }))));
  assert.equal((await show('one')).error, 'gone');
});

test('broken values or a full storage do not break the sync', async () => {
  for (const bad of ['x', [], { cards: 5 }, { times: [1] }, { hash: 'h', cards: [null, 7, { card: null, value: { rows: 1 } }, entry('one', { rows: [] })] }]) {
    assert.equal((await sync(packed(bad))).imported, true);
    assert.deepEqual(await show('one'), { missing: true });
  }
  assert.deepEqual(await KI.data(null), {});
  globalThis.full = 'ki_values';
  assert.equal((await sync(packed(part('h', entry('one', value(1)))))).success, true);
  assert.equal(store.get('pc_sync_state').stamp, 's');
});
