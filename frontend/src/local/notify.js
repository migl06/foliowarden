// What the user wants to be told, and how (port of backend/notifications.py - keep both in sync), plus the two ways out of
// the app. Nothing is on until the user switches it on. settings.notify_config = JSON {updated_at, kinds}.
import { kvGet, kvUpdate, getSettings, setSetting } from './db';
import { Native, isNative, realFetch } from './net';
import { outside } from './lock';
import { t } from '../i18n';

const KEY = 'notify_config', BACKUP_KEY = 'notify_before';
const WAYS = ['app', 'system', 'ntfy'];
export const KINDS = { buy: null, weight: null, earnings: 1, move: 6, market: null, broker: 7, alarms: null, ki_done: null, ki_failed: null, safety: null };
const ANALYSIS_KINDS = ['buy', 'weight', 'earnings', 'move', 'market', 'broker'];
export const EVENT_TYPES = ['rule', 'ki_done', 'ki_failed'];
const TYPE_KIND = { momentum_buy: 'buy', dip: 'buy', concentration: 'weight', earnings: 'earnings', move: 'move', market: 'market',
  broker: 'broker', rule: 'alarms', ki_done: 'ki_done', ki_failed: 'ki_failed' };
const OLD_SETTINGS = ['alerts_enabled', 'alerts_min_severity', 'alerts_morning_time', 'alerts_interval_hours', 'alerts_window_start',
  'alerts_window_end', 'alerts_weekends', 'alerts_max_weight', 'ntfy_server', 'ntfy_topic', 'app_url'];

function entry(kind, raw) {
  const r = raw && typeof raw === 'object' ? raw : {};
  const out = { on: r.on === true };
  for (const w of WAYS) out[w] = Boolean(r[w] ?? w === 'app');
  if (kind === 'safety') out.app = false;
  if (KINDS[kind] != null) out.value = Number(r.value) > 0 ? Number(r.value) : KINDS[kind];
  out.on = out.on && WAYS.some((w) => out[w]);
  return out;
}
const entries = (kinds) => Object.fromEntries(Object.keys(KINDS).map((k) => [k, entry(k, kinds?.[k])]));
const parse = (text) => { try { return JSON.parse(text || '{}') || {}; } catch { return {}; } };
const stored = async () => parse((await getSettings())[KEY]);
const write = (kinds, updatedAt) => setSetting(KEY, JSON.stringify({ updated_at: updatedAt, kinds }));

export const config = async () => entries((await stored()).kinds);
/** The stored form, for the sync with the PC. */
export const raw = async () => ({ updated_at: (await stored()).updated_at || '', kinds: await config() });

/** Changes single kinds: { kind: { on?, app?, system?, ntfy?, value? } }. A kind that is switched on needs a way. */
export async function save(changes) {
  const kinds = await config();
  for (const [kind, change] of Object.entries(changes || {})) {
    if (!(kind in KINDS) || !change) continue;
    const next = { ...kinds[kind], ...change };
    if (change.on === true && !WAYS.some((w) => next[w])) next[kind === 'safety' ? 'system' : 'app'] = true;
    kinds[kind] = entry(kind, next);
  }
  await write(kinds, new Date().toISOString());
  return kinds;
}

export const on = async (kind) => (await config())[kind].on;
export const value = async (kind) => (await config())[kind].value;
export const analysisNeeded = async () => { const c = await config(); return ANALYSIS_KINDS.some((k) => c[k].on); };
export const inApp = async () => Object.values(await config()).some((c) => c.on && c.app);
export const kindOf = (alert) => TYPE_KIND[alert.type] || null;
export async function visible(alerts) {
  const c = await config();
  return alerts.filter((a) => { const k = c[kindOf(a)]; return !!k && k.on && k.app; });
}

/** First start with these settings: remember what was set, then everything off. Own alarms stay, switched off (their
 * updated_at is kept, so that a device that migrates later doesn't undo an alarm switched on again meanwhile). */
export async function migrate() {
  const s = await getSettings();
  if (s[KEY]) return false;
  const rules = (await kvGet('alert_rules', null))?.rules || [];
  const armed = rules.filter((r) => r.enabled !== false).map((r) => r.id);
  const old = Object.fromEntries(OLD_SETTINGS.filter((k) => s[k]).map((k) => [k, s[k]]));
  await setSetting(BACKUP_KEY, JSON.stringify({ time: new Date().toISOString(), settings: old, armed_rules: armed }));
  if (armed.length) await kvUpdate('alert_rules', {}, (d) => ({ ...d, rules: d.rules.map((r) => ({ ...r, enabled: false })) }));
  await write(entries(null), '');
  return true;
}

/* ---------------------------------------------------------------- sending */

export async function showNotification(id, title, body, important) {
  [title, body] = await outside(title, body);
  if (typeof window !== 'undefined' && window.DepotBg) { window.DepotBg.notify(id, title, body, important); return true; }
  if (isNative) return (await Native.notify({ id, title, body, important })).shown;
  if (typeof Notification !== 'undefined' && Notification.permission === 'granted') { new Notification(title, { body }); return true; }
  return false;
}

export async function askPermission() {
  if (isNative) await Native.requestNotificationPermission().catch(() => {});
  else if (typeof Notification !== 'undefined' && Notification.permission === 'default') await Notification.requestPermission();
}

export async function sendNtfy(title, message, priority = 3) {
  const s = await getSettings();
  const topic = (s.ntfy_topic || '').trim();
  if (!topic) return false;
  [title, message] = await outside(title, message);
  const server = (s.ntfy_server || 'https://ntfy.sh').replace(/\/$/, '');
  try {
    const r = await realFetch(server, { method: 'POST', body: JSON.stringify({ topic, title, message, priority }) });
    return r.ok;
  } catch { return false; }
}

/** Sends alerts ({ id, title, message, priority }) of one kind on the chosen ways outside the app (max 5, then a summary). */
export async function deliver(kind, alerts, { ntfy = true } = {}) {
  const c = (await config())[kind];
  if (!c?.on || !alerts.length) return [];
  const out = alerts.slice(0, 5);
  if (alerts.length > 5) out.push({ id: 999, title: t('notice.more', { n: alerts.length - 5 }), message: t('notice.more_text') });
  const used = [];
  for (const [way, send] of [['system', (a) => showNotification(1000 + (a.id % 100000), a.title, a.message, (a.priority || 3) > 3)],
    ...(ntfy ? [['ntfy', (a) => sendNtfy(a.title, a.message, a.priority)]] : [])]) {
    if (!c[way]) continue;
    let ok = false;
    for (const a of out) ok = (await send(a)) || ok;
    if (ok) used.push(way);
  }
  return used;
}
