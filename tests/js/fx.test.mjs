// Rates and the choice of the currency on the phone (frontend/src/local/fx.js, currency.js), with the cases of tests/fx_cases.json.
// Run by tests/test_currency.py, or: node --test tests/js/fx.test.mjs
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
    export const setSetting = async (k, v) => kvSet('settings', { ...(await getSettings()), [k]: v });`,
  './net': 'export const getJson = async (url) => globalThis.ecb(url); export const getText = null;',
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
const FX = await import('../../frontend/src/local/fx.js');
const CU = await import('../../frontend/src/local/currency.js');
const { SWITCH, currencies, suggested } = await import('../../frontend/src/currency.js');
const { setChoice } = await import('../../frontend/src/i18n.js');
const { money, signedMoney, compactMoney, eur, signedEur, compactEur } = await import('../../frontend/src/utils.js');
const CASES = JSON.parse(readFileSync(new URL('../fx_cases.json', import.meta.url), 'utf8'));
const round = (v) => (v == null ? v : Math.round(v * 1e9) / 1e9);
const plain = (s) => s.replace(/[\u00a0\u202f]/g, ' ');

let asked;
const ecb = (rows) => {
  globalThis.ecb = (url) => {
    asked.push(new URL(url).searchParams.get('startPeriod'));
    if (rows instanceof Error) throw rows;
    return { dataSets: [{ series: { 0: { observations: Object.fromEntries(rows.map(([, r], i) => [i, [r]])) } } }], structure: { dimensions: { observation: [{ values: rows.map(([id]) => ({ id })) }] } } };
  };
};
beforeEach(() => { asked = []; });

test('the cases of both sides', () => {
  const table = FX.table('CHF', CASES.rows);
  for (const c of CASES.convert) assert.equal(round(table.convert(c.amount, c.day)), c.want, c.what);
  for (const c of CASES.answers) assert.deepEqual(FX.parse(c.data), c.want, c.what);
  const g = CASES.gain, own = FX.table('CHF', g.rows), cost = own.convert(g.bought, g.day), value = own.now(g.worth);
  assert.deepEqual({ cost, value: round(value), gain: round(value - cost), percent: round((value / cost - 1) * 100) }, g.want);
  assert.equal(FX.table('CHF', []).now(1), null);
});

// each test has its own currency: fx.js keeps in memory what it has loaded
test('only what is missing is loaded, offline the stored rates count', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-03-04T12:00:00Z') });
  ecb([['2026-03-02', 0.95], ['2026-03-03', 0.94]]);
  assert.equal((await FX.rates('CHF')).now(100), 94);
  await FX.rates('CHF');
  assert.deepEqual(asked, [null]);
  t.mock.timers.tick(4 * 3600e3);
  ecb([['2026-03-03', 0.93], ['2026-03-04', 0.9]]);
  assert.deepEqual((await FX.rates('CHF')).rows, [['2026-03-02', 0.95], ['2026-03-03', 0.93], ['2026-03-04', 0.9]]);
  assert.deepEqual(asked, [null, '2026-03-03']);
  assert.equal(store.get('ecb:CHF').rows.length, 3);
  t.mock.timers.tick(30 * 24 * 3600e3);
  for (const reply of [new Error('offline'), []]) {
    ecb(reply);
    assert.deepEqual((await FX.rates('CHF')).latest(), { rate: 0.9, day: '2026-03-04' });
  }
});

test('a page gets old rates at once and hears that newer ones are on their way', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-03-04T12:00:00Z') });
  store.set('ecb:SEK', { time: 0, rows: [['2026-03-02', 11]] });
  ecb([['2026-03-02', 11], ['2026-03-04', 12]]);
  const view = { refreshing: false, old: false };
  assert.equal((await FX.rates('SEK', view)).now(1), 11);
  assert.equal(view.refreshing, true);
  await new Promise(setImmediate);
  assert.equal((await FX.rates('SEK', { refreshing: false })).now(1), 12);
});

test('never loaded or damaged: no rate, not a guess', async () => {
  ecb(new Error('offline'));
  store.set('ecb:USD', { time: Date.now(), rows: 'broken' });
  assert.equal((await FX.rates('USD', { refreshing: false })).now(100), null);
  assert.equal((await FX.rates('USD')).convert(100, '2026-03-02'), null);
});

test('euro asks nobody and changes no amount', async () => {
  const table = await FX.rates('EUR');
  assert.deepEqual([table.now(0.1 + 0.2), table.convert(5, null), table.latest().rate], [0.1 + 0.2, 5, 1]);
  assert.deepEqual(asked, []);
  await assert.rejects(FX.rates('BGN'));
  for (const v of [null, NaN, 0, -0.001, 1234.5, -2500000]) assert.deepEqual([money(v), signedMoney(v ?? 0), compactMoney(v ?? 0)], [eur(v), signedEur(v ?? 0), compactEur(v ?? 0)]);
});

test('amounts in the views', () => {
  setChoice('de');
  assert.deepEqual([money(1234.5, 'CHF'), signedMoney(-1, 'CHF'), signedMoney(5, 'JPY'), money(0.9209, 'CHF', 4), money(172.11, 'JPY', 4)].map(plain), ['1.234,50 CHF', '-1,00 CHF', '+5 ¥', '0,9209 CHF', '172,11 ¥']);
  assert.deepEqual([compactMoney(-1234567, 'CHF'), compactMoney(999.6, 'CHF'), compactMoney(null, 'CHF'), signedMoney(NaN, 'CHF')].map(plain), ['-1,2 Mio. CHF', '1.000 CHF', '–', '–']);
});

test('the choice', async () => {
  store.set('settings', {});
  assert.equal((await CU.view()).currency, 'EUR');
  await CU.save('CHF');
  assert.equal(await CU.current(), SWITCH.ready ? 'CHF' : 'EUR');
  const { ready } = SWITCH;
  try { SWITCH.ready = true; assert.equal(await CU.current(), 'CHF'); } finally { SWITCH.ready = ready; }
  for (const code of ['XXX', 'constructor', null, 5]) await assert.rejects(CU.save(code));
  for (const stored of ['{', '[]', 'null', '{"currency":"XXX"}', '{"currency":["CHF"]}']) {
    store.set('settings', { currency_config: stored });
    assert.equal((await CU.view()).currency, 'EUR');
  }
});

test('the list starts with the euro, the suggestion needs a region', () => {
  const list = currencies();
  assert.deepEqual([list.length, list[0][0], list.find(([c]) => c === 'CHF')[1]], [30, 'EUR', 'Schweizer Franken']);
  assert.deepEqual(['de-CH', 'en_US', 'zh-Hant-HK', 'de-DE', 'de', 'hr-HR', '', null].map((x) => suggested(x)), ['CHF', 'USD', 'HKD', null, null, null, null, null]);
});
