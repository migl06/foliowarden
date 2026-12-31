// The depot in the chosen currency on the phone (frontend/src/local/converted.js and what uses it), with tests/converted_cases.json.
// Run by tests/test_converted.py, or: node --test tests/js/converted.test.mjs
import { test, beforeEach } from 'node:test';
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
    export const setSetting = async (k, v) => kvSet('settings', { ...(await getSettings()), [k]: v });
    export const getPositions = async () => kvGet('positions', []);
    export const getTransactions = async () => kvGet('transactions', []);
    export const addTransaction = null, setSettings = null, clearAllPositions = null, savePosition = null, updatePositionPrices = null, txDateKey = (d) => d;`,
  './net': 'const no = async () => { throw new Error("offline"); }; export const getJson = no, getText = no, httpGet = no, realFetch = no, isNative = false, Native = {};',
  './tradingCalendar.js': 'export const positionMarketClosed = () => false, exchangeTrades = () => true, isTradingDay = () => true, tradegateHolidays = () => [], homeExchange = () => "TG", tradegateUsable = () => false;',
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
const CV = await import('../../frontend/src/local/converted.js');
const FX = await import('../../frontend/src/local/fx.js');
const P = await import('../../frontend/src/local/portfolio.js');
const { costsYearly } = await import('../../frontend/src/local/tax.js');

const day = (n) => new Date(Date.parse(CV.today()) + n * 864e5).toISOString().slice(0, 10);
const cases = JSON.parse(readFileSync(new URL('../converted_cases.json', import.meta.url), 'utf8'), (_, v) => (typeof v === 'string' && /^@-?\d+$/.test(v) ? day(Number(v.slice(1))) : v));
/** Every wanted key has the wanted value; null: it is not there. */
const like = (got, want, at = '') => {
  if (Array.isArray(want)) { assert.equal(got?.length, want.length, at); want.forEach((w, i) => like(got[i], w, `${at}[${i}]`)); }
  else if (want && typeof want === 'object') for (const [k, v] of Object.entries(want)) like(got?.[k], v, `${at}.${k}`);
  else if (typeof want === 'number') assert.ok(Math.abs(got - want) < 1e-6, `${at}: ${got}, not ${want}`);
  else assert.equal(got ?? null, want, at);
};
const put = (c) => {
  store.clear();
  const { SWITCH } = globalThis.view;
  SWITCH.ready = true;
  store.set('settings', { currency_config: JSON.stringify({ currency: c.ccy }), hist_baseline: JSON.stringify(c.first_seen || {}) });
  if (c.rates.length) store.set(`ecb:${c.ccy}`, { time: Date.now(), rows: c.rates });
  store.set('positions', (c.positions || []).map((p) => ({ broker: 'B', name: p.isin, currency: 'EUR', ...p })));
  store.set('transactions', (c.transactions || []).map((t) => ({ broker: 'B', name: t.isin, total_amount: t.shares * t.price, ...t })));
  store.set('course', { splits: { XX1: (c.splits || []).map(([date, ratio]) => ({ date, ratio })) } });
};
globalThis.view = await import('../../frontend/src/currency.js');
beforeEach(() => store.clear());

for (const c of cases.depots) {
  test(`depot: ${c.what}`, async () => {
    put(c);
    const fx = await CV.depot();
    if ('missing' in c) {
      assert.deepEqual(await CV.missing(), { currency: c.ccy, day: c.missing });
      assert.equal(fx, null);
    } else assert.equal(await CV.missing(), null);
    const { summary, positions } = await P.portfolioSummary(null, null, fx);
    like(positions, c.positions_want);
    like(summary, c.summary_want || {});
    if (c.closed_want) like((await P.closedTrades(null, fx)).closed_trades.sort((a, b) => b.shares - a.shares), c.closed_want);
    if (c.costs_want) like(await costsYearly(fx), c.costs_want);
    globalThis.view.SWITCH.ready = false;      // euro, whatever is stored
    assert.equal(await CV.depot(), null);
  });
}

test('the course of the depot', async () => {
  const c = cases.course;
  put(c);
  const txs = store.get('transactions'), points = () => c.points.map(([date, value]) => ({ date, value }));
  const made = { txs, splits: {}, days: { [day(-15)]: { values: 1 }, [day(-3)]: {}, [day(0)]: {} }, data: { points: points() } };
  const { data, days } = await P.inCurrency(made, await CV.depot());
  like(data.points, c.want);
  like([days[day(-15)], days[day(-3)]], [{ values: 1, cost: 900, cf: 900 }, { cost: 1428, cf: 0 }]);
  assert.equal(await P.inCurrency(made, null), made);
  const none = { txs: [], days: {}, data: { points: [] } };
  assert.equal(await P.inCurrency(none, await CV.depot()), none);
});

test('quotes, charts and comparison lines', async () => {
  const c = cases.quotes, fx = FX.table(c.ccy, c.rates);
  for (const s of c.stock) {
    const got = CV.stock(s.data, fx);
    like(got, s.want, s.what);
    like(got.chart_points.map((p) => p.close), s.closes, s.what);
  }
  for (const l of c.line) {
    const got = CV.line(l.data, fx);
    like([got.points.map((p) => p.close), got.currency ?? null], [l.closes, l.currency], l.what);
  }
  for (const [euros, want] of c.amount) assert.deepEqual(CV.amount(euros, fx), want);
  const data = c.stock[0].data;
  assert.equal(CV.stock(data, null), data);
  assert.equal(CV.stock(null, fx), null);
  assert.deepEqual(CV.amount(5, null), { eur: 5, d: 2 });
});

test('sentences with amounts, and kept messages', async () => {
  const { marketText } = await import('../../frontend/src/market_texts.js');
  const { setChoice, tx } = await import('../../frontend/src/i18n.js');
  const { spoken } = await import('../../frontend/src/local/alertRules.js');
  const text = 'Warten auf Rücksetzer: Aktuell kein klares Signal (CRV 1.2:1). Warten bis der Kurs näher an die Unterstützung (100.5 €) kommt.';
  const fx = FX.table('CHF', [[day(0), 0.8]]);
  const rule = { symbol: 'XX', name: 'A', metric: 'price', op: 'above', value: 200 };
  for (const [lang, euro, francs, limit] of [['de', '100.5 €', '80,40 CHF', '160,00 CHF'], ['en', '€100.50', 'CHF 80.40', 'CHF 160.00']]) {
    setChoice(lang);
    const plain = (s) => s.replace(/\u00a0/g, ' ');
    assert.ok(plain(marketText(text)).includes(euro), marketText(text));
    for (const row of [null, {}, { currency: 'CHF' }]) assert.equal(marketText(text, row), marketText(text));      // no rate: euro
    const got = plain(marketText(text, { currency: 'CHF', rate: 0.8 }));
    assert.ok(got.includes(francs) && !got.includes('€'), got);
    assert.ok(plain(tx(spoken(rule, fx).limit)).includes(limit), plain(tx(spoken(rule, fx).limit)));
    assert.ok(plain(tx(spoken(rule).limit)).includes('€'));
  }
});
