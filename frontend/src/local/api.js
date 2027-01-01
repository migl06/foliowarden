// On-device replacement for the FastAPI server: intercepts fetch('/api/...') and answers locally.
import * as db from './db';
import * as M from './market';
import * as P from './portfolio';
import { viewed } from './yahoo';
import * as A from './advisor';
import * as BT from './backtest';
import { getStats } from './stats';
import { httpGet, realFetch } from './net';
import { updates } from './updateCheck';
import * as SYNC from './sync';
import * as PL from './plugins';
import * as BK from './backup';
import * as WL from './watchlists';
import * as AR from './alertRules';
import * as N from './notify';
import * as S from './surprise';
import * as C from './comparisons';
import * as D from './dashboards';
import * as DM from './depotMarks';
import { benchmarkLine } from './compare';
import * as TX from './tax';
import * as TS from './taxSettings';
import * as L from './language';
import * as CU from './currency';
import * as CV from './converted';
import * as FX from './fx';
import * as LK from './lock';
import { currentDay } from './simDay';
import * as KI from './kiValues';
import { known } from '../currency.js';
import { t, tx } from '../i18n';

const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
const fail = (status, detail) => json({ detail }, status);

async function body(init) {
  const b = init?.body;
  if (!b) return {};
  if (typeof b === 'string') { try { return JSON.parse(b); } catch { return {}; } }
  return b; // FormData
}

const routes = [];
const on = (method, pattern, fn) => routes.push({ method, re: new RegExp(`^${pattern}$`), fn });

/* the optional password */
on('GET', '/api/lock', () => LK.state());
on('POST', '/api/lock/(\\w+)', async ({ m, b }) => {
  try { return await LK.run(m[1], b); } catch (e) { return fail(e.status || 400, e.status ? e.message : t('common.failed')); }
});

/* portfolio */
/** An answer that may rest on stored market data; while newer data is on its way it says so, and the page asks again (cache.js). */
const shown = (make) => (req) => viewed(async (view) => ({ ...await make(req, view) }));
/** The same in the chosen currency (converted.js), which the answer names; in euro it says nothing about it. */
const depot = (make) => shown(async (req, view) => { const fx = await CV.depot(view); return CV.marked(await make(req, view, fx), fx); });
on('GET', '/api/portfolio', depot(({ q }, view, fx) => P.portfolioSummary(q.get('broker'), view, fx)));
on('GET', '/api/portfolio/analytics', depot(({ q }, view, fx) => P.portfolioAnalytics(q.get('broker'), view, fx)));
on('POST', '/api/portfolio/refresh-prices', depot(async (_, view, fx) => { await M.updateAllQuotes(); return P.portfolioSummary(null, view, fx); }));
on('GET', '/api/portfolio/analysis', depot((_, view, fx) => P.portfolioAnalysis(view, fx)));
on('GET', '/api/portfolio/health-check', async () => CV.advised(await A.healthCheck(), 'items', await CV.depot()));
// a line for the value chart, in the currency of the depot it is drawn with
on('GET', '/api/portfolio/benchmark', shown(async (req, view) => CV.line(await benchmark(req, view), await CV.asked(req.q.get('currency'), view))));
async function benchmark({ q }, view) {
  const id = q.get('id') || '';
  if (id === 'real') return { id, points: (await P.portfolioHistory(null, view)).points.map((p) => ({ date: p.date, close: p.value })) };
  if (id === 'sim_ki' || id === 'sim_regel') {
    const points = (await db.kvGet('sim_snapshot', null))?.books?.[id.slice(4)]?.account?.history?.points || [];
    return { id, points: points.map((p) => ({ date: p.date, close: p.value })) };
  }
  const item = (await C.config()).items.find((i) => i.id === id) || C.CATALOG[id];
  const source = item && (item.line || item.source);
  const line = source?.type === 'price' ? await benchmarkLine(source, q.get('range'), view).catch(() => ({ points: [] })) : { points: [] };
  return { id, label: item?.name || id, ...line };
}
on('GET', '/api/portfolio/history/brokers', depot((_, view, fx) => P.brokerHistories(view, fx)));
const course = depot(({ q }, view, fx) => (['1D', '1W', '1M'].includes(q.get('range')) ? P.portfolioIntraday(q.get('range'), view, fx) : P.portfolioHistory(null, view, fx)));
const inEuro = shown((_, view) => P.portfolioHistory(null, view)); // to stand beside the simulation, whatever is chosen
on('GET', '/api/portfolio/history', (req) => (req.q.get('currency') === 'EUR' ? inEuro(req) : course(req)));
on('GET', '/api/portfolio/stats', depot((_, view, fx) => P.portfolioStats(view, fx)));
on('GET', '/api/portfolio/closed-trades', async ({ q }) => { const fx = await CV.depot(); return CV.marked(await P.closedTrades(q.get('broker'), fx), fx); });

