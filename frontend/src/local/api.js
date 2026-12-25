// On-device replacement for the FastAPI server: intercepts fetch('/api/...') and answers locally.
import * as db from './db';
import * as M from './market';
import * as P from './portfolio';
import * as A from './advisor';
import * as BT from './backtest';
import { getStats } from './stats';
import { realFetch } from './net';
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
import { linePoints } from './compare';
import * as TX from './tax';
import * as L from './language';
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

/* portfolio */
on('GET', '/api/portfolio', ({ q }) => P.portfolioSummary(q.get('broker')));
on('GET', '/api/portfolio/analytics', ({ q }) => P.portfolioAnalytics(q.get('broker')));
on('POST', '/api/portfolio/refresh-prices', async () => { await M.updateAllQuotes(); return P.portfolioSummary(); });
on('GET', '/api/portfolio/analysis', () => P.portfolioAnalysis());
on('GET', '/api/portfolio/health-check', () => A.healthCheck());
on('GET', '/api/portfolio/benchmark', async ({ q }) => {
  const id = q.get('id') || '';
  if (id === 'real') return { id, points: (await P.portfolioHistory()).points.map((p) => ({ date: p.date, close: p.value })) };
  if (id === 'sim_ki' || id === 'sim_regel') {
    const points = (await db.kvGet('sim_snapshot', null))?.books?.[id.slice(4)]?.account?.history?.points || [];
    return { id, points: points.map((p) => ({ date: p.date, close: p.value })) };
  }
  const item = (await C.config()).items.find((i) => i.id === id) || C.CATALOG[id];
  const source = item && (item.line || item.source);
  return { id, label: item?.name || id, ...(source?.type === 'price' ? await linePoints(source) : { points: [] }) };
});
on('GET', '/api/portfolio/history', ({ q }) => (['1D', '1W', '1M'].includes(q.get('range')) ? P.portfolioIntraday(q.get('range')) : P.portfolioHistory()));
on('GET', '/api/portfolio/stats', () => P.portfolioStats());
on('GET', '/api/portfolio/closed-trades', ({ q }) => P.closedTrades(q.get('broker')));

/* research */
on('GET', '/api/search', async ({ q }) => ({ results: (q.get('q') || '').trim() ? await M.searchStocks(q.get('q'), Number(q.get('limit')) || 10) : [] }));
on('GET', '/api/analysts/radar', async () => ({ radar: await M.analystRadar() }));
on('GET', '/api/swing-trades', async () => ({ swings: await M.swingRadar() }));
on('GET', '/api/stock-analysis/(.+)', async ({ m, q }) => {
  try { return await M.stockAnalysis(decodeURIComponent(m[1]), q.get('period') || '1mo'); } catch { return fail(404, t('err.stock')); }
});

/* watchlists */
on('GET', '/api/watchlists', () => WL.withQuotes());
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
on('GET', '/api/transactions', ({ q }) => db.getTransactions(q.get('broker'), 500));
on('POST', '/api/transactions/upload-pdf', ({ b }) => SYNC.importPdfFiles(b));

/* broker sync */
on('GET', '/api/sync/status', async () => ({ state: Object.fromEntries(Object.entries(SYNC.STATE).map(([k, s]) => [k, { ...s, message: tx(s.message) }])), logs: await db.getLatestSyncLogs(10), settings: { sync_mode: 'manual', bank_last_sync: await db.getSetting('bank_last_sync', 'Nie') } }));
on('POST', '/api/sync/musterbroker/trigger', ({ b }) => SYNC.startmusterbroker(b));
on('POST', '/api/sync/musterbroker/submit-2fa', () => ({ success: true }));
on('POST', '/api/sync/musterbroker/cancel', () => SYNC.cancel('musterbroker'));
on('POST', '/api/sync/bank/trigger', ({ b }) => SYNC.startBank(b));
on('POST', '/api/sync/bank/confirm-2fa', () => ({ success: true }));
on('POST', '/api/sync/bank/submit-2fa', () => ({ success: true }));
on('POST', '/api/sync/bank/cancel', () => SYNC.cancel('bank'));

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
on('GET', '/api/settings', async () => {
  const s = await db.getSettings();
  return { sync_mode: 'manual', bank_user: s.bank_user || '', bank_configured: s.bank_configured || 'false', bank_last_sync: s.bank_last_sync || 'Nie',
    mb_user: s.mb_user || '', mb_last_sync: s.mb_last_sync || 'Nie', mb_postbox_from: s.mb_postbox_from || '01.01.2020', fints_product_id: '', local_mode: true };
});
on('POST', '/api/settings', async ({ b }) => {
  const patch = {};
  if (b.bank_user != null) { patch.bank_user = b.bank_user; patch.bank_configured = b.bank_user ? 'true' : 'false'; }
  if (b.mb_user != null) patch.mb_user = b.mb_user;
  await db.setSettings(patch);
  return { success: true, message: t('common.settings_saved') };
});
on('GET', '/api/depot-marks', () => DM.view());
on('POST', '/api/depot-marks', ({ b }) => DM.save(b.marks));
on('GET', '/api/comparisons', () => C.view());
on('POST', '/api/comparisons', ({ b }) => C.save(b.items));
on('GET', '/api/dashboards', () => D.view());
on('POST', '/api/dashboards', async ({ b }) => ({ success: true, dashboards: await D.save(b.depot, b.dashboards) }));
on('GET', '/api/language', () => L.settings());
on('POST', '/api/language', ({ b }) => L.save(b));
on('GET', '/api/network-info', () => ({ local_mode: true }));

/* advisor & alerts */
on('GET', '/api/advisor', async () => {
  const alerts = await N.visible(await A.listAlerts(true));
  const res = await A.lastResult();
  const nxt = await A.nextRun();
  return { bell: await N.inApp(), alerts, unread: alerts.filter((a) => !a.read).length, holdings: res.holdings || [], candidates: res.candidates || [], backtest: await getStats(),
    run: res.run || {}, next_run: nxt ? nxt.toISOString() : null, running: A.STATE.running, backtest_state: BT.STATE };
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
on('POST', '/api/surprise/banner', async () => ({ banner: await S.claim() }));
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
on('GET', '/api/tax/summary', () => TX.taxSummary());
on('GET', '/api/tax/yearly', () => TX.taxYearly());
on('GET', '/api/tax/lots', () => TX.openLots());
on('POST', '/api/tax/simulate', async ({ b }) => { try { return await TX.taxSimulate(b); } catch (e) { return fail(404, e.message); } });
on('POST', '/api/tax/settings', ({ b }) => TX.setAllowance(b.sparerpauschbetrag));
on('GET', '/api/costs/yearly', () => TX.costsYearly());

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
on('GET', '/api/sim/account', ({ q }) => simPart((s) => s.books?.[bookOf(q)]?.account));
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
