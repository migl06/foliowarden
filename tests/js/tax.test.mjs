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

const TS = await import('../../frontend/src/local/taxSettings.js');

test('from the bookings, with the settings', async () => {
  const text = readFileSync(new URL('../tax_bookings.json', import.meta.url), 'utf8');
  const c = JSON.parse(text.replaceAll('{y}', year).replaceAll('{p}', year - 1));
  kv.set('transactions', c.transactions.map((x, id) => ({ id, broker: 'Musterbroker', ...x })));
  kv.set('positions', [{ id: 1, broker: 'Musterbroker', ...c.position }]);
  kv.set('settings', {});
  await TX.setTax({ country: 'de' });
  const summary = async (want) => assert.deepEqual(pick(await TX.taxSummary(), want), want);
  await summary(c.summary);
  assert.equal((await TX.taxYearly()).years.at(-1).tax_paid, 290.12);
  assert.deepEqual(pick(await TX.taxSimulate({ isin: 'XXA', shares: 5 }), c.sale), c.sale);
  await TX.setTax({ church: c.church.state });
  await summary({ estimated_tax_paid: c.church.estimated_tax_paid });
  await TX.setTax({ church: null, kinds: { XXE: 'stock' } });
  await summary(c.etf_as_share);
  await TX.setTax({ kinds: { XXE: null } });
  await summary(c.summary);
});

test('countries with the average price', async () => {
  const c = JSON.parse(readFileSync(new URL('../tax_bookings_average.json', import.meta.url), 'utf8').replaceAll('{y}', year));
  kv.set('transactions', [...c.transactions, c.later].map((x, id) => ({ id, ...x })));
  kv.set('positions', [{ id: 1, ...c.position }]);
  kv.set('settings', {});
  for (const [country, want] of Object.entries(c.countries)) {
    await TX.setTax({ country });
    assert.deepEqual(pick(await TX.taxSummary(), want.summary), want.summary, country);
    assert.deepEqual(pick(await TX.taxSimulate({ isin: 'XXA' }), want.sale), want.sale, country);
  }
  kv.set('positions', [{ id: 1, ...c.position, shares: 99 }]);
  assert.equal((await TX.taxSimulate({ isin: 'XXA' })).by_lots, false); // more held than bought
});

test('settings: the old allowance stays, wrong answers change nothing', async () => {
  kv.set('settings', { sparerpauschbetrag: '750.5' });
  assert.equal((await TX.setTax({ church: 'NW' })).allowance, 750.5);
  assert.equal((await TX.setTax({ sparerpauschbetrag: -5 })).sparerpauschbetrag, 0);
  const before = await TS.load();
  for (const wrong of [{ country: 'xx' }, { country: 'toString' }, { church: 'XX' }, { church: ['BY'] }, { allowance: 'viel' }, { allowance: NaN }, { kinds: { X: 'car' } }, { rate: {} }]) {
    await assert.rejects(TX.setTax(wrong), undefined, JSON.stringify(wrong));
    assert.deepEqual(await TS.load(), before);
  }
  for (const broken of ['', 'null', '[]', '{', '{"country":5,"kinds":[],"allowance":"x","church":{}}']) {
    kv.set('settings', { tax_config: broken });
    assert.deepEqual(await TS.load(), { country: null, church: null, rate: null, allowance: null, kinds: {} }, broken);
  }
});
