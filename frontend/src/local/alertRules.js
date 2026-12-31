// Own alert rules (port of backend/alert_rules.py - keep both in sync).
// kv 'alert_rules' = { rules: [{ id, symbol, name, metric, op, value, days, message, repeat, enabled, created_by, created_at, updated_at, fired_at }], removed: { id: ts } }
import { kvGet, kvUpdate, getPositions } from './db';
import * as Y from './yahoo';
import { liveQuote } from './market';
import { features } from './quant';
import { nowIso, mergeRemoved, pruneRemoved } from './watchlists';
import { amount, newest } from './converted';
import { t, msg, tx } from '../i18n';

/** metric -> unit; the names are metric.<name> in the language files */
export const METRICS = {
  price: '€', day_change_pct: '%', change_pct: '%', volatility_pct: '%', day_sigma: 'σ', rsi: '', dist_sma200_pct: '%', dist_sma50_pct: '%',
  drawdown_pct: '%', volume_ratio: 'x',
};
const OPS = ['above', 'below'];
const DEPOT_METRICS = ['price', 'day_change_pct'];
const empty = () => ({ rules: [], removed: {} });

export const load = async () => ({ ...empty(), ...(await kvGet('alert_rules', null) || {}) });
export const save = (data) => kvUpdate('alert_rules', empty(), () => data);
const update = (fn) => kvUpdate('alert_rules', empty(), async (d) => { const data = { ...empty(), ...d }; await fn(data); return data; });

function validate(r) {
  if (!(r.metric in METRICS)) throw new Error(t('rule.unknown_metric', { metric: r.metric, allowed: Object.keys(METRICS).join(', ') }));
  if (!OPS.includes(r.op)) throw new Error(t('rule.op'));
  if (!r.symbol) throw new Error(t('rule.no_symbol'));
  if (r.symbol.toUpperCase() === 'DEPOT' && !DEPOT_METRICS.includes(r.metric)) throw new Error(t('rule.depot_only_ui'));
  if (r.metric === 'change_pct' && !(Number(r.days) > 0)) throw new Error(t('rule.days_ui'));
  if (Number.isNaN(Number(r.value)) || r.value === '' || r.value == null) throw new Error(t('rule.value_ui'));
}

export async function upsert(rule, createdBy = 'app') {
  let out;
  await update((d) => {
    const ts = nowIso();
    const cur = rule.id ? d.rules.find((r) => r.id === rule.id) : null;
    const merged = { ...(cur || {}), ...Object.fromEntries(Object.entries(rule).filter(([, v]) => v != null)) };
    merged.symbol = (merged.symbol || '').trim();
    validate(merged);
    merged.value = Number(merged.value);
    if (merged.days != null && merged.days !== '') merged.days = Number(merged.days); else delete merged.days;
    merged.repeat ??= 'once';
    merged.enabled ??= true;
    if (!cur) {
      Object.assign(merged, { id: Math.random().toString(16).slice(2, 14), created_by: createdBy, created_at: ts, fired_at: null });
      d.rules.push(merged);
    } else {
      if (rule.enabled) merged.fired_at = null; // re-armed
      Object.keys(cur).forEach((k) => delete cur[k]);
      Object.assign(cur, merged);
    }
    merged.updated_at = ts;
    out = merged;
  });
  return out;
}

export async function remove(id) {
  let ok = false;
  await update((d) => {
    const before = d.rules.length;
    d.rules = d.rules.filter((r) => r.id !== id);
    ok = d.rules.length < before;
    if (ok) d.removed[id] = nowIso();
  });
  return { success: ok };
}

export function merge(a, b) {
  a = a || {}; b = b || {};
  const removed = mergeRemoved(a.removed, b.removed);
  const rules = new Map();
  for (const src of [a, b]) {
    for (const r of src.rules || []) {
      const cur = rules.get(r.id);
      if (!cur || (r.updated_at || '') > (cur.updated_at || '')) rules.set(r.id, r);
    }
  }
  return { rules: [...rules.values()].filter((r) => (removed[r.id] || '') < (r.updated_at || '~')), removed: pruneRemoved(removed) };
}

/** The condition as values of a msg(): "{who}: {what} above {limit}". The limit of a price is stored in euro; with `fx` the text names
 *  it in the chosen currency (converted.js). */
export function spoken(r, fx = null) {
  const unit = METRICS[r.metric] ?? '';
  const d = Math.min((String(r.value).split('.')[1] || '').length, 4);
  return {
    who: r.symbol.toUpperCase() === 'DEPOT' ? msg('rule.depot') : (r.name || r.symbol),
    what: r.metric === 'change_pct' ? msg('metric.change_pct_days', { n: Number(r.days) }) : r.metric in METRICS ? msg(`metric.${r.metric}`) : r.metric,
    limit: fx && unit === '€' ? amount(r.value, fx, Math.max(2, d)) : unit === '%' ? { pct: r.value, d } : unit ? msg('rule.with_unit', { x: { n: r.value, d }, unit }) : { n: r.value, d },
  };
}

