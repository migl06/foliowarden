// Advisor: evidence-backed buy / reduce / sell / swap hints + alert storage + notifications (port of backend/advisor.py).
import * as Y from './yahoo';
import { raw } from './yahoo';
import { features, rollingPositiveRate, round, isFund, isBuyCandidate } from './quant';
import { saleEstimator } from './tax';
import { getPositions, getSettings, setSetting, kvGet, kvUpdate } from './db';
import { positionSymbol, liveQuote, updateAllQuotes } from './market';
import { getStats } from './stats';
import * as N from './notify';
import { amount, newest } from './converted';
import { t, msg, tx, localized } from '../i18n';
import S from './staticData.json' with { type: 'json' };

export const SEVERITY_RANK = { info: 0, medium: 1, high: 2 };
export const DEFAULTS = {
  alerts_morning_time: '08:00', alerts_interval_hours: '2', alerts_window_start: '09:00', alerts_window_end: '22:00',
  alerts_weekends: 'false', alerts_max_weight: '', ntfy_server: 'https://ntfy.sh', ntfy_topic: '', watchlist_extra: '', app_url: '',
};
export const STATE = { running: false };

/** The user's thresholds, a copy from the profile on the PC (backup import). Without them there are only neutral hints. */
const advisorRule = async () => (await kvGet('device_rules', null))?.advisor || {};
const maxWeightDefault = async () => String((await advisorRule()).max_weight_pct || '');

export async function setting(key) {
  const s = await getSettings();
  if (key === 'alerts_max_weight') return s[key] || maxWeightDefault();
  return s[key] ?? DEFAULTS[key] ?? '';
}
export async function alertSettings() {
  const s = await getSettings();
  return { ...Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, s[k] ?? DEFAULTS[k]])), alerts_max_weight: s.alerts_max_weight || await maxWeightDefault() };
}

// values of a text, formatted when it is shown
const pct = (v, d = 2, sign = false) => ({ pct: round(v ?? 0, d), d, ...(sign ? { s: true } : {}) });
const sgn = (v, d = 1) => pct(v, d, true);
const amountOf = (v, fx) => amount(fx ? v : Math.round(v), fx, 0); // what is stored keeps its currency

/* ---------------------------------------------------------------- alerts storage */

export async function listAlerts(activeOnly = true, limit = 100) {
  const all = await kvGet('alerts', []);
  return all.filter((a) => !activeOnly || a.active)
    .sort((a, b) => b.active - a.active || SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity] || a.read - b.read || b.updated_at.localeCompare(a.updated_at))
    .slice(0, limit);
}
export const markRead = (id = null) => kvUpdate('alerts', [], (l) => l.map((a) => (id == null ? (a.active ? { ...a, read: 1 } : a) : a.id === Number(id) ? { ...a, read: 1 } : a)));
export const dismiss = (id) => kvUpdate('alerts', [], (l) => l.map((a) => (a.id === Number(id) ? { ...a, active: 0, read: 1, updated_at: new Date().toISOString() } : a)));

/** The finished texts, and next to them their keys (data.i18n), so that they can be shown in another language later. */
function spoken(s) {
  const kept = { title: s.title, message: s.message, evidence: s.evidence };
  return { ...s, ...Object.fromEntries(Object.entries(kept).map(([k, v]) => [k, tx(v)])), data: { ...s.data, i18n: kept } };
}

