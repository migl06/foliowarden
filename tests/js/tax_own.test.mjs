// Own tax rules as they reach the phone by syncing. Run by tests/test_tax_own.py, which writes the case.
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

test('the same figures as the PC, and none without a choice', { skip: !process.env.OWN_CASE && 'run by tests/test_tax_own.py' }, async () => {
  const c = JSON.parse(readFileSync(process.env.OWN_CASE, 'utf8'));
  kv.set('transactions', c.transactions);
  kv.set('positions', []);
  kv.set('settings', c.settings);
  const got = await TX.taxSummary();
  assert.deepEqual(Object.fromEntries(Object.keys(c.want).map((k) => [k, got[k]])), c.want);
  kv.set('settings', {});
  assert.deepEqual(await TX.taxSummary(), { off: true, chosen: false, unknown_country: null });
});
