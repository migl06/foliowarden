// Tax in the currency of its rules on the phone (frontend/src/local/tax.js): the same answers as the PC, whatever currency is shown.
// Run by tests/test_tax_currency.py, which writes the case.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `const m = globalThis.store;
    export const kvGet = async (k, d = null) => (m.has(k) ? structuredClone(m.get(k)) : d);
    export const kvSet = async (k, v) => { m.set(k, structuredClone(v)); };
    export const kvUpdate = async (k, d, fn) => { const v = await fn(await kvGet(k, d)); await kvSet(k, v); return v; };
    export const getSettings = async () => kvGet('settings', {});
    export const getSetting = async (k, d = null) => (await getSettings())[k] ?? d;
    export const setSettings = async (v) => kvSet('settings', { ...(await getSettings()), ...v });
    export const setSetting = async (k, v) => setSettings({ [k]: v });
    export const getPositions = async () => kvGet('positions', []);
    export const getTransactions = async () => kvGet('transactions', []);
    export const addTransaction = null, clearAllPositions = null, savePosition = null, updatePositionPrices = null, txDateKey = (d) => d;`,
  './net': 'const no = async () => { throw new Error("offline"); }; export const getJson = no, getText = no, httpGet = no, realFetch = no, isNative = false, Native = {};',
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
globalThis.store = new Map();
const { store } = globalThis;
const TX = await import('../../frontend/src/local/tax.js');
const TS = await import('../../frontend/src/local/taxSettings.js');
const { inEuroArea } = await import('../../frontend/src/euroArea.js');
const skip = !process.env.TAX_CASE && 'run by tests/test_tax_currency.py';
const c = skip ? null : JSON.parse(readFileSync(process.env.TAX_CASE, 'utf8'));
const r2 = (v) => (v == null ? null : Math.round(v * 100) / 100);

function put(settings, rates = c.rates) {
  store.clear();
  store.set('settings', settings);
  store.set('transactions', c.transactions);
  store.set('positions', c.positions);
  for (const [ccy, rows] of Object.entries(rates)) store.set(`ecb:${ccy}`, { time: Date.now(), rows });
}

async function answers() {
  const { closed_trades_ytd: _, ...summary } = await TX.taxSummary(), hint = await TX.saleEstimator();
  const sales = {}, hints = {};
  for (const p of c.positions) {
    sales[p.isin] = await TX.taxSimulate({ isin: p.isin });
    const { tax, gain } = hint(p.shares, p.buy_price, p.current_price, p);
    hints[p.isin] = [r2(tax), r2(gain)];
  }
  const settings = await TS.view();
  return JSON.parse(JSON.stringify({ summary, yearly: await TX.taxYearly(), sales, settings, hints }));
}

test('the same as the PC in every display currency', { skip }, async () => {
  for (const [code, { settings, want }] of Object.entries(c.shown)) {
    put(settings);
    assert.deepEqual(await answers(), want, code);
  }
});

test('an average price with a missing rate', { skip }, async () => {
  const { settings } = c.shown.EUR, own = JSON.parse(settings.tax_own);
  own[0].profile.sale_order.value = 'average';
  put({ ...settings, tax_own: JSON.stringify(own) });
  store.set('transactions', c.average.transactions.map((x, id) => ({ id, broker: 'A', ...x })));
  const got = await TX.taxSummary();
  assert.deepEqual(Object.fromEntries(Object.keys(c.average.want).map((k) => [k, got[k]])), c.average.want);
});

test('an allowance keeps its value and its currency', { skip }, async () => {
  const { settings } = c.shown.EUR;
  put(settings);
  await TS.save({ country: 'de', allowance: 801 });
  await TS.save({ country: 'xa' });
  assert.equal((await TS.view()).allowance, 500); // not 801 pounds
  await TS.save({ allowance: 300 });
  assert.deepEqual([(await TS.view()).allowance, store.get('settings').sparerpauschbetrag], [300, '801']);
  await assert.rejects(TS.save({ allowance: 'viel' }));
  await TS.save({ country: 'de' });
  assert.equal((await TS.view()).allowance, 801);
});

// last: the phone keeps rates in memory, so this one needs a currency it has not seen
test('without any rate nothing is guessed', { skip }, async () => {
  const { settings } = c.shown.EUR, own = JSON.parse(settings.tax_own);
  own[0].profile.currency = 'SEK';
  put({ ...settings, tax_own: JSON.stringify(own) });
  const got = await TX.taxSummary(), sale = await TX.taxSimulate({ isin: 'XXP' });
  assert.deepEqual([got.currency, got.ecb, got.estimated_tax_paid, got.no_rate.length], ['SEK', null, 0, 4]);
  assert.deepEqual([sale.proceeds, 'estimated_tax' in sale, sale.no_rate.length], [null, false, 1]);
  assert.equal((await TX.saleEstimator())(1, 1, 2, c.positions[0]).tax, null);
});

test('names of countries that pay in euro', () => {
  for (const name of ['Deutschland', 'Steuer Österreich 2026', 'austria', 'ESPAGNE', 'Países Bajos']) assert.equal(inEuroArea(name), true, name);
  for (const name of ['Schweiz', 'Vereinigtes Königreich', 'USA', 'Meine Regeln', 'Nordirland', '', null, undefined]) assert.equal(inEuroArea(name), false, name);
});
