// Stored market data at once, newer data by itself: the page's cache (frontend/src/cache.js) and the phone's own answers
// (frontend/src/local/) with invented prices and a slow or missing network. Run by tests/test_refreshing.py.
import assert from 'node:assert/strict';
import { test, mock } from 'node:test';
import { registerHooks } from 'node:module';
import { readFileSync } from 'node:fs';

const DAY = 864e5, SLOW = 120;
const iso = (ago) => new Date(Date.now() - ago * DAY).toISOString().slice(0, 10);
globalThis.disk = new Map();
globalThis.yahoo = { ms: 0, lag: 0, down: false, price: 10, sector: 'Technology', asked: [] };
yahoo.answer = async (url) => {
  yahoo.asked.push(url);
  await new Promise((done) => { setTimeout(done, yahoo.ms); });
  if (yahoo.down) throw new Error('no network');
  if (url.includes('/search')) return { quotes: [{ symbol: 'AAA.DE', quoteType: 'EQUITY' }] };
  const fx = url.includes('EURUSD'), halved = yahoo.halved && url.includes(yahoo.split);
  const close = fx ? 1.25 : halved ? yahoo.price / 2 : yahoo.price;
  const lag = url.includes('range=10y') ? yahoo.lag : 0; // daily rows that come late
  const timestamp = Array.from({ length: 60 - lag }, (_, i) => Math.floor((Date.now() - (59 - i) * DAY) / 1000));
  const splits = !(yahoo.late && url.includes('range=10y')) && (url.includes('SPLIT') || (yahoo.split && url.includes(yahoo.split))) ? { x: { date: Math.floor((Date.now() - (yahoo.split ? 0 : 30 * DAY)) / 1000), numerator: 2, denominator: 1 } } : {};
  return { chart: { result: [{ timestamp, events: { splits }, meta: { currency: url.includes('USB') ? 'USD' : 'EUR', regularMarketPrice: close },
    indicators: { quote: [{ close: timestamp.map(() => close) }] } }] } };
};
yahoo.text = async (url) => {
  if (!url.includes('quoteSummary')) return { status: 200, body: 'crumb' };
  await yahoo.answer(url);
  return { status: 200, body: JSON.stringify({ quoteSummary: { result: [{ assetProfile: { sector: yahoo.sector, country: 'Germany' }, price: { currency: 'EUR' },
    summaryDetail: { dividendRate: { raw: 1 } } }] } }) };
};
const stubs = {
  './net': 'export const getJson = (u) => yahoo.answer(u), getText = (u) => yahoo.text(u), httpGet = null, isNative = false, Native = {}, realFetch = null;',
  './db': `const copy = (v) => structuredClone(v);
    export const kvGet = async (k, d = null) => (disk.has(k) ? copy(disk.get(k)) : d), kvSet = async (k, v) => { disk.set(k, copy(v)); };
    export const kvUpdate = async (k, d, fn) => { const v = await fn(copy(disk.has(k) ? disk.get(k) : d)); disk.set(k, copy(v)); return v; };
    export const getSettings = () => kvGet('settings', {}), getSetting = async (k, d = null) => (await getSettings())[k] ?? d;
    export const setSetting = (k, v) => kvUpdate('settings', {}, (s) => ({ ...s, [k]: v }));
    export const getPositions = async (b) => (await kvGet('positions', [])).filter((p) => !b || p.broker === b);
    export const getTransactions = async (b) => (await kvGet('transactions', [])).filter((t) => !b || t.broker === b);
    export const updatePositionPrices = async () => {}, txDateKey = (d) => d, addTransaction = null, savePosition = null, deletePosition = null, clearAllPositions = null, setSettings = null;`,
};
const query = (url) => new URL(url).search;
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs && context.parentURL.includes('/local/')) return { url: `stub:${spec}${query(context.parentURL)}`, shortCircuit: true };
    if (!spec.startsWith('.') || /\.\w+(\?|$)/.test(spec) || !context.parentURL.includes('/frontend/')) return next(spec, context);
    return next(`${spec}.js${context.parentURL.includes('/local/') ? query(context.parentURL) : ''}`, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5).split('?')[0]], shortCircuit: true };
    if (/\.json(\?|$)/.test(url) && !context.importAttributes?.type) return { format: 'module', source: `export default ${readFileSync(new URL(url), 'utf8')}`, shortCircuit: true };
    return next(url, /\/frontend\/src\/.*\.js(\?|$)/.test(url) ? { ...context, format: 'module' } : context);
  },
});

