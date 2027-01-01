// Import, sync and restore on the phone (frontend/src/local/backup.js) on the real db.js and vault.js: all or nothing, and nothing the
// app changes meanwhile is lost. Run by tests/test_phone_vault.py, or: node --test tests/js/phone_import.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

globalThis.phone = { sealed: true, pc: null };
const stubs = {
  // only vault.js sees `sealed`: without it values are stored as they are
  vault: `export const isNative = globalThis.phone.sealed;
    export const Native = { dataKey: async () => ({ id: 'key1', key: '${Buffer.alloc(32, 1).toString('base64')}' }) };`,
  './fx': 'export const iso = (d) => d; export const rates = async () => ({ latest: () => null });',
  './net': `export const isNative = true; export const getJson = async () => { throw new Error('offline'); }; export const Native = {}; export const realFetch = null;
    export const pcSync = async ({ request }) => ({ body: JSON.stringify(await globalThis.phone.pc(JSON.parse(request))) });`,
  './market': 'export const liveQuote = async () => null; export const resolveSymbol = async (s) => s;',
  './yahoo': '',
  './quant': 'export const features = () => ({}); export const round = (v) => v;',
  './portfolio': `export const portfolioIntraday = 0, portfolioHistory = 0, pricedShare = 0, symbolCloses = 0, symbolBars = 0, courseFresh = 0;`,
};
registerHooks({
  resolve(spec, context, next) {
    const start = context.parentURL ? new URL(context.parentURL).search : '';
    if (spec === './net' && context.parentURL.includes('/vault.js')) return { url: `stub:vault${start}`, shortCircuit: true };
    if (spec in stubs) return { url: `stub:${spec}${start}`, shortCircuit: true };
    if (!spec.startsWith('.') || /\.\w+(\?|$)/.test(spec)) return next(spec, context);
    return next(`${spec}.js${start}`, context);      // ?n: another JS context on the same database
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5).split('?')[0]], shortCircuit: true };
    return next(url, /\/frontend\/.*\.js(\?|$)/.test(url) ? { ...context, format: 'module' } : context);
  },
});

/* IndexedDB as far as db.js uses it: one transaction after the other, abort undoes it. `left`: writes until Android ends the app,
 * which undoes the open transaction; from then on nothing works until boot(). */
let disk = new Map(), left = Infinity, dead = false, writes = 0, line = Promise.resolve();
globalThis.indexedDB = { open() {
  const req = {};
  setTimeout(() => { req.result = { transaction }; req.onsuccess(); });
  return req;
} };
function transaction() {
  const t = { error: null }, jobs = [];
  let over = false, before = null, end;
  const stop = () => { over = true; if (before) disk = before; end?.(); setTimeout(() => t.onabort()); };
  const ask = (fn, write) => {
    if (over) throw new Error('TransactionInactiveError');
    const r = {};
    jobs.push(() => {
      r.result = fn();
      if (write) { writes += 1; left -= 1; }
      if (left < 0) { dead = true; t.error = new Error('app ended'); stop(); } else r.onsuccess?.();
    });
    return r;
  };
  t.objectStore = () => ({
    get: (k) => ask(() => structuredClone(disk.get(k))),
    put: (v, k) => { const copy = structuredClone(v); return ask(() => { disk.set(k, copy); }, true); },
    delete: (k) => ask(() => { disk.delete(k); }, true),
    getAllKeys: () => ask(() => [...disk.keys()]),
  });
  t.abort = stop;
  const step = () => {
    if (over) return;
    if (dead) { t.error = new Error('app ended'); stop(); return; }
    if (jobs.length) { jobs.shift()(); setImmediate(step); } else { over = true; end(); t.oncomplete(); }
  };
  line = line.then(() => new Promise((done) => { end = done; if (over) { done(); return; } before = new Map(disk); setImmediate(step); }));
  return t;
}

let contexts = 0;
async function boot() {
  left = Infinity; dead = false;
  const n = ++contexts, at = (file) => import(`../../frontend/src/local/${file}.js?${n}`);
  return { db: await at('db'), BK: await at('backup'), W: await at('watchlists') };
}
const STATE = ['sync_logs', 'positions', 'transactions', 'settings', 'seq', 'alerts', 'watchlists', 'import_prev', 'pc_sync_state', 'local_depot_at'];
const state = async ({ db }) => Object.fromEntries(await Promise.all(STATE.map(async (k) => [k, await db.kvGet(k, null)])));