async function store(signals) {
  const now = new Date().toISOString().slice(0, 19);
  const fresh = [];
  await kvUpdate('alerts', [], (list) => {
    let maxId = list.reduce((m, a) => Math.max(m, a.id), 0);
    const keys = new Set(signals.map((s) => s.key));
    for (const s of signals) {
      const cur = list.find((a) => a.key === s.key && a.active);
      if (cur) {
        const escalated = SEVERITY_RANK[s.severity] > SEVERITY_RANK[cur.severity];
        Object.assign(cur, { severity: s.severity, title: s.title, message: s.message, evidence: s.evidence, data: s.data, updated_at: now, read: escalated ? 0 : cur.read });
        if (escalated) fresh.push({ ...cur });
        continue;
      }
      const recent = list.some((a) => a.key === s.key && !a.active && Date.now() - new Date(a.updated_at).getTime() < 3 * 864e5);
      const a = { ...s, id: ++maxId, created_at: now, updated_at: now, active: 1, read: recent ? 1 : 0, notified: 0 };
      list.push(a);
      if (!recent) fresh.push(a);
    }
    for (const a of list) if (a.active && !N.EVENT_TYPES.includes(a.type) && !keys.has(a.key)) { a.active = 0; a.updated_at = now; } // own alarms stay
    return list.filter((a) => a.active || Date.now() - new Date(a.updated_at).getTime() < 60 * 864e5);
  });
  return fresh;
}

/* ---------------------------------------------------------------- notifications */

const PRIORITY = { info: 3, medium: 4, high: 5 };

/** Sends the new hints on the ways chosen per kind. Returns [the hints sent out, the channels]. */
async function deliverNew(fresh) {
  const ordered = [...fresh].sort((a, b) => SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity]);
  const pushed = [], channels = new Set();
  for (const kind of new Set(ordered.map(N.kindOf))) {
    const mine = ordered.filter((a) => N.kindOf(a) === kind);
    const used = await N.deliver(kind, mine.map((a) => ({ id: a.id, title: `${t(`action_name.${a.action}`)}: ${a.title}`, message: a.message, priority: PRIORITY[a.severity] })));
    if (used.length) { pushed.push(...mine); used.forEach((c) => channels.add(c)); }
  }
  return [pushed, [...channels].sort()];
}

export const testPush = async () => {
  await N.askPermission();
  const sys = await N.showNotification(998, t('notice.test'), t('notice.test_text'), true);
  const n = await N.sendNtfy(t('notice.test'), t('notice.test_text'));
  return { success: sys || n, message: sys || n ? t('notice.test_sent', { ways: [sys && t('notice.system'), n && 'ntfy'].filter(Boolean).join(' + ') }) : t('notice.not_allowed') };
};

/* ---------------------------------------------------------------- analysis */

const roundFeat = (f) => (f ? Object.fromEntries(Object.entries(f).map(([k, v]) => [k, typeof v === 'number'
  ? (['mom_12_1', 'mom_6m', 'mom_1m'].includes(k) ? round(v * 100, 1) : round(v, k === 'vol_daily' ? 3 : 2)) : v])) : null);

const trendEvidence = (tb) => (!tb?.events ? msg('alert.no_backtest') : msg('alert.ev_trend', { n: tb.events, after: sgn(tb.after_signal_return_pct),
  normal: sgn(tb.normal_return_pct), dip: pct(tb.after_signal_worst_dip_pct), normal_dip: pct(tb.normal_worst_dip_pct) }));
const rsiEvidence = (r) => msg('alert.ev_rsi', { n: r.events, after: sgn(r.after_oversold_return_pct), normal: sgn(r.normal_return_pct),
  positive: pct(r.after_oversold_positive_pct), normal_positive: pct(r.normal_positive_pct) });

// True on the last weekday before `date` (and on the day itself): the moment to push it
export function dueBeforeNextWeekday(date, now = new Date()) {
  const day = new Date(date); day.setHours(0, 0, 0, 0);
  const d = new Date(now); d.setHours(0, 0, 0, 0);
  for (d.setDate(d.getDate() + 1); d < day; d.setDate(d.getDate() + 1)) if (d.getDay() % 6) return false;
  return true;
}

async function earningsDate(symbol) {
  try {
    const sm = await Y.summary(symbol);
    const at = raw(sm?.calendarEvents?.earnings?.earningsDate?.[0]);
    return at ? new Date(at * 1000) : null;
  } catch { return null; }
}

