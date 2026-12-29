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
    export const realFetch = async (url) => globalThis.picture(url);
    export const Native = new Proxy({}, { get: (_, name) => async (args) => globalThis.native(name, args) });`,
  './market': 'export const resolveSymbol = async (s) => s; export const updateAllQuotes = async () => []; export const searchStocks = async () => [];',
  './lock': 'export const fetching = async (busy) => { (globalThis.held ??= []).push(busy); };',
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
test('a failure says why, installs nothing and leaves the installed plugin running', async () => {
  await PL.install('musterbroker');
  const net = globalThis.net;
  const offline = () => { throw new Error('UnknownHostException'); };
  const index = (answer) => { globalThis.net = (url) => (url.endsWith('index.json') ? answer() : net(url)); };
  const file = (answer) => { globalThis.net = (url) => (url.endsWith('.js') ? answer() : net(url)); };
  const ok = (body) => () => ({ status: 200, body });
  for (const answer of [offline, () => ({ status: 404, body: '404: Not Found' }), ...['', '<html>', 'null', '{}', '{"plugins":"x"}', '{"plugins":{}}', ' '.repeat(5e6 + 1)].map(ok)]) {
    index(answer);
    await assert.rejects(PL.install('musterbroker'), /plug.unreachable/);
  }
  for (const [answer, why] of [[offline, /plug.no_file/], [() => ({ status: 404, body: '' }), /plug.no_file/], [ok(''), /plug.checksum/],
    [ok('ü'.repeat(500001)), /plug.too_big/]]) {                      // 1,000,002 bytes, half as many characters
    file(answer);
    await assert.rejects(PL.install('musterbroker'), why);
  }
  for (const change of [{ name: 5 }, { monogram: null }, { provides: 'positions' }, { description: null }, { description: { en: {} } }]) {
    index(ok(JSON.stringify({ plugins: [null, { ...ENTRY, ...change }] })));
    await assert.rejects(PL.install('musterbroker'), /plug.unknown/);
  }
  assert.equal((await PL.code('musterbroker')).code, CODE);
  assert.deepEqual(Object.keys(store.get('plugins')), ['musterbroker']);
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
test('a logo is checked and kept with the plugin; a wrong one only falls back', async () => {
  const png = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 255, 200]);
  const sum = (b) => createHash('sha256').update(b).digest('hex');
  const icon = (b, path = 'icons/musterbroker.png') => ({ path, sha256: sum(b) });
  const offer = async (entryIcon, body, status = 200) => {
    const net = globalThis.net;
    globalThis.net = (url) => (url.endsWith('index.json') ? { status: 200, body: JSON.stringify({ plugins: [{ ...ENTRY, icon: entryIcon }] }) } : net(url));
    globalThis.picture = (url) => { calls.push(url); return { status, arrayBuffer: async () => new Uint8Array(body).buffer }; };
    await PL.install('musterbroker');
    globalThis.net = net;
    return (await PL.installed()).installed[0].icon;
  };
  const big = Buffer.concat([png, Buffer.alloc(100000)]);
  const text = Buffer.from('<svg/>');
  // failures first: a checked logo is remembered by its checksum
  for (const [entryIcon, body, status] of [[{ ...icon(png), sha256: '0'.repeat(64) }, png], [icon(text), text], [icon(big), big], [icon(png, 'icons/other.png'), png],
    ['data:image/png;base64,AAAA', png], [undefined, png], [icon(png), png, 404]]) assert.equal(await offer(entryIcon, body, status), null);
  calls = [];
  assert.equal(await offer(icon(png), png), `data:image/png;base64,${png.toString('base64')}`);
  assert.deepEqual(calls, ['https://raw.githubusercontent.com/example/plugins/main/icons/musterbroker.png']);
});
test('only https to the named hosts', () => {
  for (const [url, ok] of [['https://broker.example/x', true], ['https://www.broker.example/', true], ['http://broker.example/', false], ['https://evilbroker.example/', false],
    ['https://broker.example@evil.example/', false], ['https://broker.example:8443/', false], ['javascript:1', false], ['', false]]) assert.equal(PL.allowed(url, ENTRY.hosts), ok, url);
});
test('resources are checked, kept and handed to the window, but open no page', async () => {
  const net = globalThis.net;
  const offer = (resources) => { globalThis.net = (url) => (url.endsWith('index.json') ? { status: 200, body: JSON.stringify({ plugins: [{ ...ENTRY, resources }] }) } : net(url)); };
  for (const bad of [['*'], 'cdn.example', null]) { offer(bad); await assert.rejects(PL.install('musterbroker'), /plug.unknown/); }
  offer(['cdn.example']);
  await PL.install('musterbroker');
  const { token } = await PL.start('musterbroker');
  await assert.rejects(PL.step(token, 'open', { url: 'https://cdn.example/' }), /plug.host/);
  await PL.step(token, 'open', { url: 'https://broker.example/' });
  const [, args] = calls.find(([name]) => name === 'brokerOpen');
  assert.deepEqual([args.hosts, args.resources], [['broker.example'], ['cdn.example']]);
  await PL.end(token);
  assert.deepEqual(globalThis.held.slice(-2), [true, false]);      // the app does not lock in between
});
test('a window that is closed, refuses a server or cannot be guarded says so', async () => {
  await PL.install('musterbroker');
  const { token } = await PL.start('musterbroker');
  globalThis.at = 'https://broker.example/depot';
  const works = globalThis.native;
  try {
    for (const [code, why] of [['closed', /window_closed/], ['host', /plug.host/], ['no_guard', /plug.no_guard/], ['failed', /plug.failed/], ['anything', /plug.failed/]]) {
      globalThis.native = (name, args) => { if (['brokerOpen', 'brokerLoad', 'brokerEval'].includes(name)) throw new Error(code); return works(name, args); };
      for (const [step, args] of [['open', { url: globalThis.at }], ['load', { url: globalThis.at }], ['eval', { script: '1' }]]) await assert.rejects(PL.step(token, step, args), why, `${step} ${code}`);
    }
  } finally { globalThis.native = works; }
  await PL.end(token);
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
