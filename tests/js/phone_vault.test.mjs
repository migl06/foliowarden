// The encrypted storage of the phone (frontend/src/local/db.js, vault.js) with a small IndexedDB in memory and a stand-in for the
// native key. Run by tests/test_phone_vault.py, or: node --test tests/js/phone_vault.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

globalThis.phone = { app: true, answer: null, resets: 0 };
const net = `export const isNative = globalThis.phone.app;
  export const getJson = async () => { throw new Error('offline'); };
  export const Native = { dataKey: async () => globalThis.phone.answer(), resetDataKey: async () => globalThis.phone.reset() };`;
registerHooks({
  resolve(spec, context, next) {
    if (spec === './net') return { url: `stub:net${new URL(context.parentURL).search}`, shortCircuit: true };
    if (!spec.startsWith('.') || /\.\w+(\?|$)/.test(spec)) return next(spec, context);
    return next(`${spec}.js${new URL(context.parentURL).search}`, context);      // ?n: the app after a new start
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: net, shortCircuit: true };
    return next(url, /\/frontend\/.*\.js(\?|$)/.test(url) ? { ...context, format: 'module' } : context);
  },
});

/* IndexedDB as far as db.js uses it: requests in order, a transaction ends when nothing is left to do, abort undoes it. */
let disk = new Map();
globalThis.indexedDB = { open() {
  const req = {};
  setTimeout(() => { req.result = { transaction }; req.onsuccess(); });
  return req;
} };
function transaction() {
  const t = { error: null }, before = new Map(disk), jobs = [];
  let over = false;
  const ask = (fn) => {
    if (over) throw new Error('TransactionInactiveError');
    const r = {};
    jobs.push(() => { r.result = fn(); r.onsuccess?.(); });
    return r;
  };
  t.objectStore = () => ({
    get: (k) => ask(() => structuredClone(disk.get(k))),
    put: (v, k) => { const copy = structuredClone(v); return ask(() => { disk.set(k, copy); return k; }); },
    delete: (k) => ask(() => { disk.delete(k); }),
    getAllKeys: () => ask(() => [...disk.keys()]),
  });
  t.abort = () => { over = true; disk = before; setTimeout(() => t.onabort()); };
  const step = () => {
    if (over) return;
    if (jobs.length) { jobs.shift()(); setTimeout(step); } else { over = true; t.oncomplete(); }
  };
  setTimeout(step);
  return t;
}

const key = (n) => ({ id: `key${n}`, key: Buffer.alloc(32, n).toString('base64') });
let starts = 0;
const start = () => import(`../../frontend/src/local/db.js?${++starts}`);
const raw = (v) => Buffer.from(v.data).toString('latin1');

beforeEach(() => {
  disk = new Map();
  phone.app = true;
  phone.answer = () => key(1);
  phone.reset = () => { phone.answer = () => key(2); };
  delete globalThis.window;
});

test('values are stored encrypted and read again after a new start', async () => {
  let db = await start();
  assert.equal(await db.dataProblem(), null);
  await db.savePosition({ isin: 'XX0000000001', broker: 'Musterbank', name: 'Muster', shares: 3 });
  await db.setSetting('sprache', 'ä€😀');
  for (const [k, v] of disk) {
    if (k === 'data_key') { assert.deepEqual(v, { id: 'key1' }); continue; }
    assert.equal(v.fw_sealed, 1);
    assert.ok(!raw(v).includes('Muster'));
  }
  db = await start();
  assert.equal((await db.getPositions())[0].name, 'Muster');
  assert.equal(await db.getSetting('sprache'), 'ä€😀');
  assert.deepEqual((await db.kvKeys()).sort(), ['positions', 'seq', 'settings']);
  await db.kvDel('settings');
  assert.deepEqual(await db.getSettings(), {});
});

test('older values stay readable and are encrypted with the next write', async () => {
  disk.set('settings', { a: '1' }).set('positions', [{ id: 4, name: 'Alt', broker: 'B', isin: 'X' }]);
  const db = await start();
  assert.equal(await db.getSetting('a'), '1');
  assert.equal(disk.get('settings').fw_sealed, undefined);
  await db.setSetting('b', 2);
  assert.equal(disk.get('settings').fw_sealed, 1);
  assert.deepEqual(await db.getSettings(), { a: '1', b: '2' });
  assert.equal((await db.getPositions())[0].name, 'Alt');
  assert.equal(disk.get('positions').fw_sealed, undefined);
});