/* research */
on('GET', '/api/search', async ({ q }) => ({ results: (q.get('q') || '').trim() ? CV.listed(await M.searchStocks(q.get('q'), Number(q.get('limit')) || 10), await CV.newest()) : [] }));
on('GET', '/api/market/hot-stocks', async () => CV.traded(await M.hotStocks(), await CV.newest()));
on('GET', '/api/analysts/radar', async () => ({ radar: CV.listed(await M.analystRadar(), await CV.newest()) }));
on('GET', '/api/swing-trades', async () => ({ swings: CV.listed(await M.swingRadar(), await CV.newest()) }));
on('GET', '/api/stock-analysis/(.+)', async ({ m, q }) => {
  try { return CV.stock(await M.stockAnalysis(decodeURIComponent(m[1]), q.get('period') || '1mo'), await CV.newest()); } catch { return fail(404, t('err.stock')); }
});

/* watchlists */
on('GET', '/api/watchlists', async () => { const fx = await CV.newest(); return CV.marked(await WL.withQuotes(fx), fx); });
on('POST', '/api/watchlists', ({ b }) => WL.create(b.name, b.private));
on('POST', '/api/watchlists/([^/]+)/update', ({ m, b }) => WL.updateList(decodeURIComponent(m[1]), b));
on('DELETE', '/api/watchlists/([^/]+)', ({ m }) => WL.remove(decodeURIComponent(m[1])));
on('POST', '/api/watchlists/([^/]+)/items', ({ m, b }) => WL.addItem(decodeURIComponent(m[1]), b));
on('DELETE', '/api/watchlists/([^/]+)/items/([^/]+)', ({ m }) => WL.removeItem(decodeURIComponent(m[1]), decodeURIComponent(m[2])));

/* own alert rules */
on('GET', '/api/alert-rules', async () => ({ rules: (await AR.load()).rules, metrics: Object.fromEntries(Object.entries(AR.METRICS).map(([k, unit]) => [k, { label: t(`metric.${k}`), unit }])) }));
on('POST', '/api/alert-rules', async ({ b }) => {
  const rule = await AR.upsert(b, 'app');
  if (b.enabled && !(await N.on('alarms'))) await N.save({ alarms: { on: true } });   // switching an alarm on is asking to be told
  return rule;
});
on('DELETE', '/api/alert-rules/([^/]+)', ({ m }) => AR.remove(decodeURIComponent(m[1])));
on('POST', '/api/alert-rules/check', async () => ({ fired: await A.checkRules() }));

/* positions & transactions */
// Positions are read-only: they come exclusively from the broker sync and PDF statements.
const READ_ONLY = () => fail(403, t('err.read_only'));
on('POST', '/api/positions', READ_ONLY);
on('PUT', '/api/positions/(\\d+)', READ_ONLY);
on('DELETE', '/api/positions/(\\d+)', READ_ONLY);
on('POST', '/api/positions/clear-all', READ_ONLY);
on('GET', '/api/transactions', async ({ q }) => CV.bookings(await db.getTransactions(q.get('broker'), q.get('all') ? null : 500), await CV.depot()));
on('POST', '/api/transactions/upload-pdf', ({ b }) => SYNC.importPdfFiles(b));

/* plugins */
on('GET', '/api/plugins', () => PL.installed());
on('GET', '/api/plugins/shop', () => PL.shop());
on('GET', '/api/plugins/([a-z0-9-]+)/code', ({ m }) => PL.code(m[1]));
on('POST', '/api/plugins/([a-z0-9-]+)/install', ({ m }) => PL.install(m[1]));
on('POST', '/api/plugins/([a-z0-9-]+)/remove', ({ m }) => PL.remove(m[1]));
on('POST', '/api/plugins/([a-z0-9-]+)/start', ({ m }) => PL.start(m[1]));
on('POST', '/api/plugins/run/([\\w-]+)/step/(\\w+)', ({ m, b }) => PL.step(m[1], m[2], b));
on('POST', '/api/plugins/run/([\\w-]+)/finish', ({ m, b }) => PL.finish(m[1], b));
on('POST', '/api/plugins/run/([\\w-]+)/end', ({ m }) => PL.end(m[1], true));

