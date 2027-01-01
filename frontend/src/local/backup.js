// Backup: export all on-device data as JSON, import it again (or import the PC server's export).
import { kvGet, kvSet, kvReplace, txDateKey } from './db';
import { Native, isNative, pcSync } from './net';
import { merge as mergeWatchlists } from './watchlists';
import { merge as mergeRules } from './alertRules';
import * as N from './notify';
import * as S from './surprise';
import * as M from './depotMarks';
import * as C from './comparisons';
import * as CU from './currency';
import { ORIG } from '../currency.js';
import * as KI from './kiValues';
import { APP, t, msg, tx } from '../i18n';

const KEYS = ['positions', 'transactions', 'settings', 'alerts', 'sync_logs', 'seq', 'symmap', 'advisor_last', 'watchlists', 'alert_rules', 'sim_snapshot', 'device_rules'];

export async function exportData() {
  const out = { app: 'DepotLive', version: 1, exported_at: new Date().toISOString() };
  for (const k of KEYS) out[k] = await kvGet(k, null);
  return out;
}

/** What an import replaces, kept for one generation so a bad import can be taken back (restorePrevious). */
const PREV_KEY = 'import_prev';
const PREV_KEYS = ['positions', 'transactions', 'settings', 'sync_logs', 'seq'];

export async function restorePrevious() {
  let prev;
  await kvReplace([PREV_KEY, ...PREV_KEYS], async () => {
    prev = await kvGet(PREV_KEY, null);
    if (!prev) throw new Error(t('backup.no_previous'));
    return Object.fromEntries(PREV_KEYS.filter((k) => prev.data[k] != null).map((k) => [k, prev.data[k]]));
  });
  return { success: true, message: t('backup.restored', { time: { date: prev.saved_at, f: 'full' } }) };
}

const depotShape = (positions, transactions) => JSON.stringify([
  (positions || []).map((p) => `${p.broker}|${p.isin}|${p.shares}|${p.buy_price}`).sort(),
  (transactions || []).map((t) => `${t.broker}|${t.isin}|${t.type}|${t.shares}|${t.price}|${t.date}`).sort(),
]);

/** The automatic sync must not undo what was done on the phone: its own settings stay where the PC has none, and its alerts
 * stay (replacing them would notify the same hint again); only alerts the phone doesn't know yet are added. */
async function keepPhoneState(data) {
  const out = { ...data };
  const settings = (await kvGet('settings', {})) || {};
  out.settings = { ...settings, ...(data.settings || {}) };
  // notifications: whoever chose last wins
  const chosen = (text) => { try { return JSON.parse(text).updated_at || ''; } catch { return ''; } };
  if (settings.notify_config && chosen(settings.notify_config) > chosen(data.settings?.notify_config)) out.settings.notify_config = settings.notify_config;
  if (settings.surprise_config && chosen(settings.surprise_config) > chosen(data.settings?.surprise_config)) out.settings.surprise_config = settings.surprise_config;
  if (settings.comparisons_config && chosen(settings.comparisons_config) > chosen(data.settings?.comparisons_config)) out.settings.comparisons_config = settings.comparisons_config;
  if (settings.depot_marks && chosen(settings.depot_marks) > chosen(data.settings?.depot_marks)) out.settings.depot_marks = settings.depot_marks;
  if (settings[CU.KEY] && chosen(settings[CU.KEY]) > chosen(data.settings?.[CU.KEY])) out.settings[CU.KEY] = settings[CU.KEY];
  if (settings.tax_config && chosen(settings.tax_config) > chosen(data.settings?.tax_config)) {
    out.settings.tax_config = settings.tax_config;
    if (settings.sparerpauschbetrag) out.settings.sparerpauschbetrag = settings.sparerpauschbetrag;
  }
  if (Array.isArray(data.alerts)) {
    const mine = (await kvGet('alerts', [])) || [];
    const known = new Set(mine.map((a) => a.key));
    let id = mine.reduce((m, a) => Math.max(m, Number(a.id) || 0), 0);
    out.alerts = [...mine, ...data.alerts.filter((a) => !known.has(a.key)).map((a) => ({ ...a, id: ++id }))];
  }
  return out;
}

