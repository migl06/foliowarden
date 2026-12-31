import { test } from 'node:test';
import assert from 'node:assert/strict';
import { updates, version, LATEST } from '../../frontend/src/local/updateCheck.js';

const DAY = 86400;
function app({ installed = '0.9.0', tag = 'v0.10.0', stored = {} } = {}) {
  const s = { stored, asked: [], now: 1e9, answer: () => ({ status: 200, body: JSON.stringify({ tag_name: tag, html_url: 'https://evil.example' }) }) };
  s.up = updates({ load: async () => s.stored, update: async (fn) => { s.stored = fn(s.stored); },
    get: async (url) => { s.asked.push(url); return s.answer(); }, installed, now: () => s.now });
  return s;
}

test('nothing is asked unless switched on or pressed', async () => {
  const s = app();
  assert.deepEqual([(await s.up.view()).status, s.asked.length], ['none', 0]);
  const v = await s.up.checkNow();
  assert.deepEqual([v.newer, v.url, s.asked[0]], [true, 'https://github.com/migl06/foliowarden/releases/tag/v0.10.0', LATEST]);
});

test('once a week, after a failure once a day, also with a clock that was ahead', async () => {
  const s = app();
  await Promise.all([s.up.setWeekly(true), s.up.view(), s.up.view()]);
  assert.equal(s.asked.length, 1);
  s.now += 7 * DAY - 1; await s.up.view(); assert.equal(s.asked.length, 1);
  s.answer = () => { throw new Error('offline'); };
  s.now += 1; assert.equal((await s.up.view()).newer, true); // what was known stays
  s.now += DAY - 1; await s.up.view(); assert.equal(s.asked.length, 2);
  s.now += 1; await s.up.view(); assert.equal(s.asked.length, 3);
  s.now -= 30 * DAY; await s.up.view(); assert.equal(s.asked.length, 4);
});

test('unreadable is unknown', async () => {
  for (const body of ['', 'null', '[]', '{', '{"tag_name":5}', '{"tag_name":"1.0"}', '{"tag_name":"v1.0.0/../x"}', `{"tag_name":"${'9'.repeat(10000)}.0.0"}`]) {
    const s = app({ stored: { latest: '9.0.0' } });
    s.answer = () => ({ status: 200, body });
    const v = await s.up.checkNow();
    assert.ok(v.status === 'unknown' || (v.status === 'newer' && v.latest === '9.0.0'), body.slice(0, 40));
  }
  const s = app({ installed: '1.0.0', tag: '1.0.0' });
  assert.equal((await s.up.checkNow()).status, 'current');
  s.answer = () => ({ status: 404, body: '{"tag_name":"v2.0.0"}' });
  assert.equal((await s.up.checkNow()).status, 'unknown');
  assert.equal((await app({ installed: '' }).up.checkNow()).status, 'unknown');
  assert.equal(version(null), null);
  assert.equal((await app({ stored: null }).up.view()).weekly, false);
});
