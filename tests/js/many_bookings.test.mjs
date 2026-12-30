// Whatever calculates on the phone reads every booking (frontend/src/local/): 6000 invented ones through the real db.js.
// Run by tests/test_many_bookings.py, or: node --test tests/js/many_bookings.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

// just enough IndexedDB for db.js to read one stored list
const kv = new Map();
const later = (result) => { const r = {}; setImmediate(() => { r.result = result(); r.onsuccess?.(); }); return r; };
const store = { get: (k) => later(() => structuredClone(kv.get(k))), put: (v, k) => later(() => kv.set(k, v) && k) };
globalThis.indexedDB = { open: () => later(() => ({ transaction: () => { const t = { objectStore: () => store }; setTimeout(() => t.oncomplete(), 5); return t; } })) };

const stubs = {
  './vault': 'export const onPhone = () => false, isSealed = () => false, dataKey = null, newDataKey = null, seal = null, unseal = null; export class DataKeyError extends Error {}',
  './net': 'export const getJson = null, getText = null, httpGet = null, isNative = false, Native = {}, realFetch = null;',
};
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs) return { url: `stub:${spec}`, shortCircuit: true };
    return next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    if (url.endsWith('.json')) return next(url, { ...context, format: 'json', importAttributes: { type: 'json' } });
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});
const db = await import('../../frontend/src/local/db.js');
const P = await import('../../frontend/src/local/portfolio.js');
const { localDay, sharesBoughtToday } = await import('../../frontend/src/local/trades.js');

const today = localDay();
const booking = (id, isin, type, shares, price, date) => ({ id, broker: 'Musterbroker', isin, name: isin, type, shares, price, total_amount: shares * price, fees: 0, taxes: 0, date });
const rows = [booking(0, 'XXOLD', 'BUY', 10, 100, '2019-01-02')];
for (let i = 0; i < 6000; i++) rows.push(booking(i + 1, `XXF${i % 20}`, Math.floor(i / 20) % 2 ? 'SELL' : 'BUY', 1, 10, `${2020 + Math.floor(i / 1200)}-03-02`));
rows.push(booking(7000, 'XXOLD', 'SELL', 10, 150, today));
for (let i = 0; i < 600; i++) rows.push(booking(8000 + i, 'XXDAY', 'BUY', 1, 20, today));
kv.set('transactions', rows);

test('calculations reach the oldest purchase', async (t) => {
  const began = performance.now();
  const [old] = (await P.closedTrades()).closed_trades.filter((c) => c.isin === 'XXOLD');
  t.diagnostic(`closed trades: ${Math.round(performance.now() - began)} ms`);
  assert.deepEqual([old.buy_price, old.realized_profit], [100, 500]);
  assert.deepEqual(sharesBoughtToday(await db.getTransactions(null, null))({ isin: 'XXDAY', name: 'XXDAY' }), { shares: 600, amount: 12000 });
  assert.deepEqual(await P.openLotCostBasis('XXDAY'), [600, 20]);
});

test('the list keeps its default; null means all', async () => {
  assert.equal((await db.getTransactions()).length, 500);
  assert.equal((await db.getTransactions(null, null)).length, rows.length);
  assert.deepEqual(await db.getTransactions('Keiner', null), []);
});