/* ---------------------------------------------------------------- evaluation */

async function metricsFor(symbol) {
  if (symbol.toUpperCase() === 'DEPOT') {
    const ps = await getPositions();
    const total = ps.reduce((s, p) => s + (p.current_price || 0) * (p.shares || 0), 0);
    const day = ps.reduce((s, p) => s + (p.day_change_amount || 0) * (p.shares || 0), 0);
    const prev = total - day;
    return { price: Math.round(total * 100) / 100, day_change_pct: prev ? (day / prev) * 100 : 0 };
  }
  const q = await liveQuote(symbol);
  const out = { price: q?.price ?? null, day_change_pct: q?.day_change_percent ?? null };
  const h = await Y.history(q?.symbol || symbol).catch(() => null);
  const rows = h?.rows || [];
  if (rows.length > 60) {
    const close = rows.map((r) => r.close);
    const raw = q?.raw_price ?? close[close.length - 1];
    const f = features(rows.slice(-400)) || {};
    const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
    const sma200 = close.length >= 200 ? mean(close.slice(-200)) : null;
    const sma50 = mean(close.slice(-50));
    const high252 = Math.max(...rows.slice(-252).map((r) => r.high), raw);
    const vols = rows.slice(-21, -1).map((r) => r.volume || 0);
    const vol20 = vols.length ? mean(vols) : 0;
    Object.assign(out, {
      volatility_pct: f.vol_annual_pct, rsi: f.rsi,
      day_sigma: f.vol_daily ? Math.abs((out.day_change_pct || 0) / 100) / f.vol_daily : null,
      dist_sma200_pct: sma200 ? (raw / sma200 - 1) * 100 : null,
      dist_sma50_pct: (raw / sma50 - 1) * 100,
      drawdown_pct: (raw / high252 - 1) * 100,
      volume_ratio: vol20 ? (rows[rows.length - 1].volume || 0) / vol20 : null,
      _closes: close, _raw: raw,
    });
  }
  return out;
}

const valueOf = (r, m) => {
  if (r.metric !== 'change_pct') return m[r.metric] ?? null;
  const d = Number(r.days) || 1;
  if (!m._closes || m._closes.length <= d) return null;
  return (m._raw / m._closes[m._closes.length - 1 - d] - 1) * 100;
};

const isDue = (r) => {
  if (r.enabled === false) return false;
  if (!r.fired_at) return true;
  return r.repeat === 'daily' && r.fired_at.slice(0, 10) < nowIso().slice(0, 10);
};

/** Check all enabled rules; fire notifications for those whose condition is met. */
export async function evaluate(notify) {
  const { rules } = await load();
  const due = rules.filter(isDue);
  if (!due.length) return [];
  const cache = new Map();
  const fired = [];
  for (const r of due) {
    try {
      if (!cache.has(r.symbol)) cache.set(r.symbol, await metricsFor(r.symbol));
      const v = valueOf(r, cache.get(r.symbol));
      if (v == null) continue;
      if ((r.op === 'above' && v > r.value) || (r.op === 'below' && v < r.value)) fired.push([r, v]);
    } catch { /* offline: try next time */ }
  }
  if (!fired.length) return [];
  const ts = nowIso();
  await update((d) => {
    for (const [r, v] of fired) {
      const cur = d.rules.find((x) => x.id === r.id);
      if (!cur) continue;
      cur.fired_at = ts;
      cur.last_value = Math.round(v * 100) / 100;
      if ((cur.repeat || 'once') === 'once') { cur.enabled = false; cur.updated_at = ts; }
    }
  });
  const out = [], fx = await newest();
  for (const [r, v] of fired) {
    const title = msg(`rule.fired_${r.op}`, spoken(r, fx));
    const own = r.message?.trim(), value = fx && r.metric === 'price' ? amount(v, fx) : { n: Math.round(v * 100) / 100, d: 2 };
    const message = own ? msg('rule.own_text', { text: own, value }) : msg('rule.value', { value });
    const evidence = msg(r.created_by === 'ki' ? 'rule.by_ai' : 'rule.by_user');
    const alert = { title: tx(title), message: tx(message), evidence: tx(evidence), data: { rule_id: r.id, i18n: { title, message, evidence } } };
    out.push({ ...r, title: alert.title, body: alert.message, alert, last_value: v });
  }
  if (notify) await notify(out);
  return out;
}