const NOW = Date.UTC(2026, 11, 28, 12), OLD = '2026-12-01T10:00:00.000Z';
const pos = (shares, extra) => ({ id: 1, broker: 'Beispielbank', isin: 'XX0000000001', name: 'Muster', shares, buy_price: 10, current_price: 11, ...extra });
const booking = (id, shares) => ({ id, broker: 'Beispielbank', isin: 'XX0000000001', type: 'BUY', shares, price: 10, date: `2026-01-0${id}`, order_no: `n${id}` });
const list = (id) => ({ id, name: id, updated_at: OLD, items: [] });
const before = () => ({ pc_link: { id: 'x' }, positions: [pos(1)], transactions: [booking(1, 1)], settings: { a: 'old', b: 'old' }, seq: { positions: 1, transactions: 1 }, sync_logs: [],
  alerts: [{ id: 1, key: 'k', created_at: OLD, active: 1, read: 0 }], watchlists: { lists: [list('mine')], removed: {} }, surprise_shown: {}, pc_sync_state: { stamp: 'old' }, local_depot_at: 500 });
const fromPc = () => ({ app: 'DepotLive', positions: [pos(3), pos(4, { id: 2, isin: 'XX0000000002' })], transactions: [booking(1, 1), booking(2, 2), booking(3, 4)],
  settings: { a: 'pc', b: 'pc' }, seq: { positions: 2, transactions: 3 }, alerts: [{ id: 1, key: 'k', created_at: OLD, active: 1, read: 0 }], watchlists: { lists: [list('pc')], removed: {} } });
const reply = () => ({ ok: true, stamp: 'new', depot_at: NOW / 1000, data: fromPc() });
const fill = () => { disk = new Map(Object.entries(structuredClone(before()))); };      // plain, as version 0.1.0 left it

const ownLocks = Object.getOwnPropertyDescriptor(navigator, 'locks');
const withoutLocks = (t) => {
  Object.defineProperty(navigator, 'locks', { value: undefined, configurable: true });
  t.after(() => { delete navigator.locks; if (ownLocks) Object.defineProperty(navigator, 'locks', ownLocks); });
};
beforeEach(() => { phone.pc = async () => reply(); fill(); });

for (const sealed of [true, false]) {
  const how = sealed ? 'encrypted' : 'not encrypted';
  const jobs = {
    'automatic sync': ({ BK }) => BK.autoSync('open'),
    'sync by hand': ({ BK }) => BK.syncWithPc(),
    'import of a file': ({ BK }) => BK.importData(fromPc()),
    restore: ({ BK }) => BK.restorePrevious(),
  };
  for (const [name, job] of Object.entries(jobs)) {
    test(`${name}, ${how}: ended after any write it is all old or all new`, async (t) => {
      t.mock.timers.enable({ apis: ['Date'], now: NOW });
      phone.sealed = sealed;
      const prepare = async () => { fill(); if (name === 'restore') await jobs['import of a file'](await boot()); };
      await prepare();
      const old = await state(await boot());
      writes = 0;
      assert.equal((await job(await boot())).success, true);
      assert.equal(disk.get('positions').fw_sealed, sealed ? 1 : undefined);
      const total = writes, fresh = await state(await boot());
      assert.notDeepEqual(fresh, old);
      assert.ok(total >= 5);
      for (let n = 0; n < total; n++) {
        await prepare();
        const app = await boot();
        left = n;
        await job(app).catch(() => {});
        assert.ok(dead);
        const again = await boot(), got = await state(again);
        assert.deepEqual(got, got.positions.length === fresh.positions.length ? fresh : old, `after write ${n}`);
        if (name === 'automatic sync' && got.pc_sync_state.stamp === 'old') {      // the next sync fetches everything once more
          await job(again);
          assert.deepEqual(await state(again), fresh);
        }
      }
    });
  }

  for (const locks of [true, false]) {
    test(`changes during a sync stay, ${how}, ${locks ? 'app and background worker' : 'one context without Web Locks'}`, { timeout: 60e3 }, async (t) => {
      phone.sealed = sealed;
      if (!locks) withoutLocks(t);
      for (const start of ['autoSync', 'syncWithPc']) {
        for (let wait = 0; wait < 24; wait += 3) {      // before, during and after the import
          fill();
          const worker = await boot(), app = locks ? await boot() : worker;
          let changes;
          phone.pc = async () => {
            changes = (async () => {
              for (let i = 0; i < wait; i++) await new Promise(setImmediate);
              await new Promise((done) => { setTimeout(done, 2); });
              await Promise.all([app.W.create('neu'), app.db.setSetting('b', 'app'), app.db.updatePositionPrices('XX0000000001', 99, 1, 1),
                app.db.kvUpdate('alerts', [], (l) => l.map((a) => ({ ...a, read: 1 }))), app.db.logSync('Beispielbank', 'ok')]);
            })();
            if (wait % 2) await changes;
            return reply();
          };
          const res = await worker.BK[start](start === 'autoSync' ? 'open' : {});
          assert.equal(res.imported, true, res.message);
          await changes;
          const got = await state(await boot());
          assert.deepEqual(got.watchlists.lists.map((l) => l.id).sort(), ['mine', 'neu', 'pc']);
          assert.deepEqual([got.settings.a, got.settings.b], ['pc', 'app']);
          assert.deepEqual(got.positions.map((p) => [p.shares, p.current_price]), [[3, 99], [4, 11]]);
          assert.equal(got.transactions.length, 3);
          assert.equal(got.alerts.length, 1);
          assert.equal(got.alerts[0].read, 1);
        }
      }
    });
  }
}

