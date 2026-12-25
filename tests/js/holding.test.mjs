import { test } from 'node:test';
import assert from 'node:assert/strict';
import { freeFrom, holdingKind, schedule } from '../../frontend/src/holding.js';

const day = (s) => new Date(freeFrom(s)).toISOString().slice(0, 10);

test('tax-free only after more than a year', () => {
  assert.equal(day('2025-03-10'), '2026-03-11');
  assert.equal(day('10.03.2025'), '2026-03-11');
  assert.equal(day('2025-12-31'), '2027-01-01');
  assert.equal(day('2024-02-29'), '2025-03-01');
  assert.equal(day('2027-02-28'), '2028-02-29');
});

test('days still to wait', () => {
  const lots = [{ date: '2025-03-10', shares: 1 }, { date: '2024-01-02', shares: 2 }];
  assert.deepEqual(schedule(lots, new Date(2026, 2, 10)).map((l) => l.days), [1, 0]);
  assert.deepEqual(schedule(lots, new Date(2026, 2, 11)).map((l) => l.days), [0, 0]);
});

test('what counts', () => {
  assert.equal(holdingKind({ isin: 'DE000A0S9GB0', name: 'Xetra-Gold' }), 'yes');
  assert.equal(holdingKind({ isin: 'XX1', name: 'Example Physical Silver ETC' }), 'ask');
  assert.equal(holdingKind({ isin: 'XX2', name: 'Example Gold Miners UCITS ETF' }), 'no');
  assert.equal(holdingKind({ isin: 'XX3', name: 'Morgan Stanley' }), 'no');
  assert.equal(holdingKind({ isin: 'XX1', name: 'Example Physical Silver ETC' }, { XX1: 'yes' }), 'yes');
  assert.equal(holdingKind({ isin: 'DE000A0S9GB0', name: 'Xetra-Gold' }, { DE000A0S9GB0: 'no' }), 'no');
});
