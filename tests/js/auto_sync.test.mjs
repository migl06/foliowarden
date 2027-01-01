// The phone's automatic sync (frontend/src/local/backup.js, background.js) with the storage and the native bridge replaced.
// Run by tests/test_phone_auto_sync.py, or: node --test tests/js/auto_sync.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `const m = globalThis.store;
    export const dataProblem = async () => globalThis.keyProblem || null;
    export const kvGet = async (k, d = null) => (m.has(k) ? structuredClone(m.get(k)) : d);
    export const kvSet = async (k, v) => { m.set(k, structuredClone(v)); };
    export const kvDel = async (k) => { m.delete(k); };
    export const kvReplace = async (keys, make) => { for (const [k, v] of Object.entries(await make())) if (v === undefined) m.delete(k); else m.set(k, structuredClone(v)); };
    export const kvUpdate = async (k, d, fn) => { const v = await fn(await kvGet(k, d)); await kvSet(k, v); return v; };
    export const getPositions = async () => kvGet('positions', []);
    export const getTransactions = async () => kvGet('transactions', []);
    export const getSettings = async () => kvGet('settings', {});
    export const getSetting = async (k, d) => (await getSettings())[k] ?? d;
    export const txDateKey = (d) => (d.includes('.') ? d.split('.').reverse().join('-') : d.slice(0, 10));
    export const setSetting = async (k, v) => kvSet('settings', { ...(await getSettings()), [k]: v });`,
  './net': `export const isNative = true;
    export const Native = { notify: async (n) => { globalThis.shown.push(n.title); return { shown: true }; }, requestNotificationPermission: async () => {} };
    export const realFetch = async () => { throw new Error('no network'); };
    export const getJson = async () => { throw new Error('offline'); };
    export const pcSync = async (args) => globalThis.pc(JSON.parse(args.request));`,
  './fx': 'export const iso = (d) => d; export const rates = async () => ({ latest: () => null });',
  './market': 'export const liveQuote = async () => null; export const resolveSymbol = async (s) => s; export const updateAllQuotes = async () => [];',
  './yahoo': '',
  './quant': 'export const features = () => ({}); export const round = (v) => v;',
  './advisor': 'export const run = async () => ({}); export const nextRun = async () => null; export const checkRules = async () => [];',
  './widget': 'export const refreshWidget = async () => {};',
  './portfolio': `export const portfolioIntraday = async () => ({ points: [] }); export const portfolioHistory = async () => ({ points: globalThis.points || [] }); export const pricedShare = () => 1; export const symbolCloses = async () => ({ closes: {}, splits: [] }); export const symbolBars = async () => []; export const courseFresh = () => globalThis.fresh ?? true;`.replace('({ points: [] })', '({ points: globalThis.bars || [] })'),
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

globalThis.store = new Map();
globalThis.shown = [];
const local = '../../frontend/src/local';
const BK = await import(`${local}/backup.js`);
const BG = await import(`${local}/background.js`);

const pos = (shares) => [{ id: 1, broker: 'Beispielbank', isin: 'XX0000000001', shares, buy_price: 10 }];
const data = (shares, extra = {}) => ({ app: 'DepotLive', positions: pos(shares), transactions: [], settings: {}, alerts: [], ...extra });
const full = (shares, stamp, extra) => ({ ok: true, stamp, depot_at: 1000, data: data(shares, extra) });
const answer = (reply) => { const seen = []; globalThis.pc = (req) => { seen.push(req); if (reply instanceof Error) throw reply; return { body: JSON.stringify(reply) }; }; return seen; };
const get = (k) => store.get(k);

beforeEach(() => { store.clear(); store.set('pc_link', { id: 'x' }); });

test('imports once, then only asks whether anything changed', async () => {
  let seen = answer(full(1, 'a'));
  assert.equal((await BK.autoSync('open')).imported, true);
  assert.equal(seen[0].have, undefined);
  seen = answer({ ok: true, unchanged: true, stamp: 'a' });
  const before = get('pc_sync_state').checked_at;
  assert.equal((await BK.autoSync('open')).unchanged, true);
  assert.equal(seen[0].have, 'a');
  assert.ok(get('pc_sync_state').checked_at >= before);
  seen = answer(full(1, 'a'));
  await BK.syncWithPc();   // by hand: always everything
  assert.equal(seen[0].have, undefined);
});

test('the currency goes along, the newer choice wins, an older PC changes nothing', async () => {
  const at = (day, currency) => ({ currency_config: JSON.stringify({ updated_at: `${day}T00:00:00.000Z`, currency }) });
  const mine = at('2026-05-05', 'CHF');
  store.set('settings', mine);
  const seen = answer(full(1, 'a'));      // an older PC: no word about a currency
  for (const sync of [() => BK.autoSync('open'), () => BK.syncWithPc(), () => BK.importData(data(1))]) {
    await sync();
    assert.equal(get('settings').currency_config, mine.currency_config);
  }
  assert.equal(seen[0].currency_config.currency, 'CHF');
  answer(full(1, 'b', { settings: at('2026-01-01', 'USD') }));
  await BK.autoSync('open');
  assert.equal(get('settings').currency_config, mine.currency_config);
  answer(full(1, 'c', { settings: at('2999-01-01', 'JPY') }));
  await BK.autoSync('open');
  assert.equal(JSON.parse(get('settings').currency_config).currency, 'JPY');
  assert.equal(JSON.parse((await BK.exportData()).settings.currency_config).currency, 'JPY');
  await BK.importData(data(1, { settings: mine }));      // a file by hand: what it says
  await BK.restorePrevious();
  assert.equal(JSON.parse(get('settings').currency_config).currency, 'JPY');
});

test('amounts of a broker in dollars come along; a PC that does not know them takes none away', async () => {
  const told = { orig_currency: 'USD', orig_amount: 125, orig_price: 25, orig_fees: 0, orig_taxes: 0, orig_rate: 1.25, orig_source: 'bank' };
  const tx = (extra) => ({ id: 1, broker: 'Beispielbank', isin: 'XX0000000001', type: 'BUY', shares: 5, price: 20, total_amount: 100, date: '02.03.2026', order_no: 'A1', ...extra });
  const old = (extra) => full(5, 'b', { transactions: [tx({ date: '2026-03-02', ...extra })] });
  answer(full(5, 'a', { transactions: [tx(told)] }));
  await BK.autoSync('open');
  for (const sync of [() => BK.autoSync('open'), () => BK.syncWithPc()]) {
    answer(old());
    await sync();
    assert.deepEqual(get('transactions'), [tx({ date: '2026-03-02', ...told })]);
  }
  for (const changed of [{ total_amount: 90 }, { shares: 4 }, { type: 'SELL' }, { order_no: 'A2' }]) {      // corrected there: the dollars no longer fit
    answer(old(changed));
    await BK.syncWithPc();
    assert.equal(get('transactions')[0].orig_currency, undefined, JSON.stringify(changed));
    answer(full(5, 'a', { transactions: [tx(told)] }));
    await BK.syncWithPc();
  }
  const file = structuredClone(await BK.exportData());
  await BK.importData(data(5, { transactions: [tx()] }));      // a file by hand: what it says, also one of before
  assert.deepEqual(get('transactions'), [tx()]);
  await BK.importData(file);
  assert.deepEqual(get('transactions'), [tx(told)]);
});

test('coming back to the app tries at most every 5 minutes', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now: 1e12 });
  const seen = answer({ ok: true, unchanged: true, stamp: 'a' });
  await BK.autoSync('open');
  assert.equal(await BK.autoSync('resume'), null);
  t.mock.timers.tick(BK.RESUME_GAP_MS);
  assert.ok(await BK.autoSync('resume'));
  assert.equal(seen.length, 2);
});

test('switched off, not paired or busy: nothing is sent', async () => {
  const seen = answer(full(1, 'a'));
  assert.equal(await BK.autoSync('open', { busy: () => true }), null);
  await BK.setAuto(false);
  assert.equal(await BK.autoSync('background'), null);
  await BK.setAuto(true);
  store.delete('pc_link');
  assert.equal(await BK.autoSync('background'), null);
  assert.equal(seen.length, 0);
});

test('an unreachable PC is quiet, a refused import is remembered and tried again', async () => {
  answer(new Error('PC nicht erreichbar'));
  assert.equal((await BK.autoSync('open')).success, false);
  assert.equal(get('pc_sync_state'), undefined);
  store.set('positions', pos(1));
  answer({ ok: true, stamp: 'b', data: data(1, { positions: [] }) });
  await BK.autoSync('open');
  assert.equal(get('pc_sync_state').error.k, 'backup.shrunk');   // a msg(): shown in the app's language
  assert.equal(get('pc_sync_state').stamp, undefined);
  assert.equal(get('positions').length, 1);
});

test('keeps a depot the phone fetched later than the PC, until asked by hand', async () => {
  store.set('positions', pos(5));
  store.set('local_depot_at', 2000 * 1000);
  answer(full(1, 'a', { watchlists: { lists: [], removed: {} }, sim_snapshot: { n: 1 } }));
  await BK.autoSync('open');
  assert.equal(get('positions')[0].shares, 5);
  assert.deepEqual(get('sim_snapshot'), { n: 1 });
  assert.equal(get('pc_sync_state').kept, true);
  answer({ ...full(2, 'b'), depot_at: 3000 });   // the PC fetched afterwards
  await BK.autoSync('open');
  assert.equal(get('positions')[0].shares, 2);
  assert.equal(store.has('local_depot_at'), false);
  store.set('local_depot_at', 9000 * 1000);
  answer(full(3, 'c'));
  await BK.syncWithPc();
  assert.equal(get('positions')[0].shares, 3);
});

test('a statement read on the phone survives a later broker fetch on the PC that does not know it', async () => {
  const tx = (extra) => ({ broker: 'Beispielbank', isin: 'XX0000000001', type: 'BUY', shares: 3, price: 5, date: '02.03.2026', order_no: null, ...extra });
  const mine = tx({ id: 9, created_at: '2026-03-03T10:00:00.000Z' });
  const older = tx({ id: 1, date: '01.02.2026', created_at: '2026-02-02T10:00:00.000000' });   // came from the PC, deleted there since
  store.set('positions', pos(5));
  store.set('transactions', [older, mine]);
  store.set('pc_sync_state', { stamp: 'z' });
  answer({ ...full(1, 'a', { transactions: [tx({ id: 2, date: '05.05.2026' })] }), depot_at: 9e9 });
  await BK.autoSync('open');
  assert.equal(get('transactions').length, 2);
  assert.equal(get('pc_sync_state').kept, true);
  answer({ ...full(2, 'b', { transactions: [tx({ id: 2, date: '2026-03-02' })] }), depot_at: 9e9 });   // now the PC has it, too
  await BK.autoSync('open');
  assert.equal(get('transactions').length, 1);
  assert.equal(get('positions')[0].shares, 2);
  assert.equal(get('pc_sync_state').kept, false);
});

test('keeps the phone\'s own settings and alerts and the version to go back to', async () => {
  store.set('positions', pos(1));
  store.set('settings', { advisor_last_run: 'then', ui_config: 'old' });
  store.set('alerts', [{ id: 1, key: 'a', read: 1 }]);
  store.set('import_prev', 'older');
  answer(full(1, 'a', { settings: { ui_config: 'new' }, alerts: [{ id: 1, key: 'a', read: 0 }, { id: 2, key: 'b', read: 0 }] }));
  await BK.autoSync('open');
  assert.deepEqual(get('settings'), { advisor_last_run: 'then', ui_config: 'new' });
  assert.deepEqual(get('alerts'), [{ id: 1, key: 'a', read: 1 }, { id: 2, key: 'b', read: 0 }]);
  assert.equal(get('import_prev'), 'older');   // same depot: nothing to go back to
  answer(full(2, 'b'));
  await BK.autoSync('open');
  assert.equal(get('import_prev').data.positions[0].shares, 1);
});

test('an automatic sync keeps the prices the phone fetched itself', async () => {
  const priced = (price, amount, extra) => [{ ...pos(1)[0], current_price: price, day_change_amount: amount, ...extra }];
  store.set('positions', priced(20, 0.6, { priced_at: Date.now() - 3600e3 }));
  answer(full(2, 'a', { positions: [{ ...priced(21, 1)[0], shares: 2 }] }));   // the PC's older quote
  await BK.autoSync('open');
  const got = get('positions')[0];
  assert.deepEqual([got.shares, got.current_price, got.day_change_amount], [2, 20, 0.6]);
  store.set('positions', priced(20, 0.6, { priced_at: Date.now() - 5 * 24 * 3600e3 }));   // not renewed for days
  answer(full(1, 'b', { positions: priced(21, 1) }));
  await BK.autoSync('open');
  assert.equal(get('positions')[0].current_price, 21);
  store.set('positions', priced(20, 0.6, { priced_at: Date.now() }));
  answer(full(1, 'c', { positions: priced(21, 1) }));
  await BK.syncWithPc();   // by hand: exactly what the PC has
  assert.equal(get('positions')[0].current_price, 21);
});

test('the background worker also wakes at night while syncing by itself', async () => {
  const night = new Date(2026, 11, 26, 3, 0);   // a Saturday
  assert.equal((await BG.nextBackgroundRun(night)).valueOf(), night.getTime() + BG.BG_INTERVAL_MS);
  await BK.setAuto(false);
  assert.ok((await BG.nextBackgroundRun(night)) > night.getTime() + 24 * 3600e3);
});

const N = await import(`${local}/notify.js`);

test('notifications: off on the first start, own alarms kept switched off, the newer choice wins', async () => {
  store.set('alert_rules', { rules: [{ id: 'r', enabled: true, updated_at: '2026-01-01T00:00:00.000Z' }], removed: {} });
  store.set('settings', { alerts_enabled: 'true' });
  await N.migrate();
  assert.equal(get('alert_rules').rules[0].enabled, false);
  assert.equal(get('alert_rules').rules[0].updated_at, '2026-01-01T00:00:00.000Z');
  assert.equal(await N.analysisNeeded(), false);
  assert.equal(await N.inApp(), false);
  await N.save({ weight: { on: true } });
  const mine = get('settings').notify_config;
  const older = JSON.stringify({ updated_at: '2000-01-01T00:00:00.000Z', kinds: {} });
  await BK.importData(data(1, { settings: { notify_config: older } }), { auto: true });
  assert.equal(get('settings').notify_config, mine);
  const newer = JSON.stringify({ updated_at: '2999-01-01T00:00:00.000Z', kinds: {} });
  await BK.importData(data(1, { settings: { notify_config: newer } }), { auto: true });
  assert.equal(get('settings').notify_config, newer);
});

test('tax: the newer answers win, together with the allowance written along for older versions', async () => {
  const at = (day, allowance) => ({ tax_config: JSON.stringify({ updated_at: `${day}T00:00:00.000Z`, church: 'BY', allowance }), sparerpauschbetrag: String(allowance) });
  store.set('settings', at('2026-05-05', 500));
  await BK.importData(data(1, { settings: at('2000-01-01', 1) }), { auto: true });
  assert.deepEqual([get('settings').tax_config, get('settings').sparerpauschbetrag], [at('2026-05-05', 500).tax_config, '500']);
  await BK.importData(data(1, { settings: at('2999-01-01', 2) }), { auto: true });
  assert.deepEqual([get('settings').tax_config, get('settings').sparerpauschbetrag], [at('2999-01-01', 2).tax_config, '2']);
});

test('a new round of the AI on the PC is told on the phone, if asked for', async () => {
  answer(full(1, 'a'));
  await BK.autoSync('open');
  await N.save({ ki_done: { on: true, system: true } });
  const settings = { notify_config: get('settings').notify_config };
  shown.length = 0;
  answer(full(1, 'b', { settings, alerts: [{ id: 1, key: 'ki_done:x', type: 'ki_done', active: 1, title: 'fertig', message: '' }] }));
  await BK.autoSync('open');
  await BK.autoSync('open');
  assert.deepEqual(shown, ['fertig']);
});

const S = await import(`${local}/surprise.js`);
const TODAY = new Date().toLocaleDateString('sv-SE');
const dayBefore = (n) => new Date(Date.parse(TODAY) - n * 864e5).toISOString().slice(0, 10);
const event = (extra) => ({ tone: 'win', kind: 'turnaround', date: TODAY, change: 25, profit: 300, amount: -30, live: true, more: [], spark: [1, 300], day: TODAY, ...extra });
const news = (...events) => ({ ok: true, unchanged: true, stamp: 'a', surprise_events: { real: events } });
/** A course whose last completed day is the best one. */
const course = () => Array.from({ length: 60 }, (_, i) => dayBefore(60 - i)).reduce((all, date) => {
  const last = date === S.lastCompleted(TODAY), profit = (all.at(-1)?.profit || 0) + (last ? 500 : S.tradingDays([{ date, profit: 1 }], TODAY).length * 10);
  return [...all, { date, profit }];
}, []);

test('banner: first the PC, then the phone: once, with the content of the PC and without prices', async () => {
  answer(news(event()));
  await BK.autoSync('open');
  assert.equal(await S.news(), `real:${TODAY}:win.turnaround`);
  const found = await S.claim();
  assert.deepEqual([found.kind, found.change, found.spark], ['turnaround', 25, [1, 300]]);
  await BK.autoSync('open');   // the PC names it again
  assert.equal(await S.claim(), null);
});

test('banner: first the phone, then the PC: it goes there with its content, what the PC has seen does not count', async (t) => {
  globalThis.points = course();
  t.after(() => { delete globalThis.points; });
  const seen = answer({ ok: true, unchanged: true, stamp: 'a', banner_day: TODAY, seen: [`${S.lastCompleted(TODAY)}:win.record`],
    surprise_depots: { sim: { banner_day: TODAY, seen: [] } } });   // an older PC
  await BK.autoSync('open');
  const found = await S.claim();
  assert.equal(found.kind, 'record');
  await BK.autoSync('open');
  assert.deepEqual(seen.at(-1).surprise_events.real, [{ ...found, day: TODAY }]);
  assert.ok(!('seen' in seen.at(-1)) && !('banner_day' in seen.at(-1)));
  assert.equal(await S.claim(), null);
});

test('banner: a PC that does not answer holds nothing up', async (t) => {
  globalThis.points = course();
  t.after(() => { delete globalThis.points; });
  let release;
  globalThis.pc = () => new Promise((done) => { release = () => done({ body: JSON.stringify({ ok: true, unchanged: true, stamp: 'a' }) }); });
  const began = Date.now();
  assert.equal((await S.claim()).kind, 'record');
  assert.ok(Date.now() - began < 1000);
  while (!release) await new Promise((done) => { setTimeout(done, 5); });
  globalThis.pc = async () => ({ body: JSON.stringify({ ok: true, unchanged: true, stamp: 'a' }) });
  release();
  await BK.autoSync('open');   // waits for the one under way
});

test('banner: nothing from yesterday, nothing broken, nothing that is switched off', async () => {
  const old = dayBefore(1);
  answer(news(event({ day: old, date: old }), event({ date: old }), event({ kind: 'newer' }), event({ amount: null }), event({ change: 1e300 }), null, 7));
  await BK.autoSync('open');
  assert.deepEqual(await S.events(), {});
  for (const bad of [null, undefined, 5, [], { real: 5 }, { real: [null] }]) await S.receive(bad);
  store.set('surprise_events', { real: [event({ day: old, date: old })] });   // came in time, not seen
  assert.equal(await S.claim(), null);
  await S.save({ off: ['win.turnaround'] });
  await S.receive({ real: [event({ more: [event({ kind: 'high' })] })] });
  assert.equal((await S.claim()).kind, 'high');
  await S.receive({ real: [event({ kind: 'swing', tone: 'loss', days: 12 })] });
  await S.save({ win: false, loss: false });
  assert.equal(await S.claim(), null);
});

test('banner: what was shown before the update or before an import does not come again', async (t) => {
  globalThis.points = course();
  t.after(() => { delete globalThis.points; });
  store.set('settings', { surprise_banner_day: TODAY, surprise_seen: JSON.stringify([`${TODAY}:win.turnaround`]) });   // kept there before
  answer(full(1, 'a', { settings: { surprise_banner_day: '', surprise_seen: '[]' } }));
  await BK.syncWithPc();   // by hand: replaces all settings
  await S.receive({ real: [event()] });
  assert.equal(await S.claim(), null);
});

test('banner: without a network the course is not asked for with every price update', async (t) => {
  t.after(() => { delete globalThis.fresh; delete globalThis.points; });
  answer({ ok: true, unchanged: true, stamp: 'a' });
  await S.claim();
  globalThis.fresh = false;
  globalThis.points = course();
  assert.equal(await S.claim(), null);
  await S.receive({ real: [event()] });
  assert.equal((await S.claim()).kind, 'turnaround');   // what came from the PC needs none
});

test('banner: asked after every price update, hourly prices are not fetched each time', async (t) => {
  const { askFor, newState } = await import('../../frontend/src/bannerAsk.js');
  const s = newState(), answers = [null, { kind: 'high' }, null];
  let sent = 0, free;
  const ask = (how) => askFor(s, () => { sent += 1; return new Promise((done) => { free = () => done(answers.shift()); }); }, { today: 'a', time: 1e12, ...how });
  const first = ask();
  await null;
  assert.equal(ask({ now: true }), first);   // one at a time
  free();
  await first;
  const second = ask();   // the update meanwhile is not forgotten
  await null;
  free();
  await second;
  assert.deepEqual([sent, s.shown.kind], [2, 'high']);
  assert.equal(ask({ now: true }), null);   // its scene is still to be seen
  s.moment = false;
  assert.equal(ask({ visible: false }), null);
  const third = ask();
  await null;
  free();
  await third;
  assert.equal(ask(), null);   // nothing new, no five minutes over
  assert.equal(s.shown.kind, 'high');
  const failed = askFor(s, async () => { throw new Error('offline'); }, { now: true, today: 'b', time: 1e12 });
  assert.equal(s.shown, null);   // another day
  await failed;
  assert.ok(ask({ today: 'b' }));
});

test('the automatic sync keeps the newer choice about banner and sayings', async () => {
  await S.save({ quotes: false });
  answer(full(1, 'b', { settings: { surprise_config: JSON.stringify({ updated_at: '2000-01-01', quotes: true }) } }));
  await BK.autoSync('open');
  assert.equal((await S.config()).quotes, false);
});

test('a background run without the data key ends at once and touches nothing', async (t) => {
  const seen = answer(full(1, 'a')), done = [];
  globalThis.window = { DepotBg: { log() {}, done: (at) => done.push(at) } };
  globalThis.keyProblem = 'lost';
  t.after(() => { delete globalThis.window; delete globalThis.keyProblem; });
  await BG.runBackgroundJob();
  assert.equal(done.length, 1);
  assert.ok(done[0] > Date.now());
  assert.equal(seen.length, 0);
  assert.deepEqual([...store.keys()], ['pc_link']);
});
