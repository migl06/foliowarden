// The phone's copy of the Sim-Depot: "today" only counts on the day the PC made the copy.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { currentDay } from '../../frontend/src/local/simDay.js';

const account = () => ({
  snapshot_saved_at: '2026-12-23T12:00:00',
  portfolio: { summary: { total_value: 1000, day_change_amount: 5, day_change_percent: 0.5 },
    positions: [{ symbol: 'AAA', day_change_amount: 1, day_change_percent: 1, day_change_total: 5, sim: { symbol: 'AAA', day_pct: 1 } }] },
  sim: { positions: [{ symbol: 'AAA', day_pct: 1 }] },
});

test('same day: unchanged', () => {
  const a = account();
  assert.equal(currentDay(a, new Date('2026-12-23T18:00:00')), a);
});

test('a copy of an earlier day has no day change', () => {
  const got = currentDay(account(), new Date('2026-12-26T12:00:00'));
  assert.equal(got.portfolio.summary.day_change_amount, null);
  assert.equal(got.portfolio.summary.day_change_percent, null);
  assert.equal(got.portfolio.summary.total_value, 1000);
  const p = got.portfolio.positions[0];
  assert.deepEqual([p.day_change_amount, p.day_change_percent, p.day_change_total, p.sim.day_pct, got.sim.positions[0].day_pct], [null, null, null, null, null]);
});

test('errors and empty depots pass through', () => {
  const failed = { status: 400 };
  assert.equal(currentDay(failed), failed);
});
