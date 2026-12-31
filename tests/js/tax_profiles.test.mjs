// Tax profiles from the internet on the phone (frontend/src/local/taxLoad.js), with the files of tests/tax_bad_profiles.json.
// Run by tests/test_tax_profiles.py, or: node --test tests/js/tax_profiles.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

const kv = new Map();
globalThis.store = {
  kvGet: async (k, def = null) => structuredClone(kv.get(k) ?? def),
  kvUpdate: async (k, def, fn) => kv.set(k, structuredClone(await fn(structuredClone(kv.get(k) ?? def)))),
  getSettings: async () => structuredClone(kv.get('settings') ?? {}), getTransactions: async () => [], getPositions: async () => [],
  setSettings: async (x) => kv.set('settings', { ...kv.get('settings'), ...x }),
};
let net = {};
const asked = [];
globalThis.answer = async (url) => {
  asked.push(url);
  assert.ok(url.startsWith(L.ADDRESS));
  const body = net[url.slice(L.ADDRESS.length)];
  return body === undefined ? { status: 404, body: '' } : { status: 200, body };
};
const names = ['kvGet', 'kvUpdate', 'getSettings', 'getTransactions', 'getPositions', 'setSettings'];
const stubs = { './db': names.map((n) => `export const ${n} = (...a) => globalThis.store.${n}(...a);`).join('\n'), './net': 'export const httpGet = (url) => globalThis.answer(url);' };
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs) return { url: `stub:${spec}`, shortCircuit: true };
    return next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    if (url.endsWith('.json')) return next(url, { ...context, format: 'json', importAttributes: { type: 'json' } });
    return next(url, url.includes('/frontend/') ? { ...context, format: 'module' } : context);
  },
});
const L = await import('../../frontend/src/local/taxLoad.js');
const TS = await import('../../frontend/src/local/taxSettings.js');
const { PROFILES } = await import('../../frontend/src/local/taxProfiles.js');

const read = (name) => readFileSync(new URL(`../../tax-profiles/${name}`, import.meta.url), 'utf8');
const ES = JSON.parse(read('es/2025.json'));
const entry = (body, file = 'es/2025.json', version = 2, more = {}) => ({ country: file.slice(0, 2), year: Number(file.slice(3, 7)), file, version,
  sha256: createHash('sha256').update(body).digest('hex'), checked: false, ...more });
function changed(p, path, value) {
  const out = structuredClone(p), way = path.split('.'), last = way.pop();
  const x = way.reduce((o, k) => o[k], out);
  if (value === '<gone>') delete x[last]; else Object.defineProperty(x, last, { value, enumerable: true, writable: true, configurable: true });
  return out;
}
const offer = (...files) => { net = { 'index.json': JSON.stringify({ format: 1, profiles: files.map(([e]) => e) }), ...Object.fromEntries(files.map(([e, body]) => [e.file, body])) }; };

test('damaged and hostile files are refused for the same reason as on the PC', async () => {
  const { cases } = JSON.parse(readFileSync(new URL('../tax_bad_profiles.json', import.meta.url), 'utf8'));
  const good = JSON.stringify(ES);
  const all = cases.map((c) => {
    const body = c.raw ?? JSON.stringify(changed(JSON.parse(read(c.of || 'es/2025.json')), ...c.set));
    return [c.what, body, entry(body, c.of, 9), c.reason];
  });
  all.push(['other content than announced', `${good} `, entry(good), 'checksum'], ['too large', good + ' '.repeat(1e5), entry(good + ' '.repeat(1e5)), 'too_big'],
    ['large in bytes only', `"${'ü'.repeat(6e4)}"`, entry(`"${'ü'.repeat(6e4)}"`), 'too_big'], ['same version, other content', good, entry(good, 'es/2025.json', 1), 'changed']);
  assert.ok(all.length > 40);
  for (const [what, body, e, reason] of all) {
    offer([e, body]);
    assert.deepEqual(await L.check(), { found: [], refused: [{ country: e.country, year: e.year, reason }] }, what);
  }
  assert.equal(kv.has('tax_profiles'), false);
});

test('a bad index or no answer changes nothing', async () => {
  const good = entry(JSON.stringify(ES));
  for (const index of ['', '<html>', '{"format":2,"profiles":[]}', JSON.stringify({ format: 1, profiles: [good, good] }), JSON.stringify({ format: 1, profiles: [{ ...good, file: '../2025.json' }] }),
    JSON.stringify({ format: 1, profiles: [{ ...good, url: 'https://example.org' }] }), ' '.repeat(1e5 + 1)]) {
    net = { 'index.json': index };
    await assert.rejects(L.check(), L.Refused, index.slice(0, 40));
  }
  net = {};
  await assert.rejects(L.check(), (e) => !(e instanceof L.Refused));
  for (const sums of [undefined, [], 'x', ['0'.repeat(64)]]) await assert.rejects(L.apply(sums), L.Refused);
});

test('shown first, then in use, also after a restart; an older one is refused', async () => {
  asked.length = 0;
  await TS.save({ country: 'es' });
  assert.deepEqual(asked, []);
  const body = JSON.stringify(changed(ES, 'rate.scale.0.value', 18.5)), next = JSON.stringify({ ...ES, from_year: 2027, checked_until: 2027 });
  offer([entry(body), body], [entry(next, 'es/2027.json', 1), next], [entry(read('at/2016.json'), 'at/2016.json', 1), 'not asked for']);
  const { found, refused } = await L.check();
  assert.deepEqual(refused, []);
  assert.deepEqual(found.map((f) => f.changes), [[{ path: 'rate.scale.0', old: 19, new: 18.5 }], [{ path: 'checked_until', old: 2026, new: 2027 }]]);
  assert.equal(PROFILES.es[0].rate.scale[0].value, 19);
  await L.apply([found[0].sha256]);
  assert.deepEqual((await TS.view()).profile, { year: 2025, version: 2, checked: false, downloaded: true });
  assert.deepEqual([PROFILES.es.length, PROFILES.es[0].rate.scale[0].value], [1, 18.5]);
  offer([entry(read('es/2025.json'), 'es/2025.json', 1), read('es/2025.json')]);
  assert.equal((await L.check()).refused[0].reason, 'older');
  const kept = kv.get('tax_profiles');
  kv.set('tax_profiles', [{ ...kept[0], text: `${kept[0].text} ` }, null, 5]); // damaged on the phone: the bundled one counts
  assert.equal((await TS.view()).profile.downloaded, false);
  kv.set('tax_profiles', kept);
  assert.equal((await TS.view()).profile.version, 2);
});

test('a country only the PC knows is named', async () => {
  kv.set('settings', { tax_config: JSON.stringify({ updated_at: '2999-01-01T00:00:00.000Z', country: 'it' }) });
  const view = await TS.view();
  assert.deepEqual([view.country, view.unknown_country], [null, 'it']);
  const body = JSON.stringify({ ...ES, country: 'it' });
  offer([entry(body, 'it/2025.json', 1), body]);
  await L.apply((await L.check()).found.map((f) => f.sha256));
  const now = await TS.view();
  assert.deepEqual([now.country, now.unknown_country, now.countries.includes('it')], ['it', null, true]);
});