const { load, put, peek, clear, follow, awaited, startOver, prefetch } = await import('../../frontend/src/cache.js');
let starts = 0;
/** The app after a new start: only the storage is left. */
async function start() {
  const n = `?${++starts}`;
  const P = await import(`../../frontend/src/local/portfolio.js${n}`);
  const { newView } = await import(`../../frontend/src/local/yahoo.js${n}`);
  const ask = async (make) => { const view = newView(), began = Date.now(); return { out: await make(P, view), view, ms: Date.now() - began }; };
  return { P, ask };
}
const pages = {
  portfolio: (P, v) => P.portfolioSummary(null, v), history: (P, v) => P.portfolioHistory(null, v), stats: (P, v) => P.portfolioStats(v),
  analytics: (P, v) => P.portfolioAnalytics(null, v), analysis: (P, v) => P.portfolioAnalysis(v), brokers: (P, v) => P.brokerHistories(v),
};
const age = (ms = 2 * DAY) => { for (const [k, v] of disk) if (/^(hist|fund|recent|bars|course)(:|$)/.test(k)) disk.set(k, { ...v, time: v.time - ms }); };
const settle = () => new Promise((done) => { setTimeout(done, SLOW * 8); });
const value = (h) => h.points.at(-2).value;
function depot() {
  disk.clear();
  Object.assign(yahoo, { ms: 0, lag: 0, down: false, price: 10, sector: 'Technology', asked: [] });
  const rows = [['A', 'XX000000AAA1', '', 10], ['B', 'XX000000USB1', 'USB', 5]];
  disk.set('positions', rows.map(([broker, isin, symbol, shares], i) => ({ id: i + 1, broker, isin, symbol, name: isin, shares, buy_price: 10, current_price: 12 })));
  disk.set('transactions', rows.map(([broker, isin,, shares], i) => ({ id: i + 1, broker, isin, name: isin, type: 'BUY', shares, price: 10, total_amount: shares * 10, date: iso(40) })));
}

test('phone: after a restart every page answers at once, newer values follow', async () => {
  depot();
  const first = await start();
  for (const make of Object.values(pages)) await first.ask(make);
  await settle();
  age();
  Object.assign(yahoo, { ms: SLOW, price: 20, sector: 'Energy', asked: [] });
  const app = await start();
  for (const [name, make] of Object.entries(pages)) {
    const { ms, view, out } = await app.ask(make);
    assert.ok(ms < SLOW, `${name} waited ${ms} ms`);
    assert.ok(view.refreshing, name);
    if (name === 'history') assert.equal(value(out), 10 * 10 + 5 * 8);
  }
  assert.equal(app.P.pricedShare(iso(1)), 0, 'the banner does not see a course of old prices');
  await settle();
  assert.equal(yahoo.asked.filter((u) => u.includes('AAA.DE') && u.includes('range=10y')).length, 1, 'one request per series');
  yahoo.asked = [];
  const { out, view } = await app.ask(pages.history);
  assert.equal(value(out), 10 * 20 + 5 * 16);
  assert.equal(view.refreshing, false);
  assert.equal((await app.ask(pages.analysis)).out.sectors[0].name, 'Energie & Öl');
  assert.deepEqual(yahoo.asked, []);
});

test('phone: without a network the old values stay and nothing is asked over and over', async () => {
  depot();
  await (await start()).ask(pages.history);
  age();
  yahoo.down = true;
  const app = await start();
  await app.ask(pages.history);
  await settle();
  yahoo.asked = [];
  const { out, view } = await app.ask(pages.history);
  assert.equal(value(out), 140);
  assert.equal(view.refreshing, false);
  assert.deepEqual(yahoo.asked, []);
});