/* settings & ui */
on('GET', '/api/settings', async () => ({ sync_mode: 'manual', local_mode: true, surprise_news: await S.news() }));
on('POST', '/api/settings', () => ({ success: true, message: t('common.settings_saved') }));
on('GET', '/api/depot-marks', () => DM.view());
on('POST', '/api/depot-marks', ({ b }) => DM.save(b.marks));
on('GET', '/api/comparisons', () => C.view());
on('POST', '/api/comparisons', ({ b }) => C.save(b.items));
on('GET', '/api/dashboards', () => D.view());
on('POST', '/api/dashboards', async ({ b }) => {
  try { return { success: true, dashboards: await D.save(b.depot, b.dashboards) }; } catch (e) { if (e.status) return fail(e.status, e.message); throw e; }
});
on('GET', '/api/language', () => L.settings());
on('POST', '/api/language', ({ b }) => L.save(b));
on('GET', '/api/currency', () => CU.view());
on('POST', '/api/currency', async ({ b }) => { try { return await CU.save(b.currency); } catch { return fail(400, t('err.currency')); } });
on('GET', '/api/currency/rate', shown(async ({ q }, view) => {
  const of = q.get('of');      // another currency than the chosen one, for a target typed in it
  if (of) {
    if (!known(of)) throw new Error(t('err.currency'));
    const now = (await FX.rates(of, view)).latest();
    return { currency: of, rate: now?.rate ?? null, day: now?.day ?? null };
  }
  const { currency } = await CU.view(), found = (await FX.rates(currency, view)).latest(), gap = await CV.missing(view);
  // missing: why the depot stays in euro all the same (converted.js)
  return { currency, rate: found?.rate ?? null, day: found?.day ?? null, ...(gap ? { missing: gap.day } : {}) };
}));

/* is there a newer version; per device, so it is not among the settings that come from the PC */
const UPDATE = updates({
  load: () => db.kvGet('update_check', {}), update: (fn) => db.kvUpdate('update_check', {}, fn),
  get: (url) => httpGet(url, { timeoutMs: 5000 }), installed: typeof __APP_VERSION__ === 'undefined' ? '' : __APP_VERSION__,
});
on('GET', '/api/update', () => UPDATE.view());
on('POST', '/api/update', ({ b }) => UPDATE.setWeekly(b.weekly));
on('POST', '/api/update/check', () => UPDATE.checkNow());

/* advisor & alerts */
on('GET', '/api/advisor', async () => {
  const alerts = await N.visible(await A.listAlerts(true));
  const res = await A.lastResult();
  const nxt = await A.nextRun();
  return CV.advised({ bell: await N.inApp(), alerts, unread: alerts.filter((a) => !a.read).length, holdings: res.holdings || [], candidates: res.candidates || [], backtest: await getStats(),
    run: res.run || {}, next_run: nxt ? nxt.toISOString() : null, running: A.STATE.running, backtest_state: BT.STATE }, 'holdings', await CV.depot());
});
on('POST', '/api/advisor/run', () => {
  if (A.STATE.running) return { started: false, message: t('sig.already') };
  A.run('manual').catch(() => {});
  return { started: true };
});
on('GET', '/api/alerts', async ({ q }) => { const alerts = await N.visible(await A.listAlerts(q.get('all') !== 'true', Number(q.get('limit')) || 100)); return { alerts, unread: alerts.filter((a) => a.active && !a.read).length }; });
on('POST', '/api/alerts/read-all', async () => { await A.markRead(null); return { success: true }; });
on('POST', '/api/alerts/(\\d+)/read', async ({ m }) => { await A.markRead(m[1]); return { success: true }; });
on('POST', '/api/alerts/(\\d+)/dismiss', async ({ m }) => { await A.dismiss(m[1]); return { success: true }; });
on('GET', '/api/notifications', async () => ({ kinds: await N.config() }));
on('POST', '/api/notifications', async ({ b }) => {
  const kinds = await N.save(b.kinds);
  if (Object.values(kinds).some((k) => k.on && k.system)) await N.askPermission();
  await SYNC.scheduleBackground();
  return { kinds };
});
on('GET', '/api/surprise', async () => ({ ...(await S.config()), banner_day: await S.bannerDay() }));
on('POST', '/api/surprise', ({ b }) => S.save(b));
on('POST', '/api/surprise/banner', async ({ b }) => ({ banner: await S.claim(b?.depot || 'real') }));
on('GET', '/api/alerts/settings', () => A.alertSettings());
on('POST', '/api/alerts/settings', async ({ b }) => {
  const allowed = Object.keys(A.DEFAULTS);
  await db.setSettings(Object.fromEntries(Object.entries(b).filter(([k]) => allowed.includes(k)).map(([k, v]) => [k, typeof v === 'boolean' ? String(v) : String(v ?? '').trim()])));
  await SYNC.scheduleBackground();
  return { success: true };
});
on('POST', '/api/alerts/test', () => A.testPush());
on('GET', '/api/backtest', async () => ({ stats: await getStats(), state: BT.STATE }));
on('POST', '/api/backtest/run', () => { if (BT.STATE.running) return { started: false }; BT.runBacktest().catch(() => {}); return { started: true }; });