test('writes keep their order, reads see them, and later changes to the object do not count', async () => {
  const db = await start();
  const big = { n: 'x'.repeat(2e6) };
  const first = db.kvSet('k', big);
  big.n = 'changed';
  const read = db.kvGet('k');
  const second = db.kvSet('k', 'last');
  assert.equal((await read).n?.length ?? 'last', 2e6);
  await Promise.all([first, second]);
  assert.equal(await db.kvGet('k'), 'last');
  db.kvSet('k', 'again');
  await db.kvDel('k');
  assert.equal(await db.kvGet('k', 'none'), 'none');
  await Promise.all(Array.from({ length: 20 }, () => db.kvUpdate('n', 0, (n) => n + 1)));
  assert.equal(await db.kvGet('n'), 20);
  for (const v of [null, false, 0, '', []]) { await db.kvSet('v', v); assert.deepEqual(await db.kvGet('v', 'def'), v); }
});

test('without the key nothing is written unencrypted, and it works again once the key store answers', async () => {
  disk.set('settings', { a: '1' });
  phone.answer = () => ({ problem: 'unavailable' });
  const db = await start();
  assert.equal(await db.dataProblem(), 'unavailable');
  await assert.rejects(db.setSetting('b', 1), { problem: 'unavailable' });
  assert.deepEqual([...disk], [['settings', { a: '1' }]]);
  phone.answer = () => { throw new Error('bridge'); };
  assert.equal(await db.dataProblem(), 'unavailable');
  phone.answer = () => key(1);
  assert.equal(await db.dataProblem(), null);
  await db.setSetting('b', 1);
  assert.deepEqual(await db.getSettings(), { a: '1', b: '1' });
});

test('a lost key changes nothing until the user starts over', async () => {
  let db = await start();
  disk.set('transactions', [{ id: 7 }]).set('pc_link', { id: 'x' });      // not yet encrypted
  await db.kvSet('positions', [{ id: 3 }]);
  await db.kvSet('seq', { transactions: 7 });
  await db.kvSet('pc_sync_state', { stamp: 'a' });
  const before = structuredClone([...disk]);

  phone.answer = () => ({ problem: 'lost' });
  db = await start();
  assert.equal(await db.dataProblem(), 'lost');
  await assert.rejects(db.kvGet('positions'), { problem: 'lost' });
  phone.answer = () => key(2);      // a new key, for example on a new phone that got only the database
  db = await start();
  assert.equal(await db.dataProblem(), 'lost');
  await assert.rejects(db.kvGet('positions'), { problem: 'lost' });
  await assert.rejects(db.kvSet('other', 1), { problem: 'lost' });
  assert.deepEqual([...disk], before);

  await db.startOver();
  assert.deepEqual([...disk.keys()].sort(), ['seq', 'transactions']);
  db = await start();
  assert.equal(await db.dataProblem(), null);
  assert.equal(await db.kvGet('pc_link'), null);
  assert.deepEqual(await db.kvGet('seq'), { transactions: 7 });
  await db.kvSet('positions', []);
  assert.equal(disk.get('data_key').id, 'key2');
});

test('a changed or exchanged value does not open', async () => {
  const db = await start();
  await db.kvSet('a', 1);
  await db.kvSet('b', 2);
  disk.set('a', disk.get('b'));
  await assert.rejects(db.kvGet('a'));
  new Uint8Array(disk.get('b').data)[0] ^= 1;
  await assert.rejects(db.kvGet('b'));
});

test('the background run gets the key through its own bridge', async () => {
  phone.app = false;
  phone.answer = () => { throw new Error('not this way'); };
  globalThis.window = { DepotBg: { dataKey: () => JSON.stringify(key(1)) } };
  const db = await start();
  assert.equal(await db.dataProblem(), null);
  await db.kvSet('a', { x: 1 });
  assert.equal(disk.get('a').fw_sealed, 1);
  assert.deepEqual(await db.kvGet('a'), { x: 1 });
});

test('in a browser on the PC nothing changes', async () => {
  phone.app = false;
  phone.answer = () => { throw new Error('no key here'); };
  const db = await start();
  assert.equal(await db.dataProblem(), null);
  await db.kvSet('a', { x: 1 });
  assert.deepEqual([...disk], [['a', { x: 1 }]]);
  assert.deepEqual(await db.kvGet('a'), { x: 1 });
});