test('phone: what never had an answer is not waited for again', async () => {
  depot();
  yahoo.down = true;
  const first = await start();
  for (const make of Object.values(pages)) await first.ask(make);
  Object.assign(yahoo, { down: false, ms: SLOW });
  const app = await start();
  for (const [name, make] of Object.entries(pages)) assert.ok((await app.ask(make)).ms < SLOW, name);
});

test('phone: a changed booking counts at once', async () => {
  depot();
  const app = await start();
  assert.equal(value((await app.ask(pages.history)).out), 140);
  disk.get('transactions')[0].shares = 4;
  disk.get('transactions')[0].total_amount = 40;
  assert.equal(value((await app.ask(pages.history)).out), 80);
});

const booking = (id, isin, type, shares, ago) => ({ id, broker: 'A', isin, name: isin, type, shares, price: 10, total_amount: shares * 10, date: iso(ago) });
const intraday = (P, v) => P.portfolioIntraday('1D', v);
const askedFor = (text) => yahoo.asked.filter((u) => u.includes(text)).length;

test('phone: a second start without a network shows the course and the day, with the last quotes', async () => {
  depot();
  const first = await start();
  const before = [await first.ask(pages.history), await first.ask(intraday), await first.ask(pages.brokers)].map((x) => x.out);
  age(3 * 3600e3);
  Object.assign(yahoo, { ms: SLOW, down: true, asked: [] });
  disk.get('positions')[0].current_price = 13;
  const app = await start();
  const shown = [];
  for (const make of [pages.history, intraday, pages.brokers]) {
    const { ms, out } = await app.ask(make);
    assert.ok(ms < SLOW, `waited ${ms} ms`);
    shown.push(out);
  }
  assert.deepEqual(shown[0].points.slice(0, -1), before[0].points.slice(0, -1));
  assert.equal(shown[0].points.at(-1).value, 10 * 13 + 5 * 12);
  assert.equal(shown[1].points.length, before[1].points.length);
  assert.ok(shown[1].points.length > 1);
  assert.deepEqual(shown[2].brokers.map((b) => b.points.length), before[2].brokers.map((b) => b.points.length));
  await settle();
  assert.equal((await app.ask(pages.history)).out.points.length, before[0].points.length, 'a failed renewal takes nothing away');
});

test('phone: one renewal per start, and none of the last days for what was sold before', async () => {
  depot();
  disk.get('transactions').push(booking(3, 'SOLD.DE', 'BUY', 3, 50), booking(4, 'SOLD.DE', 'SELL', 3, 20),
    booking(5, 'SPLIT.DE', 'BUY', 5, 50), booking(6, 'SPLIT.DE', 'SELL', 5, 20)); // 5 of 10 after the split: still held
  disk.set('symmap', { 'SOLD.DE': 'SOLD.DE', 'SPLIT.DE': 'SPLIT.DE' });
  yahoo.lag = 5;
  await (await start()).ask(pages.history);
  assert.equal(askedFor('SOLD.DE'), 1, 'its course until the sale');
  assert.equal(askedFor('SPLIT.DE'), 2);
  age(4 * DAY); // on a Monday two days would still know Friday
  Object.assign(yahoo, { ms: 5, price: 20, asked: [] });
  const app = await start();
  assert.equal(value((await app.ask(pages.history)).out), 10 * 10 + 5 * 8 + 5 * 10);
  await Promise.all([app.ask(pages.history), app.ask(pages.stats), app.ask(intraday)]);
  await settle();
  for (const range of ['10y', '5d']) assert.equal(askedFor(`AAA.DE?range=${range}`), 1, range);
  assert.equal(askedFor('SOLD.DE'), 0);
  yahoo.asked = [];
  const { out, view } = await app.ask(pages.history);
  assert.equal(view.refreshing, false);
  assert.equal(value(out), 10 * 20 + 5 * 16 + 5 * 20);
  assert.deepEqual(yahoo.asked, []);
});

