// The lock in the browser (frontend/src/lock.js), with a made-up page and server.
import assert from 'node:assert/strict';
import { test, mock } from 'node:test';

const events = {};
const sent = [];
const server = { on: true, locked: false, remaining: 60 };
const tabs = [];
let reloads = 0, refuse = false;

const clock = () => mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'] });
clock();
globalThis.BroadcastChannel = class { constructor() { tabs.push(this); this.out = []; } postMessage(m) { this.out.push(m); } addEventListener(_, f) { this.hear = (data) => f({ data }); } };
const listen = (type, f) => { events[type] = f; };
globalThis.document = { title: '+123,45 € • FolioWarden', visibilityState: 'visible', addEventListener: listen, documentElement: { style: {} }, querySelector: () => ({}) };
globalThis.location = { reload: () => { reloads++; } };
globalThis.window = {
  addEventListener: listen,
  fetch: async (url, init) => {
    sent.push(url);
    if (url === '/api/lock/now') server.locked = true;
    const locked = refuse && url === '/api/portfolio';
    if (locked) server.locked = true;
    return { ok: !locked, status: locked ? 401 : 200, headers: new Map(locked ? [['x-app-locked', '1']] : []), json: async () => ({ ...server }), init };
  },
};
const { APP } = await import('../../frontend/src/i18n.js');
const { peek, put } = await import('../../frontend/src/cache.js');
const settle = async () => { for (let i = 0; i < 50; i++) await null; };
const pass = async (ms, step = 1000) => { for (let i = 0; i < ms; i += step) { mock.timers.tick(step); await settle(); } };
const count = (url) => sent.filter((u) => u === url).length;

/** A freshly loaded page. */
async function open(name) {
  Object.assign(server, { on: true, locked: false, remaining: 60 });
  sent.length = 0; reloads = 0; refuse = false;
  const lock = await import(`../../frontend/src/lock.js?${name}`);
  const page = { cleared: 0, saved: 0 };
  await lock.askLock();
  put('/api/portfolio', { value: 123.45 });
  document.title = '+123,45 € • FolioWarden';
  lock.watchLock(() => { page.cleared++; });
  lock.beforeLock(() => { page.saved++; });
  return { ...lock, page, channel: tabs.at(-1) };
}
const gone = ({ page }) => {
  assert.equal(page.cleared, 1);
  assert.equal(peek('/api/portfolio'), undefined);
  assert.equal(document.title, APP);
};
// the page of the last test is closed: its timers and its fetch are gone
const fetchOf = window.fetch;
const fresh = () => { window.fetch = fetchOf; mock.timers.reset(); clock(); };

test('use is reported, but not more than every five seconds, and nothing else counts', async () => {
  const lock = await open('use');
  await pass(20000);
  assert.equal(count('/api/lock/activity'), 0);
  events.keydown({ isTrusted: false });
  assert.equal(count('/api/lock/activity'), 0);
  for (let i = 0; i < 40; i++) { events.wheel({ isTrusted: true }); await pass(100, 100); }
  assert.equal(count('/api/lock/activity'), 1);
  await pass(5000);
  assert.equal(count('/api/lock/activity'), 2);      // what came in between is not lost
  assert.equal(lock.page.cleared, 0);
  fresh();
});

test('without use it stores what is unsaved, then everything disappears', async () => {
  const lock = await open('idle');
  await pass(50000);
  assert.equal(lock.page.cleared, 0);
  server.remaining = 3;
  await pass(9000);
  gone(lock);
  assert.equal(lock.page.saved, 1);
  assert.equal(count('/api/lock/now'), 1);
  assert.ok(lock.channel.out.includes('lock'));
  await pass(2000);
  assert.equal(reloads, 1);
  fresh();
});

test('use in another tab keeps this one open', async () => {
  const lock = await open('other');
  server.remaining = 55;
  await pass(200000);
  assert.equal(lock.page.cleared, 0);
  fresh();
});

test('a refusal of the server and a word from another tab clear the page at once', async () => {
  let lock = await open('refused');
  refuse = true;
  await window.fetch('/api/portfolio');
  gone(lock);
  await pass(1000);
  assert.deepEqual([reloads, count('/api/lock/now')], [1, 0]);
  fresh();

  lock = await open('told');
  lock.channel.hear('lock');
  gone(lock);
  await pass(1000);
  assert.equal(reloads, 0);      // not while the other tab is still storing
  server.locked = true;
  await pass(1000);
  assert.equal(reloads, 1);
  fresh();
});