/** What was changed on the phone while the PC was answering is not in its answer: settings, and alerts read or dismissed.
 * (Watchlists and own alarms are merged, prices see keepPhonePrices.) */
async function keepMeanwhile(data, before) {
  const out = { ...data };
  const changed = (a, b) => JSON.stringify(a) !== JSON.stringify(b);
  const settings = (await kvGet('settings', {})) || {};
  if (data.settings) {
    out.settings = { ...data.settings };
    for (const k of Object.keys(settings)) if (changed(settings[k], before.settings[k])) out.settings[k] = settings[k];
  }
  if (Array.isArray(data.alerts)) {
    const old = new Map(before.alerts.map((a) => [a.id, a]));
    out.alerts = [...data.alerts];
    let id = out.alerts.reduce((m, a) => Math.max(m, Number(a.id) || 0), 0);
    for (const a of (await kvGet('alerts', [])) || []) {
      if (!changed(a, old.get(a.id))) continue;
      const i = out.alerts.findIndex((x) => x.key === a.key && x.created_at === a.created_at);
      if (i >= 0) out.alerts[i] = { ...a, id: out.alerts[i].id };
      else out.alerts.push({ ...a, id: ++id });
    }
  }
  return out;
}

async function withoutDepot(data) {
  const out = { ...data };
  for (const k of ['positions', 'transactions', 'sync_logs', 'seq']) delete out[k];
  const last = ((await kvGet('settings', {})) || {}).broker_last_sync;
  if (last && out.settings) out.settings = { ...out.settings, broker_last_sync: last };
  return out;
}

/** The phone fetches its own quotes: an automatic sync must not put the PC's older price and day change over them (the
 * widget would jump between the two). Prices the phone has not renewed for a long weekend give way to the PC's. By hand only a price fetched during
 * the sync stays. */
const PHONE_PRICE_MS = 4 * 24 * 3600e3;
function keepPhonePrices(theirs, mine, since) {
  return theirs.map((p) => {
    const m = mine.find((x) => x.broker === p.broker && x.isin === p.isin);
    if (!m || !(m.priced_at > since)) return p;
    const { current_price, day_change_percent, day_change_amount, priced_at } = m;
    return { ...p, current_price, day_change_percent, day_change_amount, priced_at };
  });
}

/** A PC with an older version sends its bookings without what the broker wrote in another currency: where it is the same booking with the
 * same euros, the phone keeps it. */
function keepOriginals(theirs, mine) {
  const known = mine.filter((t) => t.orig_currency);
  if (!known.length) return theirs;
  return theirs.map((t) => {
    const m = t.orig_currency ? null : known.find((x) => x.broker === t.broker && x.isin === t.isin && x.type === t.type && (x.order_no || '') === (t.order_no || '')
      && txDateKey(x.date) === txDateKey(t.date) && Math.abs(x.shares - t.shares) < 1e-4 && Math.abs(x.total_amount - t.total_amount) < 0.005);
    return m ? { ...t, ...Object.fromEntries(ORIG.filter((k) => m[k] != null).map((k) => [k, m[k]])) } : t;
  });
}

const importedText = (data) => t('backup.imported', { positions: (data.positions || []).length, transactions: (data.transactions || []).length });

/** `pc` only when syncing: { reply, started, before, state }, see exchange(). */
export async function importData(data, { auto = false, pc = null } = {}) {
  if (!data || (data.app !== 'DepotLive' && !Array.isArray(data.positions))) throw new Error(t('backup.not_ours'));
  await S.migrate();
  let res;
  await kvReplace([...KEYS, PREV_KEY, ...(pc ? [PC_STATE, DEPOT_AT] : [])], async () => {
    const { values, ...rest } = await replacement(data, auto, pc);
    res = rest;
    return values;
  });
  return res;
}