test('phone: on another day the course goes on to that day, and a sale made since counts', async (t) => {
  t.after(() => mock.timers.reset());
  mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-12-17T12:00:00Z') }); // a Thursday
  depot();
  const { out } = await (await start()).ask(pages.history);
  mock.timers.setTime(Date.parse('2026-12-21T12:00:00Z'));
  yahoo.down = true;
  const app = await start();
  const later = (await app.ask(pages.history)).out;
  assert.deepEqual(later.points.slice(out.points.length).map((p) => p.date), ['2026-12-18', '2026-12-21']);
  assert.equal(later.points.at(-1).value, out.points.at(-1).value);
  assert.ok(Math.abs(later.points.at(-1).twr - out.points.at(-1).twr) < 0.01);
  disk.get('transactions').push({ ...booking(3, 'XX000000AAA1', 'SELL', 10, 0), total_amount: 120 });
  disk.get('positions').shift();
  const sold = (await app.ask(pages.history)).out.points.at(-1);
  assert.deepEqual([sold.date, sold.value], ['2026-12-21', 5 * 12]);
});

test('phone: bars of today wait for the closes after a split, the stored day is there at once', async () => {
  depot();
  const day = (P, v) => P.portfolioIntraday('1D', v);
  await (await start()).ask(day);
  age();
  for (const [k, v] of disk) if (/^course/.test(k)) disk.set(k, { ...v, day: iso(2) });
  Object.assign(yahoo, { price: 5, split: 'AAA.DE' }); // twice the shares, half the price
  const answer = yahoo.answer;
  yahoo.answer = async (url) => { if (/AAA.*range=10y/.test(url)) await new Promise((done) => { setTimeout(done, SLOW); }); return answer(url); }; // the closes come last
  const app = await start();
  const seen = [];
  try {
    for (let i = 0; i < 12; i++) {
      const { out, ms } = await app.ask(day);
      assert.ok(ms < SLOW, `waited ${ms} ms`);
      seen.push(out.points.at(1).value);
      await new Promise((done) => { setTimeout(done, SLOW / 4); });
    }
  } finally { Object.assign(yahoo, { answer, split: null }); }
  // 10 shares at 10 and 5 at 8, then 20 at 5 and 5 at 4: nothing in between, like 10 at 5
  assert.deepEqual([...new Set(seen)], [140, 120]);
});

test('phone: the yearly dividends are never those of other holdings', async () => {
  depot();
  const first = await start();
  assert.equal((await first.ask(pages.portfolio)).out.summary.annual_dividends, 15);
  await settle();
  for (const k of [...disk.keys()]) if (k.startsWith('fund')) disk.delete(k);
  yahoo.ms = 900;
  const again = await start();
  assert.equal((await again.ask(pages.portfolio)).out.summary.annual_dividends, 15);
  disk.set('positions', disk.get('positions').slice(0, 1));
  assert.equal((await again.ask(pages.portfolio)).out.summary.annual_dividends, null);
  await settle();
  await settle();
  assert.equal((await again.ask(pages.portfolio)).out.summary.annual_dividends, 10);
});

test('phone: a stock without an answer keeps its bars of today, but not for days', async () => {
  depot();
  await (await start()).ask(intraday);
  const answer = yahoo.answer;
  yahoo.answer = (url) => (url.includes('USB') ? Promise.reject(new Error('no answer')) : answer(url));
  try {
    for (const [days, left] of [[0, true], [3, false]]) {
      const kept = disk.get('bars:1D');
      kept.time -= 3600e3;
      kept.bars.XX000000USB1 = kept.bars.XX000000USB1.map(([, px]) => [new Date(Date.now() - days * DAY).toISOString().slice(0, 16), px]);
      await (await start()).ask(intraday);
      await new Promise((done) => { setTimeout(done, 50); });
      assert.ok(disk.get('bars:1D').time > Date.now() - 60e3);
      assert.equal(disk.get('bars:1D').bars.XX000000USB1.length > 0, left);
    }
  } finally { yahoo.answer = answer; }
});

