import assert from 'node:assert/strict';
import { test } from 'node:test';
import { tradegateHolidays } from '../../frontend/src/local/tradingCalendar.js';

test('lists the weekday holidays the widget must not fetch quotes on', () => {
  const days = tradegateHolidays(new Date('2026-12-21T12:00:00Z'), 14);
  assert.deepEqual(days, ['2026-12-24', '2026-12-25', '2026-12-31', '2027-01-01']);
});

test('starts with the German date, not the UTC one', () => {
  assert.deepEqual(tradegateHolidays(new Date('2026-12-24T23:30:00Z'), 1), ['2026-12-25']);
});