/** Everything an import writes, in one go: a phone that ends the app in between keeps either the old state or gets the new one. */
async function replacement(data, auto, pc) {
  const keepDepot = !!pc && await phoneDepotStays(pc, auto);
  if (pc) data = await keepMeanwhile(data, pc.before);
  if (auto) data = await keepPhoneState(data);
  if (keepDepot) data = await withoutDepot(data);
  // Never replace the phone's depot with an empty or clearly smaller one (a broken export from the PC would wipe it).
  const have = { positions: (await kvGet('positions', [])) || [], transactions: (await kvGet('transactions', [])) || [] };
  const emptied = Array.isArray(data.positions) && !data.positions.length && have.positions.length;
  const shrunk = Array.isArray(data.transactions) && have.transactions.length >= 5 && data.transactions.length < have.transactions.length * 0.8;
  if (emptied || shrunk) {
    const text = msg('backup.shrunk', { positions: (data.positions || []).length, transactions: (data.transactions || []).length,
      my_positions: have.positions.length, my_transactions: have.transactions.length });
    throw Object.assign(new Error(tx(text)), { refused: text });
  }
  // a PC or a file of an older version knows no currency: the choice stays
  const currency = ((await kvGet('settings', {})) || {})[CU.KEY];
  if (currency && data.settings && !data.settings[CU.KEY]) data = { ...data, settings: { ...data.settings, [CU.KEY]: currency } };
  const values = {};
  // an automatic sync that leaves the depot as it is keeps the older version to go back to
  const changed = depotShape(data.positions || have.positions, data.transactions || have.transactions) !== depotShape(have.positions, have.transactions);
  if (!auto || changed) {
    const prev = {};
    for (const k of PREV_KEYS) prev[k] = await kvGet(k, null);
    values[PREV_KEY] = { saved_at: new Date().toISOString(), data: prev };
  }
  if (pc && data.transactions) data = { ...data, transactions: keepOriginals(data.transactions, have.transactions) };
  if ((auto || pc) && data.positions) data = { ...data, positions: keepPhonePrices(data.positions, have.positions, auto ? Date.now() - PHONE_PRICE_MS : pc.started) };
  const seq = { ...((keepDepot ? await kvGet('seq', {}) : data.seq) || {}) };
  for (const k of KEYS) {
    if (data[k] == null) continue;
    // watchlists + alert rules are edited on both devices: merge instead of overwrite
    const merger = { watchlists: mergeWatchlists, alert_rules: mergeRules }[k];
    values[k] = merger ? merger(await kvGet(k, null), data[k]) : data[k];
  }
  // make sure new ids never collide with imported ones
  for (const [name, list] of [['positions', data.positions], ['transactions', data.transactions], ['logs', data.sync_logs]]) {
    if (Array.isArray(list)) seq[name] = Math.max(seq[name] || 0, ...list.map((x) => Number(x.id) || 0));
  }
  values.seq = seq;
  if (pc) {
    const now = Date.now();
    values[PC_STATE] = { stamp: pc.reply.stamp || null, changed_at: pc.reply.changed_at || null, checked_at: now, imported_at: now, kept: keepDepot, error: null };
    if (!keepDepot) values[DEPOT_AT] = undefined;
  }
  return { values, success: true, positions: (data.positions || []).length, transactions: (data.transactions || []).length,
    message: importedText(data) };
}

/* ---------------------------------------------------------------- sync with the paired PC */

const PC_LINK = 'pc_link';   // how to reach the paired PC (public key + address hints, no secrets); not part of backups
const PC_STATE = 'pc_sync_state';   // { stamp, checked_at, imported_at, changed_at, kept, error: text or msg() }
const DEPOT_AT = 'local_depot_at';   // when the phone last fetched from a broker or read a statement itself
const AUTO = 'auto_sync';
export const RESUME_GAP_MS = 5 * 60e3;