test('phone: a kept course that cannot be read is made anew', async () => {
  for (const broken of [{}, [], 'x', { books: null, data: null }, { books: 'x', day: '2999-01-01', time: 4e12 }]) {
    depot();
    disk.set('course', broken);
    disk.set('bars:1D', broken);
    const app = await start();
    assert.equal(value((await app.ask(pages.history)).out), 140);
    assert.ok((await app.ask(intraday)).out.points.length);
    assert.notDeepEqual(disk.get('course'), broken, 'and kept');
  }
});

test('page: quotes are fetched once on opening and on coming back, not beside the interval', async (t) => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: 1e12 });
  t.after(() => mock.timers.reset());
  const { startTicker } = await import('../../frontend/src/live.js');
  const page = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const calls = [], state = {};
  let done = () => {};
  const run = (first) => { calls.push(first); return new Promise((ok) => { done = ok; }); };
  const answered = async () => { done(); for (let i = 0; i < 5; i++) await null; };
  const back = () => page.dispatchEvent(new Event('visibilitychange'));
  let stop = startTicker(0, run, { opening: true, state, page });
  assert.deepEqual(calls, [true], 'at once, although the interval is off');
  back();
  mock.timers.tick(3600e3);
  back();
  assert.equal(calls.length, 1, 'never two at a time');
  await answered();
  back();
  assert.deepEqual(calls, [true, false], 'and on coming back');
  await answered();
  back();
  assert.equal(calls.length, 2, 'not on every switch between apps');
  stop();
  stop = startTicker(60, run, { opening: true, state, page });
  assert.equal(calls.length, 2, 'choosing an interval is not a start');
  mock.timers.tick(50e3);
  back();
  await answered();
  assert.equal(calls.length, 3);
  mock.timers.tick(30e3);
  assert.equal(calls.length, 3, 'the interval counts from the return');
  mock.timers.tick(30e3);
  assert.equal(calls.length, 4);
  await answered();
  stop();
  mock.timers.tick(3600e3);
  back();
  assert.equal(calls.length, 4);
  startTicker(0, run, { page })();
  assert.equal(calls.length, 4, 'other views only follow their interval');
});

test('page: the note says from when old figures are', async () => {
  const { noteOf } = await import('../../frontend/src/freshNote.js');
  const now = Date.parse('2026-12-29T10:00:00Z'), note = (ago, more) => noteOf({ positions: [{ priced_at: now - ago }, { updated_at: '2020-01-01' }], seconds: 60, now, ...more });
  assert.deepEqual(note(DAY, { busy: true }), { key: 'fresh.updating', at: now - DAY });
  assert.deepEqual(note(DAY), { key: 'fresh.as_of', at: now - DAY });
  assert.equal(note(60e3, { busy: true }), null);
  assert.equal(note(60e3, { charts: true }).key, 'fresh.charts');
  for (const positions of [undefined, [], [{}], [{ updated_at: 'x' }]]) assert.equal(noteOf({ positions, charts: true, now }), null);
});

test('page: a marked answer is asked for again until the mark is gone, but not forever', async (t) => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  t.after(() => mock.timers.reset());
  let asked = 0, marked = 2;
  const pass = async (seconds) => { for (let i = 0; i < seconds; i++) { mock.timers.tick(1000); for (let n = 0; n < 20; n++) await null; } };
  const loader = async () => { asked++; return { n: asked, ...(asked <= marked && { refreshing: true }) }; };
  const got = [];
  const stop = follow([['/x', (v) => got.push(v.n)]]);
  await load('/x', loader);
  assert.equal(awaited('/x'), true);
  assert.deepEqual(got, [], 'the first answer belongs to whoever asked');
  await pass(600);
  assert.equal(asked, 3);
  assert.equal(awaited('/x'), false);
  assert.deepEqual(got, [2, 3]);
  assert.equal(peek('/x').n, 3);

  [asked, marked] = [0, Infinity];
  await load('/x');
  await pass(3600);
  const most = asked;
  assert.ok(most > 3 && most < 10, `${most} requests`);
  assert.equal(awaited('/x'), false, 'given up');
  await load('/x');
  await pass(3600);
  assert.equal(asked, most + 1, 'later answers with the mark do not start it anew');
  marked = 0;
  await load('/x');

  stop();
  put('/y', { refreshing: true });
  clear();
  await pass(60);
  assert.equal(peek('/y'), undefined, 'a locked app asks for nothing');
});

