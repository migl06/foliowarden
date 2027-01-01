// What the app sends to the home-screen widgets (frontend/src/local/widget.js): every depot with data, copies with their own time.
// Run by tests/test_phone_lock.py, or: node --test tests/js/widget.test.mjs
import { test, beforeEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `export const getPositions = async () => globalThis.positions; export const getTransactions = async () => globalThis.transactions; export const kvGet = async (k, d) => (k === 'sim_snapshot' ? globalThis.snap : d);
    export const getSettings = async () => globalThis.settings; export const setSetting = async () => {};`,
  './net': 'export const isNative = true; export const Native = { updateWidget: async ({ data }) => { globalThis.sent = JSON.parse(data); } };',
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
const { refreshWidget } = await import('../../frontend/src/local/widget.js');

const DAY = 86_400_000;
const account = () => ({ portfolio: {
  summary: { total_value: 10500, cash: 500, day_change_amount: -20, day_change_percent: -0.19, total_profit_loss: 100, all_time_profit: 500, all_time_profit_percent: 5 },
  positions: [{ name: 'Invented Corp', total_value: 10000, day_change_percent: 1, profit_loss_percent: 2 }] } });
const send = async () => { globalThis.sent = null; await refreshWidget(); return globalThis.sent; };

beforeEach(() => {
  globalThis.positions = [{ isin: 'XX0000000001', name: 'Real Corp', shares: 2, current_price: 50, buy_price: 40, day_change_amount: 0 }, { name: 'Sold', shares: 0 }];
  globalThis.settings = {};
  globalThis.transactions = [];
  globalThis.snap = { saved_at: new Date().toISOString(), books: { ki: { account: account() }, regel: { account: { sim: {}, portfolio: null } }, live: { account: { error: 'broken' } } } };
});

test('the real depot and the simulations with a run, with the figures of the app', async () => {
  const { depots, texts } = await send();
  assert.deepEqual(depots.map((d) => [d.id, d.kind]), [['real', 'real'], ['ki', 'sim']]);
  assert.deepEqual(depots[0].holdings.map((h) => [h.name, h.shares, h.price, h.buy_price]), [['Real Corp', 2, 50, 40]]);
  const { at, ...ki } = depots[1];
  assert.equal(at, new Date(globalThis.snap.saved_at).getTime());
  assert.deepEqual(ki, { id: 'ki', name: 'AI agent', kind: 'sim', value: 10500, day: -20, day_pct: -0.19, total: 500, total_pct: 5,
    positions: [{ name: 'Invented Corp', value: 10000, day_pct: 1, total_pct: 2 }] });
  assert.equal(texts.thousand, '{n}K');
  assert.deepEqual(texts.money, {});
});

test('an older copy keeps its time and has no "today"; the user\'s mark counts', async () => {
  globalThis.snap.saved_at = new Date(Date.now() - 3 * DAY).toISOString();
  globalThis.settings = { depot_marks: JSON.stringify({ marks: { ki: 'real' } }) };
  const ki = (await send()).depots[1];
  assert.deepEqual([ki.kind, ki.at, ki.day, ki.day_pct, ki.positions[0].day_pct, ki.value], ['real', new Date(globalThis.snap.saved_at).getTime(), null, null, null, 10500]);
});

test('how the chosen currency is written goes along once the views convert', async () => {
  const { SWITCH } = await import('../../frontend/src/currency.js');
  const { ready } = SWITCH;
  try {
    for (const [on, currency, money] of [[false, 'CHF', {}], [true, 'CHF', { CHF: { pattern: 'CHF {n}', digits: 2 } }], [true, 'JPY', { JPY: { pattern: 'JP¥{n}', digits: 0 } }], [true, 'XXX', {}], [true, 7, {}]]) {
      SWITCH.ready = on;
      globalThis.settings = { currency_config: JSON.stringify({ currency }) };
      assert.deepEqual((await send()).texts.money, money);
    }
  } finally { SWITCH.ready = ready; }
});

test('nothing synced, no holdings or a broken copy: the others are still sent', async () => {
  for (const snap of [null, {}, { saved_at: 'never', books: { ki: { account: account() } } }, { ...globalThis.snap, books: { ki: { account: { portfolio: { summary: { total_value: 1 }, positions: 7 } } } } }]) {
    globalThis.snap = snap;
    assert.deepEqual((await send()).depots.map((d) => d.id), ['real']);
  }
  globalThis.positions = [];
  assert.deepEqual((await send()).depots, []);
});

test('shares bought today count from their price, a closed day has no change at all', async () => {
  const day = (iso) => { mock.timers.enable({ apis: ['Date'], now: new Date(iso) }); };
  const held = async () => (await send()).depots[0].holdings[0];
  globalThis.positions = [{ isin: 'XX0000000001', name: 'Real Corp', shares: 10, current_price: 110, buy_price: 90, day_change_amount: 10 }];
  try {
    day('2026-03-04T12:00:00');
    globalThis.transactions = [{ type: 'BUY', isin: 'XX0000000001', shares: 4, total_amount: 420, date: '2026-03-04' }, { type: 'BUY', isin: 'XX0000000001', shares: 6, price: 80, date: '03.03.2026' },
      { type: 'SELL', isin: 'XX0000000001', shares: 1, price: 80, date: '2026-03-04' }, { type: 'BUY', shares: 9 }];
    const { bought, bought_price, prev } = await held();
    assert.deepEqual([bought, bought_price, prev], [4, 105, 100]);
    globalThis.transactions[0].shares = 12;      // all of them, the rest is sold again: as in the app from the price in the depot
    assert.deepEqual([(await held()).bought, (await held()).bought_price], [10, 90]);
    mock.timers.reset();
    day('2026-03-07T12:00:00');      // a Saturday
    const closed = await held();
    assert.deepEqual([closed.prev, closed.bought, closed.price], [0, undefined, 110]);
  } finally { mock.timers.reset(); }
});
