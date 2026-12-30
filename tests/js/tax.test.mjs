// Losses of earlier years on the phone (frontend/src/local/tax.js), with the cases of tests/tax_cases.json.
// Run by tests/test_tax.py, or: node --test tests/js/tax.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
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
const TX = await import('../../frontend/src/local/tax.js');
const CASES = JSON.parse(readFileSync(new URL('../tax_cases.json', import.meta.url), 'utf8'));
const year = new Date().getFullYear();
const pick = (got, want) => Object.fromEntries(Object.keys(want).map((k) => [k, got[k]]));

for (const c of CASES) {
  test(c.what, async () => {
    let id = 0;
    const book = (isin, type, total, y) => ({ id: ++id, broker: 'Musterbroker', isin, name: isin, type, shares: 1, price: total, total_amount: total, fees: 0, taxes: 0, date: `${y}-01-01` });
    kv.set('transactions', [...c.sales.flatMap(([ago, profit], i) => [book(`XXT${i}`, 'BUY', 2e7, year - ago), book(`XXT${i}`, 'SELL', 2e7 + profit, year - ago)]),
      book('XXNONE', 'SELL', 500, year)]); // no purchase known: counts for nothing
    kv.set('positions', [{ id: 1, broker: 'Musterbroker', isin: 'XXPOS', name: 'P', shares: 100, buy_price: 10, current_price: 40 }]);
    kv.set('settings', { sparerpauschbetrag: String(c.allowance) });
    const got = await TX.taxSummary();
    assert.deepEqual(pick(got, c.want), c.want);
    const row = (await TX.taxYearly()).years.find((y) => y.year === String(year));
    assert.equal(row?.tax_due ?? 0, got.estimated_tax_paid); // a year without a sale has no row
    assert.deepEqual(pick(await TX.taxSimulate({ isin: 'XXPOS' }), c.sale), c.sale);
  });
}