test('another currency: no amount of before stays, not even one that was on its way', async () => {
  clear();
  let answer = 'EUR', slow;
  const asked = [];
  const ask = (key) => () => { asked.push(key); const now = answer; return key === '/api/slow' ? new Promise((done) => { slow = () => done(now); }) : Promise.resolve(now); };
  for (const key of ['/api/portfolio', '/api/market/hot-stocks', '/api/currency', '/api/comparisons', 'widget#1']) await prefetch(key, ask(key));
  const waiting = load('/api/slow', ask('/api/slow'));
  const early = slow;
  answer = 'CHF';
  startOver();
  assert.deepEqual(['/api/portfolio', '/api/market/hot-stocks', '/api/slow', 'widget#1'].map(peek), [undefined, undefined, undefined, undefined]);
  assert.deepEqual([peek('/api/currency'), peek('/api/comparisons')], ['EUR', 'EUR'], 'no amounts in these');
  early();                                    // the answer in the old currency arrives now
  await new Promise((done) => { setTimeout(done, 5); });
  assert.equal(peek('/api/slow'), undefined);
  slow();
  assert.equal(await waiting, 'CHF');
  await prefetch('/api/portfolio');
  assert.equal(peek('/api/portfolio'), 'CHF');
});

test('comparisons in another currency: a price follows its rates, interest stays that of the euro area', async () => {
  disk.clear();
  Object.assign(yahoo, { ms: 0, lag: 0, down: false, price: 10, split: null });
  const rows = (...r) => ({ time: Date.now(), rows: r.map(([ago, rate]) => [iso(ago), rate]) });
  disk.set('ecb:CHF', rows([40, 1], [35, 1], [30, 1], [25, 0.95], [17, 0.95], [9, 0.95], [1, 0.9]));
  disk.set('ecb:USD', rows([40, 1], [30, 1], [21, 1], [12, 1], [1, 2]));
  const { compareReturns } = await import('../../frontend/src/local/compare.js?currency');
  const items = [{ type: 'price', symbol: 'AAA.DE' }, { type: 'price', symbol: 'USB', ccy: 'USD' }, { type: 'price', symbol: '^IDX' }, { type: 'rate', rate: 2 }].map((source) => ({ name: 'x', source }));
  const returns = async (ccy, from = 30) => (await compareReturns(iso(from), iso(0), items, null, ccy)).map((r) => [Math.round(r.ret * 100) / 100, r.euro]);
  const interest = (await returns())[3][0];
  assert.deepEqual(await returns(), [[0, undefined], [0, undefined], [0, undefined], [interest, undefined]]);
  assert.deepEqual(await returns('CHF'), [[-10, undefined], [-10, undefined], [0, undefined], [interest, true]]);
  assert.deepEqual((await returns('USD')).slice(0, 2), [[100, undefined], [0, undefined]], 'quoted in the chosen currency: its own prices');
});

