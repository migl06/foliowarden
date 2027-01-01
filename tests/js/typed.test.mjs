// Alarm limits and price targets in the currency they were typed in, on the phone (frontend/src/local/alertRules.js, watchlists.js),
// with tests/typed_cases.json. Run by tests/test_typed.py, or: node --test tests/js/typed.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `const m = globalThis.store;
    export const kvGet = async (k, d = null) => (m.has(k) ? structuredClone(m.get(k)) : d); export const kvSet = null, setSetting = null;
    export const kvUpdate = async (k, d, fn) => { const v = await fn(await kvGet(k, d)); m.set(k, structuredClone(v)); return v; };
    export const getSettings = async () => ({ currency_config: JSON.stringify({ currency: globalThis.shown }) }), getSetting = async (k, d) => d;
    export const getPositions = async () => kvGet('positions', []), getTransactions = async () => [];`,
  './fx': `import { table } from '${new URL('../../frontend/src/local/fx.js', import.meta.url)}'; export const iso = (d) => d;
    export const rates = async (ccy) => table(ccy, globalThis.now[ccy] ? [['2026-01-02', globalThis.now[ccy]]] : []);`,
  './net': 'export const getJson = null, getText = null, httpGet = null, realFetch = null, isNative = false, Native = {};',
  './yahoo': 'export const history = async () => null, miss = null, missed = null, renew = null;',
  './market': 'export const liveQuote = async () => globalThis.quote, resolveSymbol = async (s) => s;',
};
registerHooks({
  resolve: (spec, context, next) => (spec in stubs ? { url: `stub:${spec}`, shortCircuit: true } : next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context)),
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    return next(url, /\/frontend\/.*\.js$/.test(url) ? { ...context, format: 'module' } : context);
  },
});
const CASES = JSON.parse(readFileSync(new URL('../typed_cases.json', import.meta.url), 'utf8'));
globalThis.store = new Map();
const AR = await import('../../frontend/src/local/alertRules.js');
const WL = await import('../../frontend/src/local/watchlists.js');
const { table } = await import('../../frontend/src/local/fx.js');
const { asTyped } = await import('../../frontend/src/currency.js');
const { tx } = await import('../../frontend/src/i18n.js');
beforeEach(() => { store.clear(); Object.assign(globalThis, { now: { ...CASES.rates }, quote: {}, shown: 'EUR' }); });
const fired = async () => (await AR.evaluate()).map((r) => Math.round(r.last_value * 100) / 100);

test('limits', async () => {
  for (const { what, rule, quote, value, limit, now } of CASES.rules) {
    for (const shown of ['EUR', 'JPY']) {      // what the app shows changes nothing
      store.clear();
      const stored = await AR.upsert({ symbol: 'AA', ...rule });
      assert.deepEqual([stored.value, AR.limit(stored), 'currency' in stored], [value, limit, false], what);
      Object.assign(globalThis, { shown, quote });
      assert.deepEqual(await fired(), now === null ? [] : [now], `${what}, ${shown}`);
    }
  }
});

test('what cannot be checked is not stored', async () => {
  for (const wrong of CASES.refused) await assert.rejects(AR.upsert({ symbol: 'AA', metric: 'price', op: 'above', ...wrong }), JSON.stringify(wrong));
  assert.deepEqual((await AR.load()).rules, []);
});

test('later changes and the words', async () => {
  const { id } = await AR.upsert({ symbol: 'AA', metric: 'price', op: 'above', value: 200, currency: 'USD' });
  const armed = await AR.upsert({ id, enabled: true });
  assert.deepEqual(AR.limit(armed), [200, 'USD']);
  for (const fx of [null, table('CHF', [['2026-01-02', 0.9]])]) assert.match(tx(AR.spoken(armed, fx).limit), /200\.00|200,00/);
  assert.deepEqual(AR.limit({ ...armed, value: 150 }), [150, 'EUR']);      // changed by an older app, which knows only euros
  for (const typed of [null, 5, [], [200], ['200', 'USD', 160], [200, 'XXX', 160], [null, 'USD', 160]]) assert.deepEqual(AR.limit({ ...armed, typed }), [160, 'EUR']);
  const changed = await AR.upsert({ id, value: 300 });
  assert.deepEqual([AR.limit(changed), 'typed' in changed], [[300, 'EUR'], false]);
});

test('without a rate it is not guessed', async () => {
  await AR.upsert({ symbol: 'AA', metric: 'price', op: 'above', value: 200, currency: 'USD' });
  Object.assign(globalThis, { quote: { price: 1e6 }, now: {} });
  assert.deepEqual(await fired(), []);
  globalThis.now = { USD: 1.25 };
  assert.deepEqual(await fired(), [1.25e6]);
});

test('the goal of the depot', () => {
  const typed = [20000, 'USD', 16000];
  assert.deepEqual([asTyped(16000, typed), asTyped('16000', typed), asTyped(16000), asTyped(15000, typed), asTyped('', typed)],      // a field gives text, older apps, too
    [[20000, 'USD'], [20000, 'USD'], [16000, 'EUR'], [15000, 'EUR'], ['', 'EUR']]);
});

test('the whole depot', async () => {
  store.set('positions', [{ shares: 10, current_price: 100 }]);
  await AR.upsert({ symbol: 'DEPOT', metric: 'price', op: 'above', value: 1249, currency: 'USD' });
  await AR.upsert({ symbol: 'DEPOT', metric: 'price', op: 'above', value: 1251, currency: 'USD' });
  assert.deepEqual(await fired(), [1250]);
});

test('targets', async () => {
  for (const { what, target: [target_price, currency], quote, shown, target_price: want, to_target_percent: percent, typed } of CASES.targets) {
    await WL.addItem('L', { symbol: 'AA', target_price, currency });
    globalThis.quote = quote;
    const [item] = (await WL.withQuotes(shown && table(shown, [['2026-01-02', CASES.rates[shown]]]))).lists[0].items;
    assert.deepEqual([item.target_price, item.to_target_percent, item.target_typed ?? null], [want, percent, typed], what);
  }
  const add = async (more) => (await WL.addItem('L', { symbol: 'AA', ...more })).items[0];
  await add({ target_price: 200, currency: 'USD' });
  assert.deepEqual((await add({ note: 'x' })).target_typed, [200, 'USD', 160]);
  await assert.rejects(add({ target_price: 5, currency: 'XXX' }));
  const gone = await add({ target_price: 0, currency: 'USD' });
  assert.deepEqual([gone.target_price, 'target_typed' in gone], [null, false]);
});