/* tax & costs (computed from the stored transactions) */
on('GET', '/api/tax/summary', shown((_, view) => TX.taxSummary(view)));
on('GET', '/api/tax/yearly', shown((_, view) => TX.taxYearly(view)));
on('GET', '/api/tax/lots', () => TX.openLots());
on('POST', '/api/tax/simulate', async ({ b }) => { try { return await TX.taxSimulate(b); } catch (e) { return fail(404, e.message); } });
on('GET', '/api/tax/settings', () => TS.view());
on('POST', '/api/tax/settings', async ({ b }) => { try { return await TX.setTax(b); } catch { return fail(400, t('err.tax_setting')); } });
on('POST', '/api/tax/profiles/check', async () => { try { return await TX.checkProfiles(); } catch (e) { return fail(502, e.message); } });
on('POST', '/api/tax/profiles/apply', async ({ b }) => { try { return await TX.applyProfiles(b?.files); } catch (e) { return fail(409, e.message); } });
on('GET', '/api/costs/yearly', async () => { const fx = await CV.depot(); return CV.marked(await TX.costsYearly(fx), fx); });

/* Sim-Depot: the phone only shows the data copied from the PC; the rounds run on the PC */
const simSnap = () => db.kvGet('sim_snapshot', null);
const simPart = async (pick) => {
  const snap = await simSnap();
  const v = snap && pick(snap);
  if (!v) return fail(400, t('sim.phone_no_data'));
  return v.error ? fail(400, v.error) : { ...v, snapshot_saved_at: snap.saved_at };
};
const bookOf = (q) => (q.get('book') === 'regel' ? 'regel' : q.get('book') === 'live' ? 'live' : 'ki');
on('GET', '/api/sim', () => simPart((s) => s.status));
on('GET', '/api/sim/account', async ({ q }) => currentDay(await simPart((s) => s.books?.[bookOf(q)]?.account)));
on('GET', '/api/sim/account/analysis', ({ q }) => simPart((s) => s.books?.[bookOf(q)]?.analysis));
on('GET', '/api/sim/ledger', () => simPart((s) => s.ledger));
on('GET', '/api/sim/history', () => simPart((s) => s.history));
const PC_ONLY = () => fail(400, t('sim.pc_only'));
on('POST', '/api/sim/start', PC_ONLY);
on('POST', '/api/sim/end', PC_ONLY);
on('POST', '/api/sim/agent/run', PC_ONLY);
on('POST', '/api/live/start', PC_ONLY);
on('POST', '/api/live/end', PC_ONLY);
on('POST', '/api/live/agent/run', PC_ONLY);
/* the PC's data check does not exist here; only the real-money connection state travels with the snapshot (for the tab and its banner) */
on('GET', '/api/health', async () => ({ ok: true, problems: [], live: (await simSnap())?.live || { configured: false } }));

/* AI cards: the values of the last sync, nothing is calculated or asked here */
on('POST', '/api/ki/data', ({ b }) => KI.data(b.cards));

/* backup */
on('GET', '/api/backup/export', () => BK.exportData());
on('POST', '/api/backup/import', ({ b }) => BK.importData(b));
on('GET', '/api/backup/paired', () => BK.pcStatus());
on('POST', '/api/backup/auto', async ({ b }) => { const r = await BK.setAuto(b.on); await SYNC.scheduleBackground(); return r; });
on('POST', '/api/backup/device-sync', async ({ b }) => {
  const r = await BK.syncWithPc(b);
  if (b.qr) await SYNC.scheduleBackground();   // from now on the background worker syncs too
  return r;
});
on('POST', '/api/backup/save-file', () => BK.saveBackupFile());
on('POST', '/api/backup/restore-previous', () => BK.restorePrevious());

export async function handle(url, init = {}) {
  const u = new URL(url, 'https://localhost');
  const method = (init.method || 'GET').toUpperCase();
  for (const r of routes) {
    if (r.method !== method) continue;
    const m = u.pathname.match(r.re);
    if (!m) continue;
    try {
      const out = await r.fn({ m, q: u.searchParams, b: await body(init) });
      return out instanceof Response ? out : json(out ?? {});
    } catch (e) {
      console.error('local api', method, u.pathname, e);
      return fail(500, String(e?.message || e));
    }
  }
  return fail(404, t('err.not_on_phone', { path: `${method} ${u.pathname}` }));
}

/** Route /api/* to the on-device engine (everything else, e.g. /api/dev/proxy, goes to the network). */
export function installLocalApi() {
  window.fetch = (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    const path = url.startsWith('http') ? new URL(url).pathname : url;
    const local = path.startsWith('/api/') && !path.startsWith('/api/dev/') && (!url.startsWith('http') || new URL(url).host === location.host);
    return local ? handle(url, init) : realFetch(input, init);
  };
  window.__depotLocal = true;
}