test('comparisons: inflation comes from the series that goes on after 2025, not from what was kept of the old one', async (t) => {
  disk.clear();
  disk.set('cmp:hicp:DE', { time: Date.now(), data: [{ month: '2025-01', close: 130 }, { month: '2025-12', close: 131 }] });
  const asked = [], answer = yahoo.answer;
  t.after(() => { yahoo.answer = answer; });
  yahoo.answer = async (url) => {
    asked.push(new URL(url));
    return { value: { 0: 100, 1: 102, 3: 105 }, dimension: { time: { category: { index: { '2025-06': 0, '2025-12': 1, '2026-01': 2, '2026-11': 3 } } } } };
  };
  const { compareReturns } = await import('../../frontend/src/local/compare.js?inflation');
  const ask = async (from, to) => { const [r] = await compareReturns(from, to, [{ name: 'x', source: { type: 'hicp', geo: 'DE' } }]); return [Math.round(r.ret * 100) / 100, JSON.stringify(r.note).includes('2026/11')]; };
  assert.deepEqual(await ask('2025-06-10', '2026-12-31'), [5, true]);
  assert.deepEqual(await ask('2025-06-10', '2026-01-20'), [2, true], 'a month without a value: the one before');
  assert.deepEqual([asked.length, asked[0].pathname.split('/').pop(), asked[0].searchParams.get('coicop18'), asked[0].searchParams.get('unit')], [1, 'prc_hicp_minr', 'TOTAL', 'I25']);
});

/** AAA splits 2:1 after its daily prices were stored: half the price, and the bookings count twice. */
function splitToday(more) { Object.assign(yahoo, { split: 'AAA.DE', halved: true, asked: [], ...more }); }
async function warmed() {
  depot();
  Object.assign(yahoo, { split: null, halved: false, late: false });
  const { P } = await start();
  const Y = await import(`../../frontend/src/local/yahoo.js?${starts}`);
  for (const rng of ['1D', '1W', '1M']) await P.portfolioIntraday(rng);
  return { P, Y };
}
const dailies = () => yahoo.asked.filter((u) => u.includes('range=10y') && !u.includes('=X') && !u.includes('%3DX')).length;
const values = (r) => [...new Set(r.points.slice(0, -1).map((p) => p.value))]; // without the live point

test('phone: a split renews the daily prices of its share at once, and nothing else is fetched more', async () => {
  for (const rng of ['1D', '1W', '1M']) {
    const { P } = await warmed();
    yahoo.asked = [];
    assert.deepEqual(values(await P.portfolioIntraday(rng)), [140], rng);
    assert.equal(dailies(), 0, 'no split, no daily rows again');
    splitToday();
    const { P: later } = await start(); // the bars asked for just before are gone, the stored daily prices are not
    assert.deepEqual(values(await later.portfolioIntraday(rng)), [140], rng);
    assert.equal(dailies(), 1, rng);
    yahoo.asked = [];
    assert.deepEqual(values(await later.portfolioIntraday(rng)), [140], rng);
    assert.equal(dailies(), 0, 'renewed once');
  }
});

test('phone: a split seen by the live quote counts on the pages that answer from the device', async () => {
  const { P, Y } = await warmed();
  const { newView } = Y;
  await P.portfolioIntraday('1W', newView());
  splitToday();
  await Y.quote('AAA.DE');
  assert.deepEqual(values(await P.portfolioIntraday('1W', newView())), [140]);
  assert.equal(dailies(), 1);
});

test('phone: daily rows that list a split late or not at all are not asked for on every call', async () => {
  await warmed();
  splitToday({ late: true });
  const { P } = await start();
  for (let i = 0; i < 3; i++) await P.portfolioIntraday('1W');
  assert.equal(dailies(), 1);
});

test('phone: without an answer after a split the stored prices stay and are not hammered', async () => {
  const { P, Y } = await warmed();
  splitToday();
  await Y.quote('AAA.DE');
  yahoo.down = true;
  for (let i = 0; i < 3; i++) assert.ok((await Y.history('AAA.DE')).rows.length);
  assert.equal(dailies(), 1);
});

test('phone: filled recent days from before a split are not used after it', async () => {
  depot();
  Object.assign(yahoo, { split: null, halved: false, late: false, lag: 5 }); // the last days come from 15-minute bars
  const { P } = await start();
  assert.deepEqual(values(await P.portfolioHistory()), [140]);
  splitToday({ lag: 5 });
  await P.portfolioIntraday('1M');
  assert.deepEqual(values(await P.portfolioHistory()), [140]);
});
