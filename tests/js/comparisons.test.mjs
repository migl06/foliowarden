// The phone's list of comparisons (frontend/src/local/comparisons.js) with the storage replaced.
// Run by tests/test_comparisons.py, or: node --test tests/js/comparisons.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const db = `const s = () => globalThis.store;
  export const getSettings = async () => s().settings;
  export const setSetting = async (k, v) => { s().settings[k] = v; };
  export const getTransactions = async () => s().transactions;
  export const kvGet = async (k, d = null) => s()[k] ?? d;`;
registerHooks({
  resolve(spec, context, next) {
    if (spec === './db') return { url: 'stub:db', shortCircuit: true };
    return next(spec, context);
  },
  load(url, context, next) {
    if (url === 'stub:db') return { format: 'module', source: db, shortCircuit: true };
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});

globalThis.store = { settings: {}, transactions: [] };
const C = await import('../../frontend/src/local/comparisons.js');

if (process.argv[2] === 'presets') {
  const of = async (transactions) => { globalThis.store = { settings: {}, transactions }; return (await C.config()).items; };
  console.log(JSON.stringify([await of([{}]), await of([])]));
} else {
  beforeEach(() => { globalThis.store = { settings: {}, transactions: [] }; });

  test('a new phone starts small and stays so', async () => {
    assert.equal((await C.view()).classic, false);
    assert.equal(store.settings.ui_config, undefined);
    store.transactions = [{}];
    assert.equal((await C.view()).classic, false);
  });

  test('bookings or a copied simulation from before keep everything', async () => {
    store.sim_snapshot = { books: { ki: { account: { sim: { run: { run_id: 1 } } } } } };
    const view = await C.view();
    assert.equal(view.classic, true);
    assert.deepEqual(view.books, { ki: true, regel: false, live: false });
    assert.equal(JSON.parse(store.settings.ui_config).version, 2);
  });
}