export const pairedPc = async () => !!(await kvGet(PC_LINK, null));
export const autoEnabled = async () => (await kvGet(AUTO, true)) !== false;
export const setAuto = async (on) => { await kvSet(AUTO, !!on); return { success: true }; };
export const autoActive = async () => (await pairedPc()) && autoEnabled();
export const syncState = async () => (await kvGet(PC_STATE, null)) || {};
export async function pcStatus() {
  const s = await syncState();
  return { paired: await pairedPc(), auto: await autoEnabled(), checked_at: s.checked_at || null, imported_at: s.imported_at || null,
    kept: !!s.kept, error: tx(s.error) || null };
}

/** One sync at a time, also between the app and the background worker (same origin, so the lock is shared). */
let queue = Promise.resolve();
const locked = (fn) => {
  if (globalThis.navigator?.locks) return navigator.locks.request('depot-pc-sync', fn);
  const next = queue.then(fn);
  queue = next.catch(() => {});
  return next;
};

const lastSyncs = (settings) => { try { return JSON.parse(settings.broker_last_sync || '{}') || {}; } catch { return {}; } };

/** Did the phone fetch from a broker (or read a statement) after the PC last did? Then its depot is the newer one. */
async function phoneDepotIsNewer(pcDepotAt, firstSync) {
  const pc = (Number(pcDepotAt) || 0) * 1000;
  if (((await kvGet(DEPOT_AT, 0)) || 0) > pc) return true;
  if (!firstSync || !pc) return false;
  // fetched on the phone before this app version remembered it
  const s = (await kvGet('settings', {})) || {};
  return Object.values(lastSyncs(s)).some((v) => {
    const m = /^(\d\d)\.(\d\d)\.(\d{4}) (\d\d):(\d\d)/.exec(v || '');
    return !!m && new Date(+m[3], m[2] - 1, +m[1], +m[4], +m[5]).getTime() > pc + 60e3;
  });
}

/** Bookings entered on the phone (a statement, its own broker fetch) that the PC does not have: replacing the depot would lose them. */
export async function onlyOnPhone(theirs) {
  const same = (a, b) => a.broker === b.broker && a.isin === b.isin && ((a.order_no && a.order_no === b.order_no)
    || (a.type === b.type && txDateKey(a.date) === txDateKey(b.date) && Math.abs(a.shares - b.shares) < 1e-4));
  // the phone writes its own times in UTC (with Z), the PC's bookings come without; an order number of broker and ISIN is a start lot made up from the holdings
  return ((await kvGet('transactions', [])) || []).filter((t) => /Z$/.test(t.created_at || '') && t.order_no !== `${t.broker}-${t.isin}`
    && !theirs.some((p) => same(t, p)));
}

/** By hand the PC's depot is taken, unless the phone fetched one while the PC was answering. */
async function phoneDepotStays({ reply, started, state }, auto) {
  if (((await kvGet(DEPOT_AT, 0)) || 0) > started) return true;
  return auto && (await phoneDepotIsNewer(reply.depot_at, !state.stamp) || (await onlyOnPhone(reply.data?.transactions || [])).length > 0);
}

/** The cards' values are an extra: a sync does not fail because of them. */
const takeKiValues = (part) => KI.receive(part).catch((e) => { console.error('ki values', e); return false; });

const parsed = (text) => { try { return JSON.parse(text || 'null'); } catch { return null; } };

