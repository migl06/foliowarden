// The shop and the fetches on the phone (frontend/src/local/plugins.js), storage, network and native window replaced.
// Run by tests/test_plugins.py, or: node --test tests/js/plugins.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `const m = globalThis.store; const get = (k, d) => (m.has(k) ? structuredClone(m.get(k)) : d);
    export const kvGet = async (k, d = null) => get(k, d);
    export const kvSet = async (k, v) => { m.set(k, structuredClone(v)); };
    export const kvUpdate = async (k, d, fn) => { const v = await fn(get(k, d)); m.set(k, v); return v; };
    export const getSetting = async (k, d) => get('s.' + k, d); export const setSetting = async (k, v) => { m.set('s.' + k, v); };
    export const getPositions = async () => get('positions', []); export const getTransactions = async () => get('transactions', []);
    export const savePosition = async (p) => kvUpdate('positions', [], (l) => [...l, p]);
    export const addTransaction = async (t) => kvUpdate('transactions', [], (l) => [...l.filter((x) => x.order_no !== t.order_no), t]);
    export const logSync = async () => {};`,
  './net': `export const isNative = true; export const httpGet = async (url) => globalThis.net(url);
    export const Native = new Proxy({}, { get: (_, name) => async (args) => globalThis.native(name, args) });`,
  './market': 'export const resolveSymbol = async (s) => s; export const updateAllQuotes = async () => []; export const searchStocks = async () => [];',
  './portfolio': 'export const openLotCostBasis = async () => [0, 0];',
  '../plugins/source.json': 'export default { repository: "example/plugins" };',
  '../i18n': 'export const t = (k) => k; export const msg = (k, v) => ({ k, v }); export const tx = (m) => m.k;',
};
registerHooks({
  resolve: (spec, context, next) => (spec in stubs ? { url: `stub:${spec}`, shortCircuit: true } : next(spec, context)),
  load: (url, context, next) => (url.startsWith('stub:') ? { format: 'module', source: stubs[url.slice(5)], shortCircuit: true }
    : next(url, url.includes('/frontend/') ? { ...context, format: 'module' } : context)),
});
globalThis.store = new Map();
const PL = await import('../../frontend/src/local/plugins.js');

const A = 'XX0000000001', CODE = 'definePlugin({ fetch: async () => ({}) }); // ü';
const ENTRY = { id: 'musterbroker', name: 'Musterbroker', monogram: 'MB', author: 'x', version: '1.0.0', api: 1, status: 'verified', description: { en: 'x' },
  hosts: ['broker.example'], provides: ['positions'], sha256: createHash('sha256').update(CODE).digest('hex') };
let served, calls;
beforeEach(() => {
  store.clear();
  served = CODE; calls = [];
  globalThis.native = (name, args) => { calls.push([name, args]); return name === 'brokerState' ? { url: globalThis.at } : name === 'brokerEval' ? { json: '7' } : { remove: () => {} }; };
  globalThis.net = (url) => ({ status: 200, body: url.endsWith('index.json') ? JSON.stringify({ plugins: [ENTRY, { ...ENTRY, id: 'later', api: 9 }] })
    : url.includes('api.github.com') ? JSON.stringify([{ assets: [{ name: 'musterbroker.js', download_count: 4 }] }, { assets: [{ name: 'musterbroker.js', download_count: 3 }] }]) : served });
});

test('the shop shows what fits, with the downloads of all versions', async () => {
  const { configured, plugins } = await PL.shop();
  assert.deepEqual([configured, plugins.map((p) => [p.id, p.downloads])], [true, [['musterbroker', 7]]]);
});
test('install checks the file, a later change stops it', async () => {
  await PL.install('musterbroker');
  assert.equal((await PL.code('musterbroker')).code, CODE);
  served = `${CODE} `;
  await assert.rejects(PL.install('musterbroker'), /plug.checksum/);
  store.get('plugins').musterbroker.code += ' ';
  await assert.rejects(PL.code('musterbroker'), /plug.changed/);
  await PL.remove('musterbroker');
  assert.deepEqual((await PL.installed()).installed, []);
});
test('only https to the named hosts', () => {
  for (const [url, ok] of [['https://broker.example/x', true], ['https://www.broker.example/', true], ['http://broker.example/', false], ['https://evilbroker.example/', false],
    ['https://broker.example@evil.example/', false], ['https://broker.example:8443/', false], ['javascript:1', false], ['', false]]) assert.equal(PL.allowed(url, ENTRY.hosts), ok, url);
});
test('nothing runs on a page of another host', async () => {
  await PL.install('musterbroker');
  const { token } = await PL.start('musterbroker');
  await assert.rejects(PL.step(token, 'open', { url: 'https://evil.example/' }), /plug.host/);
  globalThis.at = 'https://broker.example/depot';
  assert.deepEqual(await PL.step(token, 'eval', { script: '1' }), { result: 7 });
  globalThis.at = 'https://evil.example/';
  await assert.rejects(PL.step(token, 'eval', { script: '1' }), /plug.host/);
  await assert.rejects(PL.step(token, 'constructor', {}), /plug.failed/);
  await assert.rejects(PL.step('wrong', 'pressed', {}));
  await PL.end(token);
  assert.equal(PL.fetching(), false);
});
test('the result replaces the positions of this broker only', async () => {
  store.set('positions', [{ broker: 'Andere', isin: A, name: 'X' }, { broker: 'Musterbroker', isin: 'XX0000000009', name: 'Alt' }]);
  await PL.save(ENTRY, { positions: [{ isin: A, name: 'X', shares: 1, price: 9, buy_price: 10 }, { isin: A, name: 'X', shares: 3, price: 9, buy_price: 20 }, { name: 'Neue AG', shares: 1, price: 5 }] });
  assert.deepEqual(store.get('positions').map((p) => [p.broker, p.isin, p.shares, p.buy_price]), [['Andere', A, undefined, undefined], ['Musterbroker', A, 4, 17.5], ['Musterbroker', 'MB_NEUE_AG', 1, 5]]);
  assert.equal(store.get('transactions')[0].order_no, `Musterbroker-${A}`);
});
test('nothing and nonsense change nothing', async () => {
  const good = { isin: A, name: 'X', shares: 1, price: 9 };
  for (const result of [{}, { positions: [] }, { positions: [good, { ...good, shares: -1 }] }, { positions: [{ ...good, price: 'x' }] }, { positions: [{ ...good, isin: '<b>' }] },
    { positions: [good], transactions: [{ ...good, type: 'GIFT', date: '01.01.2026' }] }]) await assert.rejects(PL.save(ENTRY, result), /plug\.(empty|bad_result)/);
  assert.equal(store.size, 0);
});