/** One hint per broker in the depot whose last fetch is older than the chosen number of days. */
export function brokerDue(positions, settings, days, now = new Date()) {
  const out = [];
  let last = {};
  try { last = JSON.parse(settings.broker_last_sync || '{}') || {}; } catch { /* none */ }
  for (const [label, when] of Object.entries(last)) {
    if (!positions.some((p) => p.broker === label)) continue;
    const m = /^(\d\d)\.(\d\d)\.(\d{4}) (\d\d):(\d\d)/.exec(when || '');
    if (!m) continue;
    const age = now - new Date(+m[3], m[2] - 1, +m[1], +m[4], +m[5]);
    if (age < days * 864e5) continue;
    out.push({ key: `broker:${label}:${m[3]}-${m[2]}-${m[1]}`, type: 'broker', action: 'INFO', severity: 'medium', symbol: null, name: label,
      title: msg('alert.broker_title', { name: label }), message: msg('alert.broker_text', { day: { date: `${m[3]}-${m[2]}-${m[1]}` } }),
      evidence: msg('alert.broker_reason'), data: { days: Math.floor(age / 864e5) } });
  }
  return out;
}

export async function analyse() {
  const saleTax = await saleEstimator();
  const fx = await newest();
  const stats = await getStats();
  const momBt = stats.momentum || {}, tbBt = stats.trend_break || {}, rsiBt = stats.rsi_oversold || {};
  const maxWeight = Number(await setting('alerts_max_weight')) || 0;
  const rule = await advisorRule();
  const positions = await getPositions();
  const total = positions.reduce((s, p) => s + p.shares * (p.current_price || p.buy_price), 0);
  const holdings = await Promise.all(positions.map(async (p) => {
    const price = p.current_price || p.buy_price;
    return { ...p, yf: await positionSymbol(p), price, value: p.shares * price, fund: isFund(p.symbol, p.name) };
  }));

  const extra = (await setting('watchlist_extra')).split(',').map((s) => s.trim().toUpperCase()).filter(Boolean);
  const candSyms = [...new Set([...S.UNIVERSE.map((u) => u.symbol), ...extra])];
  const names = Object.fromEntries(S.UNIVERSE.map((u) => [u.symbol, u.name])), sectors = Object.fromEntries(S.UNIVERSE.map((u) => [u.symbol, u.sector]));
  const load = async (sym, age) => { try { const h = await Y.history(sym, age); return [sym, features(h.rows.slice(-400)), h]; } catch { return [sym, null, null]; } };
  const uni = Object.fromEntries((await Promise.all(candSyms.map((s) => load(s, 6)))).map(([s, f, h]) => [s, { f, h }]));
  const hold = Object.fromEntries((await Promise.all([...holdings.map((h) => h.yf), S.MARKET_PROXY.symbol].map((s) => load(s, 1.5)))).map(([s, f, h]) => [s, { f, h }]));

  const moms = Object.values(uni).map((x) => x.f?.mom_12_1).filter((m) => m != null).sort((a, b) => a - b);
  const momRank = (m) => (m == null || !moms.length ? null : (moms.filter((x) => x <= m).length / moms.length) * 100);
  const heldSyms = new Set(holdings.map((h) => h.yf.toUpperCase()));
  const heldNames = new Set(holdings.map((h) => (h.name || '').split(' ')[0].toUpperCase()));
  const signals = [];
  const evMom = momBt.samples
    ? msg('alert.ev_momentum', { n: momBt.samples, since: stats.period_from || '?', edge: sgn(momBt.excess_vs_universe_pa_pct), share: pct(momBt.periods_beating_universe_pct) })
    : msg('alert.no_backtest');

  const mf = hold[S.MARKET_PROXY.symbol]?.f;
  if (mf?.sma200 && mf.price < mf.sma200) {
    signals.push({ key: 'market_regime', type: 'market', action: 'INFO', severity: 'info', symbol: S.MARKET_PROXY.symbol, name: S.MARKET_PROXY.name,
      title: msg('alert.market_title'),
      message: msg('alert.market_text', { dist: sgn(mf.dist_sma200_pct) }),
      evidence: trendEvidence(tbBt), data: { dist_sma200_pct: round(mf.dist_sma200_pct, 1) } });
  }

  const holdRows = [];
  for (const h of holdings) {
    const { f, h: hist } = hold[h.yf] || {};
    const weight = total ? (h.value / total) * 100 : 0;
    const { tax, gain } = saleTax(h.shares, h.buy_price, h.price, h);
    const mrank = f && !h.fund ? momRank(f.mom_12_1) : null;
    holdRows.push({ symbol: h.yf, name: h.name, weight: round(weight, 1), value: round(h.value, 2), fund: h.fund, features: roundFeat(f),
      momentum_rank_pct: mrank != null ? Math.round(mrank) : null, unrealized_gain: round(gain, 2), tax_if_sold: round(tax, 2), history_3y: rollingPositiveRate(hist?.rows, 3) });

    if (maxWeight && weight > maxWeight && total > 0) {
      const target = maxWeight - 5, trimVal = h.value - (total * target) / 100, trimSh = trimVal / h.price;
      const tax = saleTax(trimSh, h.buy_price, h.price, h).tax ?? 0;
      signals.push({ key: `concentration:${h.isin}`, type: 'concentration', action: 'REDUCE', severity: weight > maxWeight + 15 ? 'high' : 'medium', symbol: h.yf, name: h.name,
        title: msg('alert.weight_title', { name: h.name, weight: pct(weight) }),
        message: msg(tax > 0 ? 'alert.weight_text_tax' : 'alert.weight_text', { limit: pct(maxWeight, 0), target: pct(target, 0),
          shares: { n: round(trimSh, 2), d: 2 }, value: amountOf(trimVal, fx), ...(tax > 0 ? { tax: amountOf(tax, fx) } : {}) }),
        evidence: msg('alert.weight_reason'),
        data: { weight: round(weight, 1), trim_shares: round(trimSh, 3), trim_value: round(trimVal, 2), tax: round(tax, 2) } });
    }
    if (!f) continue;

    const day = Number(h.day_change_percent) || 0;
    const sigma = f.vol_daily ? Math.abs(day) / (f.vol_daily * 100) : 0;
    if (Math.abs(day) >= await N.value('move') && sigma >= 3.5) {
      signals.push({ key: `move:${h.isin}:${new Date().toISOString().slice(0, 10)}`, type: 'move', action: 'INFO', severity: day <= -6 ? 'high' : 'medium', symbol: h.yf, name: h.name,
        title: msg('alert.move_title', { name: h.name, change: sgn(day) }), message: msg('alert.move_text', { sigma: { n: round(sigma, 1), d: 1 } }),
        evidence: msg('alert.move_reason'), data: { day_change_pct: day, sigma: round(sigma, 1) } });
    }
    if (h.fund) continue;

    const ed = await earningsDate(h.yf);
    const days = ed ? (ed - Date.now()) / 864e5 : null;
    // from N days before on, at the latest on the last weekday before the date
    if (ed && days >= -0.5 && days <= 10 && (Math.ceil(days) <= await N.value('earnings') || dueBeforeNextWeekday(ed))) {
      const until = Math.round((new Date(ed).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
      signals.push({ key: `earnings:${h.isin}:${ed.toISOString().slice(0, 10)}`, type: 'earnings', action: 'INFO', severity: 'medium', symbol: h.yf, name: h.name,
        title: msg(until <= 0 ? 'alert.earnings_today' : until === 1 ? 'alert.earnings_tomorrow' : 'alert.earnings_in',
          { name: h.name, day: { date: ed.toISOString().slice(0, 10), f: 'short' }, n: until }),
        message: msg('alert.earnings_text', { vol: pct(f.vol_daily * 100) }),
        evidence: msg('alert.earnings_reason'), data: { date: ed.toISOString().slice(0, 10) } });
    }

    if (rsiBt.events && f.rsi < rule.dip_rsi && f.sma200 && f.price > f.sma200 * (1 + rule.dip_above_sma200_pct / 100) && (f.vol_annual_pct || 0) < rule.dip_vol_max_pct
      && rsiBt.after_oversold_return_pct - rsiBt.normal_return_pct > rule.dip_edge_pct) {
      signals.push({ key: `dip:${h.isin}`, type: 'dip', action: 'BUY', severity: 'info', symbol: h.yf, name: h.name,
        title: msg('alert.dip_title', { name: h.name, rsi: { n: Math.round(f.rsi) } }),
        message: msg('alert.dip_text'),
        evidence: rsiEvidence(rsiBt), data: { rsi: round(f.rsi, 1) } });
    }
  }

  const cands = [];
  for (const [s, { f }] of Object.entries(uni)) {
    if (!f || f.mom_12_1 == null) continue;
    const held = heldSyms.has(s.toUpperCase()) || heldNames.has((names[s] || '').split(' ')[0].toUpperCase());
    const r = momRank(f.mom_12_1);
    if (isBuyCandidate(f, r, rule)) {
      const ed = await earningsDate(s);
      if (ed && Math.round((new Date(ed).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5) <= rule.buy_earnings_days) continue; // no earnings risk
      cands.push({ symbol: s, name: names[s] || s, sector: sectors[s] || '', held, momentum_rank_pct: Math.round(r), score: f.mom_12_1 / Math.max(f.vol_annual_pct / 100, 0.05), features: roundFeat(f) });
    }
  }
  cands.sort((a, b) => b.score - a.score);
  const top = cands.filter((c) => !c.held).slice(0, rule.buy_max || 0);
  const momOk = (momBt.excess_vs_universe_pa_pct || 0) > 0;
  for (const c of top) {
    c.price_eur = (await liveQuote(c.symbol).catch(() => null))?.price ?? null;
    const f = c.features;
    signals.push({ key: `momentum_buy:${c.symbol}`, type: 'momentum_buy', action: momOk ? 'BUY' : 'INFO', severity: 'info', symbol: c.symbol, name: c.name,
      title: msg('alert.buy_title', { name: c.name, top: pct(101 - c.momentum_rank_pct) }),
      message: msg('alert.buy_text', { momentum: sgn(f.mom_12_1), above: sgn(f.dist_sma200_pct), vol: pct(f.vol_annual_pct), stop: pct(-2 * f.atr_pct) }),
      evidence: evMom, data: c });
  }

  signals.push(...brokerDue(positions, await getSettings(), await N.value('broker')));
  return { signals, holdings: holdRows, candidates: cands.slice(0, 8), total_value: round(total, 2) };
}

/* ---------------------------------------------------------------- run + schedule */

export async function run(reason = 'manual') {
  if (STATE.running) return lastResult();
  STATE.running = true;
  const t0 = Date.now();
  try {
    await updateAllQuotes().catch(() => {});
    const result = await analyse();
    const cfg = await N.config();
    const fresh = await store(result.signals.filter((s) => cfg[N.kindOf(s)]?.on).map(spoken));
    const [push, channels] = await deliverNew(fresh);
    const summary = { time: new Date().toISOString().slice(0, 19), reason, duration_s: round((Date.now() - t0) / 1000, 1), signals: result.signals.length, new: fresh.length, pushed: push.length, channels };
    const { signals, ...rest } = result;
    await kvUpdate('advisor_last', {}, () => ({ ...rest, run: summary }));
    await setSetting('advisor_last_run', summary.time);
    return { ...result, run: summary };
  } finally {
    STATE.running = false;
  }
}

export const lastResult = () => kvGet('advisor_last', {});

/** Own alert rules: check them, add fired ones to the alert list and notify (phone + ntfy). */
export async function checkRules() {
  if (!(await N.on('alarms'))) return [];
  const { evaluate } = await import('./alertRules');
  return evaluate(async (fired) => {
    const now = new Date().toISOString().slice(0, 19);
    await kvUpdate('alerts', [], (list) => {
      let maxId = list.reduce((m, a) => Math.max(m, a.id), 0);
      for (const f of fired) {
        f.alert_id = ++maxId;
        list.push({ id: f.alert_id, key: `rule:${f.id}:${now}`, type: 'rule', action: 'INFO', severity: 'high', symbol: f.symbol, name: f.name,
          ...f.alert,
          created_at: now, updated_at: now, active: 1, read: 0, notified: 1 });
      }
      return list;
    });
    await N.deliver('alarms', fired.map((f) => ({ id: f.alert_id, title: f.title, message: f.body, priority: 4 })));
  });
}

const hm = (v, def) => { const [h, m] = (v || def).split(':').map(Number); return [h || 0, m || 0]; };

/** Next scheduled analysis: once in the morning, then every N hours inside the window. */
export async function nextRun(now = new Date(), last = null) {
  if (!(await N.analysisNeeded())) return null;
  const s = await alertSettings();
  if (last == null) { const l = (await getSettings()).advisor_last_run; last = l ? new Date(l) : null; }
  const weekends = s.alerts_weekends === 'true';
  const interval = Math.max(0.5, Number(s.alerts_interval_hours) || 2);
  const [mh, mm] = hm(s.alerts_morning_time, '08:00'), [sh, sm] = hm(s.alerts_window_start, '09:00'), [eh, em] = hm(s.alerts_window_end, '22:00');
  const day = new Date(now); day.setSeconds(0, 0);
  for (let i = 0; i < 8; i++) {
    const d = new Date(day); d.setDate(day.getDate() + i);
    const wd = d.getDay();
    if (weekends || (wd >= 1 && wd <= 5)) {
      const at = (h, m) => { const x = new Date(d); x.setHours(h, m, 0, 0); return x; };
      const slots = [at(mh, mm)];
      for (let x = at(sh, sm); x <= at(eh, em); x = new Date(x.getTime() + interval * 3600e3)) slots.push(x);
      slots.sort((a, b) => a - b);
      for (const sl of slots) if (sl > (last || new Date(now.getTime() - 1000)) && sl >= new Date(now.getTime() - 30 * 60e3)) return sl;
    }
  }
  return null;
}

/* ---------------------------------------------------------------- health check (dashboard) */

export async function healthCheck() {
  const res = await lastResult();
  const alerts = await listAlerts(true);
  const items = (res.holdings || []).map((h) => {
    const f = h.features || {};
    const own = alerts.filter((a) => a.symbol === h.symbol);
    const acts = new Set(own.map((a) => a.action));
    const [verdict, badge] = acts.has('REDUCE') ? ['REDUCE', t('health.reduce')]
      : f.uptrend === false && !h.fund ? ['HOLD_WATCH', t('health.watch')] : ['HOLD', t('health.hold')];
    const h3 = h.history_3y || {};
    return { symbol: h.symbol, name: h.name, total_value: h.value, weight: h.weight, fund: h.fund, momentum_rank_pct: h.momentum_rank_pct, uptrend: f.uptrend,
      dist_sma200_pct: f.dist_sma200_pct, volatility_pct: f.vol_annual_pct, history_3y_positive_pct: h3.positive_pct, history_3y_worst_pct: h3.worst_pct,
      history_3y_samples: h3.samples, unrealized_gain: h.unrealized_gain, tax_if_sold: h.tax_if_sold, verdict, verdict_badge: badge,
      alerts: own.map((a) => localized(a)).map((a) => ({ id: a.id, title: a.title, action: a.action, severity: a.severity })) };
  });
  return { items, total_value: res.total_value || 0, run: res.run, candidates: res.candidates || [] };
}