async function exchange({ qr, auto = false, busy } = {}) {
  let link = await kvGet(PC_LINK, null);
  let pair = '';
  if (qr) {
    let code;
    try { code = JSON.parse(qr); } catch { code = null; }
    if (code?.app !== 'DepotLive' || code.v !== 2) throw new Error(t('device.not_a_code'));
    link = { id: code.id, relay: code.relay || '', addrs: code.addrs || [] };
    pair = code.pair;
  }
  if (!link) throw new Error(t('device.pair_first'));
  const state = qr ? {} : await syncState();
  const started = Date.now();
  const before = { settings: (await kvGet('settings', {})) || {}, alerts: (await kvGet('alerts', [])) || [] };
  // only the app can ask; the background worker leaves what the PC already knows
  const device = isNative ? await Native.deviceInfo?.().catch(() => null) : null;
  // the phone's watchlists + alarms go along, the PC merges them and answers with the result
  const request = JSON.stringify({ ...device, pair, watchlists: await kvGet('watchlists', null), alert_rules: await kvGet('alert_rules', null),
    notify_config: await N.raw(), comparisons_config: await C.raw(), surprise_config: await S.raw(), surprise_events: await S.events(), depot_marks: await M.raw(), tax_config: parsed(before.settings.tax_config), currency_config: await CU.raw(),
    ki_values: await KI.request(),
    ...(auto && state.stamp ? { have: state.stamp } : {}) });
  const reply = JSON.parse((await pcSync({ ...link, request })).body);
  if (!reply.ok) throw Object.assign(new Error(reply.error || t('device.refused')), { refused: reply.error || msg('device.refused') });
  await kvSet(PC_LINK, link);
  await S.receive(reply.surprise_events);
  if (reply.unchanged) {
    await kvSet(PC_STATE, { ...state, checked_at: Date.now(), error: null });
    return { success: true, unchanged: true, ki_values: await takeKiValues(reply.ki_values), message: t('device.up_to_date') };
  }
  if (busy?.()) return { success: false, message: t('device.busy') };
  const known = new Set(((await kvGet('alerts', [])) || []).map((a) => a.key));
  const res = await importData(reply.data, { auto, pc: { reply, started, before, state } });
  // rounds of the AI run on the PC: tell about new ones here too (ntfy was sent by the PC)
  if (auto && state.stamp) {
    for (const a of (await kvGet('alerts', [])) || []) {
      if (/^ki_/.test(a.type) && a.active && !known.has(a.key)) await N.deliver(a.type, [{ id: a.id, title: a.title, message: a.message }], { ntfy: false });
    }
  }
  await takeKiValues(reply.ki_values);
  res.message = t('device.synced', { text: res.message });
  return { ...res, imported: true };
}

const inApp = () => isNative || (typeof window !== 'undefined' && !!window.DepotBg);

/** Two-way sync with the PC over iroh (end-to-end encrypted, see backend/device_sync.py), started by hand. `qr` only when pairing. */
export async function syncWithPc({ qr } = {}) {
  if (!inApp()) throw new Error(t('device.app_only'));
  return locked(() => exchange({ qr }));
}

let lastAttempt = 0;

/** The automatic sync: reason 'open' and 'background' always try, 'resume' at most every 5 minutes. Never throws: a PC that
 * can't be reached is normal. null = not tried. */
export async function autoSync(reason, { busy } = {}) {
  if (!inApp() || !(await autoActive()) || busy?.()) return null;
  if (reason === 'resume' && Date.now() - lastAttempt < RESUME_GAP_MS) return null;
  lastAttempt = Date.now();
  return locked(async () => {
    try {
      return await exchange({ auto: true, busy });
    } catch (e) {
      // refused by the PC or by the import checks: show it in the sync card; unreachable stays quiet
      if (e.refused) await kvSet(PC_STATE, { ...(await syncState()), error: e.refused });
      return { success: false, message: e.message };
    }
  });
}

export async function saveBackupFile() {
  const data = await exportData();
  const name = `${APP}-${t('backup.file')}-${new Date().toISOString().slice(0, 10)}.json`;
  const content = JSON.stringify(data);
  if (isNative) {
    const r = await Native.saveFile({ name, content, mime: 'application/json' });
    return { success: true, message: t('backup.saved', { name }), path: r.path };
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([content], { type: 'application/json' }));
  a.download = name;
  a.click();
  return { success: true, message: t('backup.downloaded', { name }) };
}
