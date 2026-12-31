// The phone's dashboards (frontend/src/local/dashboards.js) with the storage replaced, and the app's way between the stored
// form and the sections of the dashboard tab. Run by tests/test_dashboards.py, or: node --test tests/js/dashboards.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

const db = `const s = () => globalThis.store;
  export const getSettings = async () => s().settings;
  export const setSetting = async (k, v) => { s().settings[k] = v; };
  export const getTransactions = async () => s().transactions;
  export const kvGet = async (k, d = null) => s()[k] ?? d;`;
registerHooks({
  resolve(spec, context, next) {
    if (spec === './db') return { url: 'stub:db', shortCircuit: true };
    if (spec === './comparisons') return next(`${spec}.js`, context);
    return next(spec, context);
  },
  load(url, context, next) {
    if (url === 'stub:db') return { format: 'module', source: db, shortCircuit: true };
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});

const fresh = (settings = {}) => { globalThis.store = { settings, transactions: [{}] }; };
fresh();
const P = await import('../../frontend/src/local/dashboards.js');
const A = await import('../../frontend/src/dashboards.js');
const { moveCard, widths } = await import('../../frontend/src/cardLayout.js');
const { accepted, preview, proposalStore } = await import('../../frontend/src/proposal.js');

const layout = { version: 2, seen: ['compare', 'order2', 'depot_compare', 'depot_cmp_top', 'glance'], views: [
  { id: 'overview', name: 'Meins', widgets: [{ id: 'k', type: 'kpis', span: 4, opts: {} }] },
  { id: 'two', name: 'Zwei', widgets: [{ id: 'v', type: 'value_chart', span: 2, opts: { mode: 'percent' } }] }] };
const known = Object.fromEntries(Object.keys(A.TYPES).map((type) => [type, { defaults: {} }]));
const ki = { id: 'a', type: 'ki', span: 2, height: 0, group: 'two', ki: { kind: 'bar' } };

if (process.argv[2] === 'read') {
  const out = [];
  for (const settings of JSON.parse(readFileSync(0, 'utf8'))) {
    fresh(settings);
    out.push((await P.view()).depots);
  }
  console.log(JSON.stringify(out));
} else {
  beforeEach(() => fresh({ ui_config: JSON.stringify(layout) }));

  test('without the PC\'s list the old layout is read, and nothing is written', async () => {
    const { depots } = await P.view();
    assert.deepEqual(depots.real[0].groups, [{ id: 'two', title: 'Zwei' }]);
    assert.deepEqual(depots.sim, [A.standard('sim')]);
    assert.equal(store.settings.dashboards, undefined);
  });

  test('a change is kept for its depot only, the old layout stays', async () => {
    await P.save('sim', [{ id: 'overview', name: 'Sim', cards: [] }]);
    const { depots } = await P.view();
    assert.equal(depots.sim[0].name, 'Sim');
    assert.equal(depots.real[0].name, 'Meins');
    assert.equal(store.settings.ui_config, JSON.stringify(layout));
  });

  test('the PC\'s list counts, AI cards stay through a change on the phone', async () => {
    const board = { id: 'overview', name: 'PC', cards: [{ id: 'k', type: 'kpis', span: 4, opts: {} }, ki], groups: [{ id: 'two', title: 'Zwei' }] };
    store.settings.dashboards = JSON.stringify({ version: 1, depots: { real: [board, { id: 'x', name: 'KI', cards: [ki] }] } });
    const [home, more] = (await P.view()).depots.real;
    assert.equal(home.name, 'PC');
    const shown = A.shownCards(home.cards, { known, editing: false, sim: false, bell: false });
    assert.deepEqual(shown.map((c) => c.id), ['k', 'a']);   // the phone shows AI cards too
    await P.save('real', [{ ...home, cards: moveCard(home.cards, 'k', { group: 'two' }) }, more]);
    const got = (await P.view()).depots.real;
    assert.deepEqual(got[0].cards.map((c) => [c.id, c.group]), [['a', 'two'], ['k', 'two']]);
    assert.deepEqual(got[1], more);
  });

  test('a card keeps the height it was given', async () => {
    const cards = [320, 0, 'tall', 99999].map((height, i) => ({ id: `c${i}`, type: 'risk', span: 2, opts: {}, height }));
    await P.save('sim', [{ id: 'a', name: 'A', cards }]);
    assert.deepEqual((await P.view()).depots.sim[0].cards.map((c) => c.height), [320, undefined, undefined, 2000]);
  });

  test('only cards with something of their own are drawn twice, editing shows all', () => {
    const cards = [{ id: 'a', type: 'value_chart', span: 4, opts: { mode: 'percent' } }, { id: 'b', type: 'value_chart', span: 2, opts: { mode: 'twr' } },
      { id: 's', type: 'signals', span: 2, opts: {} }, { id: 'd', type: 'dividends', span: 2, opts: {} }, { id: 'x', type: 'no_such', span: 1, opts: {} }, ki];
    const cardsKnown = { ...known, value_chart: { defaults: { range: '3M' } }, signals: { defaults: { filter: 'all' } }, dividends: { defaults: {}, realOnly: true } };
    const ids = (o) => A.shownCards(cards, { known: cardsKnown, bell: true, ...o }).map((c) => c.id);
    assert.deepEqual(ids({ editing: false, sim: false }), ['a', 'd', 'a']);
    assert.deepEqual(ids({ editing: false, sim: true }), ['a', 'a']);
    assert.deepEqual(ids({ editing: true, sim: true }), ['a', 'b', 's', 'd', 'a']);
    assert.deepEqual(A.prepared(cards[0], cardsKnown).opts, { range: '3M', mode: 'twr' });
  });

  test('rows have no holes outside of editing, on any screen', () => {
    assert.deepEqual(widths([4, 2, 1], 30, true), [120, 60, 60]);
    assert.deepEqual(widths([1.5, 1.5, 0.7, 2], 30, true), [45, 45, 30, 120]);   // the last one starts a row
    assert.deepEqual(widths([1.5, 0.7], 30, false), [45, 21]);
    assert.deepEqual(widths([1, 4, 1, 1], 60, true), [120, 120, 60, 60]);
    assert.deepEqual(widths([1, 0.7], 0, true), [120, 120]);
  });

  test('an AI card is stored with its definition in one place', () => {
    const flat = { group: 'two', kind: 'bar', id: 'a', width: 2, height: 0 };
    assert.deepEqual(A.kiCard(flat), { group: 'two', id: 'a', type: 'ki', span: 2, height: 0, ki: { kind: 'bar' } });
  });

  const w = (id, part) => ({ id, type: 'kpis', span: 2, opts: {}, ...part });

  test('a preview marks new, changed and moved cards and keeps removed ones in place', () => {
    const before = [w('a'), w('b'), w('c'), w('d')];
    const after = [w('d'), w('a'), w('c', { span: 4 }), w('n')];
    const { cards, marks } = preview(before, after, []);
    assert.deepEqual(marks, { d: 'moved', c: 'changed', n: 'new', b: 'removed' });
    assert.deepEqual(cards.map((c) => c.id), ['d', 'a', 'b', 'c', 'n']);
  });

  test('applying keeps what was set on untouched cards meanwhile', () => {
    const base = [w('a'), w('b'), w('c')];
    const proposed = [w('a'), w('b', { span: 4 }), w('n')];
    const current = [w('a', { opts: { layout: 'large' } }), w('b'), w('c'), w('x')];
    assert.deepEqual(accepted(base, proposed, current), [current[0], proposed[1], proposed[2], current[3]]);
  });

  const board = { cards: [w('a')], groups: [] };
  const answer = { status: 'done', cards: [w('a'), w('n')], groups: [], data: {} };
  const held = () => {
    const sent = [], stopped = [];
    const store = proposalStore((body) => new Promise((resolve) => sent.push({ body, resolve })), (r) => stopped.push(r));
    return { store, sent, stopped };
  };

  test('a further wish builds on the preview', async () => {
    const { store, sent } = held();
    const first = store.ask('real:o', 'one', { board, depot: 'real' });
    sent[0].resolve(answer);
    assert.equal(await first, true);
    store.ask('real:o', 'two', { board, depot: 'real' });
    assert.deepEqual(sent[1].body.cards, answer.cards);
    assert.deepEqual(sent[1].body.earlier, ['one']);
    assert.deepEqual(store.get('real:o').proposal.base, board.cards);
    assert.deepEqual(store.pending(), ['real:o']);
  });

  test('after cancel or discard a late answer changes nothing', async () => {
    for (const end of ['cancel', 'clear']) {
      const { store, sent, stopped } = held();
      const run = store.ask('real:o', 'one', { board, depot: 'real' });
      store[end]('real:o');
      sent[0].resolve(answer);
      assert.equal(await run, false);
      assert.equal(store.get('real:o').proposal, null);
      assert.equal(store.get('real:o').busy, false);
      assert.deepEqual(stopped, [sent[0].body.request]);
    }
  });

  test('a copy has ids of its own', () => {
    const board = { id: 'o', name: 'A', cards: [{ id: 'k', type: 'kpis', span: 4, opts: {} }, ki] };
    const copy = A.copyBoard(board, 'B');
    assert.equal(copy.name, 'B');
    assert.notEqual(copy.id, 'o');
    assert.equal(new Set([...copy.cards, ...board.cards].map((c) => c.id)).size, 4);
  });

  test('a broken list shows the standard and is put aside before a change', async () => {
    store.settings.dashboards = '{broken';
    assert.deepEqual((await P.view()).depots.real, [A.standard('real', true)]);
    assert.equal(store.settings.dashboards, '{broken');
    await P.save('real', [A.standard('real')]);
    assert.equal(store.settings.dashboards_broken, '{broken');
  });
}

test('an AI card that reads another depot than its dashboard is marked', () => {
  const card = (source, fields = ['value']) => ({ source, fields });
  assert.equal(A.foreignDepot(card('positions'), 'sim'), 'real');
  assert.equal(A.foreignDepot(card('positions'), 'real'), null);
  assert.equal(A.foreignDepot(card('sim_positions'), 'sim'), null);
  assert.equal(A.foreignDepot(card('sim_closed'), 'real'), 'ki');
  assert.equal(A.foreignDepot(card('sim_closed'), 'regel'), 'ki');
  assert.equal(A.foreignDepot(card('watchlist'), 'sim'), null);
  assert.equal(A.foreignDepot(card('markets'), 'sim'), null);
  assert.equal(A.foreignDepot(card('history', ['twr', 'ki_twr']), 'sim'), null);
});

test('what can never be saved is refused with 400, so that it is not sent again', async () => {
  for (const [depot, list] of [['nobody', []], ['real', []], ['real', null], ['real', 'broken']]) {
    await assert.rejects(P.save(depot, list), { status: 400 });
  }
});