test('a booking stored while an import runs gets its own id, and neither waits for the other for ever', { timeout: 60e3 }, async () => {
  phone.sealed = true;
  for (let wait = 0; wait < 40; wait += 4) {
    fill();
    const worker = await boot(), app = await boot();
    const importing = worker.BK.importData(fromPc());
    for (let i = 0; i < wait; i++) await new Promise(setImmediate);
    await Promise.all([importing, app.db.addTransaction({ ...booking(9, 7), id: undefined }), app.db.savePosition({ broker: 'B', isin: 'XX0000000009', name: 'Neu', shares: 1 })]);
    const got = await state(await boot());
    for (const k of ['positions', 'transactions']) assert.equal(new Set(got[k].map((x) => x.id)).size, got[k].length);
    assert.ok(got.transactions.length === 3 || got.transactions.some((x) => x.order_no === 'n9'));
  }
});

test('a depot fetched on the phone while the PC answers is not replaced, not even by hand', async () => {
  phone.sealed = true;
  const app = await boot();
  phone.pc = async () => {
    await new Promise((done) => { setTimeout(done, 5); });
    await app.db.kvUpdate('local_depot_at', 0, () => Date.now());
    await app.db.addTransaction({ ...booking(9, 7), id: undefined });
    return reply();
  };
  await app.BK.syncWithPc();
  const got = await state(app);
  assert.deepEqual(got.transactions.map((x) => x.order_no), ['n1', 'n9']);
  assert.equal(got.positions[0].shares, 1);
  assert.equal(got.pc_sync_state.kept, true);
  assert.ok(got.local_depot_at > 500);
  assert.equal(got.settings.a, 'pc');
});

test('a refused or broken import changes nothing and holds no lock', async () => {
  phone.sealed = true;
  const { db, BK } = await boot();
  await assert.rejects(BK.importData({ ...fromPc(), positions: [] }));
  await assert.rejects(BK.importData({ ...fromPc(), positions: [null] }));
  await assert.rejects(BK.importData(null));
  await assert.rejects(BK.restorePrevious());
  await assert.rejects(db.kvReplace(['a'], () => ({ a: 1, positions: [] })), /not locked/);
  await assert.rejects(db.kvReplace(['a', 'b'], () => ({ a: 1, b: 10n })));      // cannot be encrypted
  assert.deepEqual(Object.fromEntries(disk), before());
  await db.kvReplace(['a', 'positions'], () => ({ a: 0, positions: undefined }));
  assert.deepEqual([await db.kvGet('a'), await db.kvGet('positions', 'none')], [0, 'none']);
  disk.set('data_key', { id: 'other' });
  await assert.rejects(db.kvReplace(['a'], () => ({ a: 1 })), { problem: 'lost' });
  assert.equal(await db.kvGet('a'), 0);
});
