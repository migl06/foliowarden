// The top of the phone's dashboards, its chart figures and shortened lists.
// Run by tests/test_dashboards.py, or: node --test tests/js/phone_start.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { chartPoints, sliceRange, versus } from '../../frontend/src/valueChart.js';
import { phoneStart } from '../../frontend/src/phoneStart.js';
import { shorten } from '../../frontend/src/shortList.js';
import { stepCard, stepGroup } from '../../frontend/src/cardLayout.js';
import { tickIndexes } from '../../frontend/src/chartTicks.js';

const point = (date, value, net, twr) => ({ date, value, net_invested: net, profit: value - net, twr });
const history = [point('2026-01-01', 1000, 1000, 0), point('2026-02-01', 1100, 1000, 10), point('2026-03-01', 2200, 2000, 20)];
const index = { points: [{ date: '2026-01-01', close: 100 }, { date: '2026-02-01', close: 100 }, { date: '2026-03-01', close: 110 }] };

test('a deposit buys the comparison at the price of its day', () => {
  const last = chartPoints(history, history, ['x'], { x: index }).at(-1);
  // 1000 at 100 and 1000 more at 110: only the first part gained
  assert.deepEqual(versus(last, 'x').gain, [200, 100, 100]);
  assert.deepEqual(versus(last, 'x').ret.map((v) => Math.round(v * 100) / 100), [20, 10, 10]);
});

test('a later period starts at zero for both', () => {
  const pts = sliceRange(history, { range: '1M' });
  const rows = chartPoints(pts, history, ['x'], { x: index });
  assert.equal(pts.length, 2);
  assert.deepEqual([rows[0].gain, rows[0].bmGain_x, rows[0].bmPct_x], [0, 0, 0]);
  assert.equal(versus(rows.at(-1), 'x').gain[0], 100);
});

test('no history, no prices or an unknown comparison show nothing instead of zeros', () => {
  assert.deepEqual(chartPoints(sliceRange(null, { range: '1D' }), null, ['x'], {}), []);
  assert.deepEqual(sliceRange(history, { range: 'CUSTOM', from: '2027-01-01', to: '' }), []);
  for (const prices of [{}, { x: null }, { x: { points: [] } }]) assert.equal(versus(chartPoints(history, history, ['x'], prices).at(-1), 'x'), null);
  assert.equal(versus(undefined, 'x'), null);
});

test('the top takes one chart and one card of figures, nothing comes twice or gets lost', () => {
  const cards = [{ id: 'a', type: 'risk' }, { id: 'k', type: 'kpis' }, { id: 'v1', type: 'value_chart' }, { id: 'v2', type: 'value_chart' }];
  const top = phoneStart(cards, false);
  assert.deepEqual([top.chart.id, top.figures.id, top.withChart, top.rest.map((c) => c.id)], ['v1', 'k', true, ['a', 'v2']]);
  assert.deepEqual(phoneStart([], true), { chart: null, figures: null, withChart: true, rest: [] });
  assert.equal(phoneStart([cards[0]], false).withChart, false);
});

test('long lists are cut, the own row stays, one row alone is never hidden', () => {
  const rows = Array.from({ length: 500 }, (_, i) => i);
  assert.equal(shorten(rows, 0), rows);
  assert.equal(shorten(rows.slice(0, 6), 5).length, 6);
  assert.deepEqual(shorten(rows, 5, (r) => r === 400), [0, 1, 2, 3, 4, 400]);
  assert.deepEqual(shorten([], 5), []);
});

test('the arrows reach a new, empty group; it cannot be moved itself', () => {
  const cards = [{ id: 'a' }, { id: 'b' }], groups = [{ id: 'g' }];
  assert.deepEqual(stepCard(cards, groups, 'b', 1), [{ id: 'a' }, { id: 'b', group: 'g' }]);
  assert.equal(stepGroup(cards, groups, 'g', -1), cards);
});

test('labels below a chart never run into each other', () => {
  assert.deepEqual(tickIndexes(101, 900, () => '22.12., 17:00'), [0, 25, 50, 75, 100]);
  assert.deepEqual(tickIndexes(101, 240, () => '22.12., 17:00'), [0, 50, 100]);   // a phone of 360 px
  assert.deepEqual(tickIndexes(101, 240, () => '17:00'), [0, 25, 50, 75, 100]);
  assert.deepEqual(tickIndexes(2, 240, () => '22.12.'), [0, 1]);
  assert.deepEqual(tickIndexes(500, 60, () => 'a very long label'), [0, 499]);
});
