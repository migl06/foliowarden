// Walk-forward backtest of every advisor rule (port of backend/backtest.py), run on the device.
import * as Y from './yahoo';
import { ROUNDTRIP_COST_PCT, SWING_HORIZON_DAYS, wilderRsiSeries, round } from './quant';
import { swingSetup } from './market';
import { getStats, setStats } from './stats';
import { kvGet } from './db';
import S from './staticData.json' with { type: 'json' };

export const STATE = { running: false, progress: '', last_error: null };
const tick = () => new Promise((r) => setTimeout(r, 0));
const mean = (a) => a.reduce((s, x) => s + x, 0) / (a.length || 1);
const sd = (a) => { const m = mean(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / Math.max(a.length - 1, 1)); };
function quantile(sorted, q) { // pandas linear interpolation
  const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

async function swingPart(histories, step = 5) {
  const rows = [];
  for (const [, h] of Object.entries(histories)) {
    const n = h.length;
    for (let i = 260; i < n - SWING_HORIZON_DAYS; i += step) {
      const win = h.slice(i - 260, i);
      const px = win[win.length - 1].close;
      const st = swingSetup(win, px, 1, {}, null, 1000);
      if (!st) continue;
      const fut = h.slice(i, i + SWING_HORIZON_DAYS);
      let ret = fut[fut.length - 1].close / px - 1, outcome = 'timeout';
      for (const d of fut) {
        if (d.low <= st.stop_loss) { ret = st.stop_loss / px - 1; outcome = 'stop'; break; }
        if (d.high >= st.target_1) { ret = st.target_1 / px - 1; outcome = 'target'; break; }
      }
      rows.push({ status: st.status, p: st.model.p_target, ev: st.model.expected_return_pct, outcome, ret: ret * 100 - ROUNDTRIP_COST_PCT, hold: (fut[fut.length - 1].close / px - 1) * 100 });
    }
    await tick();
  }
  const summarize = (g) => ({
    n: g.length, hit_rate_pct: round((g.filter((x) => x.outcome === 'target').length / g.length) * 100, 1),
    stop_rate_pct: round((g.filter((x) => x.outcome === 'stop').length / g.length) * 100, 1),
    avg_return_pct: round(mean(g.map((x) => x.ret)), 2), hold_return_pct: round(mean(g.map((x) => x.hold)), 2),
    edge_vs_hold_pct: round(mean(g.map((x) => x.ret)) - mean(g.map((x) => x.hold)), 2), model_p_pct: round(mean(g.map((x) => x.p)), 1),
  });
  const byStatus = {};
  for (const st of [...new Set(rows.map((r) => r.status))]) byStatus[st] = summarize(rows.filter((r) => r.status === st));
  if (rows.length) byStatus.ALL = summarize(rows);
  const calib = [];
  for (const [lo, hi] of [[0, 20], [20, 40], [40, 60], [60, 80], [80, 101]]) {
    const g = rows.filter((r) => r.p >= lo && r.p < hi);
    if (g.length >= 30) {
      calib.push({ bucket: `${lo}–${Math.min(hi, 100)} %`, n: g.length, predicted_pct: round(mean(g.map((x) => x.p)), 1),
        actual_pct: round((g.filter((x) => x.outcome === 'target').length / g.length) * 100, 1), ev_model_pct: round(mean(g.map((x) => x.ev)), 2), ev_actual_pct: round(mean(g.map((x) => x.ret)), 2) });
    }
  }
  return [byStatus, calib];
}

/** Aligned close panel {dates, cols: {sym: Float64Array with NaN}} with forward-fill of up to 3 missing days. */
function panel(histories) {
  const dates = [...new Set(Object.values(histories).flatMap((h) => h.map((r) => r.date)))].sort();
  const idx = new Map(dates.map((d, i) => [d, i]));
  const cols = {};
  for (const [s, h] of Object.entries(histories)) {
    const a = new Float64Array(dates.length).fill(NaN);
    for (const r of h) a[idx.get(r.date)] = r.close;
    let lastV = NaN, gap = 0;
    for (let i = 0; i < a.length; i++) {
      if (!Number.isNaN(a[i])) { lastV = a[i]; gap = 0; } else if (!Number.isNaN(lastV) && gap < 3) { a[i] = lastV; gap++; }
    }
    cols[s] = a;
  }
  return { dates, cols };
}

function sma(a, w, i) {
  if (i < w - 1) return NaN;
  let s = 0;
  for (let k = i - w + 1; k <= i; k++) { if (Number.isNaN(a[k])) return NaN; s += a[k]; }
  return s / w;
}

function momentumPart({ dates, cols }, rule, horizon = 60, step = 5) {
  if (!rule) return {};
  const syms = Object.keys(cols);
  const top = [], all = [], bottom = [], beats = [];
  for (let i = 252; i < dates.length - horizon; i += step) {
    const pts = [];
    for (const s of syms) {
      const c = cols[s];
      const m = c[i - 21] / c[i - 252] - 1, f = c[i + horizon] / c[i] - 1;
      if (Number.isNaN(m) || Number.isNaN(f)) continue;
      pts.push({ m, f, up: c[i] > sma(c, 200, i) });
    }
    if (pts.length < 12) continue;
    const ms = pts.map((p) => p.m).sort((a, b) => a - b);
    const qHi = quantile(ms, rule.momentum_top_quantile), qLo = quantile(ms, rule.momentum_low_quantile);
    const sel = pts.filter((p) => p.m >= qHi && p.up && p.m > 0);
    if (!sel.length) continue;
    const t = mean(sel.map((p) => p.f)), a = mean(pts.map((p) => p.f));
    top.push(t); all.push(a); bottom.push(mean(pts.filter((p) => p.m <= qLo).map((p) => p.f))); beats.push(t > a ? 1 : 0);
  }
  if (!top.length) return {};
  const py = 252 / horizon, t = mean(top), a = mean(all), b = mean(bottom);
  return {
    horizon_days: horizon, samples: top.length, top_third_return_pct: round(t * 100, 2), universe_return_pct: round(a * 100, 2), bottom_third_return_pct: round(b * 100, 2),
    excess_vs_universe_pct: round((t - a) * 100, 2), excess_vs_universe_pa_pct: round(((1 + t) ** py - (1 + a) ** py) * 100, 2),
    top_minus_bottom_pa_pct: round(((1 + t) ** py - (1 + b) ** py) * 100, 2), periods_beating_universe_pct: round(mean(beats) * 100, 1),
  };
}

function trendBreakPart({ dates, cols }, rule, horizon = 60) {
  if (!rule) return {};
  const evF = [], evDd = [], allF = [], allDd = [];
  for (const c of Object.values(cols)) {
    let prevBelow = false;
    for (let i = 0; i < dates.length; i++) {
      const s200 = sma(c, 200, i);
      const mom6 = i >= 126 ? c[i] / c[i - 126] - 1 : NaN;
      const below = c[i] < s200 * rule.trend_break_factor && mom6 < 0;
      const event = below && !prevBelow;
      prevBelow = below;
      if (i + horizon >= dates.length || Number.isNaN(s200)) continue;
      const f = c[i + horizon] / c[i] - 1;
      if (Number.isNaN(f)) continue;
      let mn = Infinity;
      for (let k = i + 1; k <= i + horizon; k++) if (c[k] < mn) mn = c[k];
      const dd = mn / c[i] - 1;
      allF.push(f); allDd.push(dd);
      if (event) { evF.push(f); evDd.push(dd); }
    }
  }
  if (evF.length < 20) return {};
  return {
    horizon_days: horizon, events: evF.length, after_signal_return_pct: round(mean(evF) * 100, 2), normal_return_pct: round(mean(allF) * 100, 2),
    after_signal_worst_dip_pct: round(mean(evDd) * 100, 2), normal_worst_dip_pct: round(mean(allDd) * 100, 2),
    after_signal_vol_pct: round(sd(evF) * 100, 2), normal_vol_pct: round(sd(allF) * 100, 2),
  };
}

function rsiPart(histories, rule, horizon = 20) {
  if (!rule) return {};
  const ev = [], al = [];
  for (const h of Object.values(histories)) {
    const c = h.map((r) => r.close);
    const r = wilderRsiSeries(c);
    for (let i = 0; i + horizon < c.length; i++) {
      const f = c[i + horizon] / c[i] - 1;
      al.push(f);
      if (r[i] != null && r[i] < rule.oversold_rsi) ev.push(f);
    }
  }
  if (ev.length < 20) return {};
  return { horizon_days: horizon, events: ev.length, after_oversold_return_pct: round(mean(ev) * 100, 2), normal_return_pct: round(mean(al) * 100, 2),
    after_oversold_positive_pct: round((ev.filter((x) => x > 0).length / ev.length) * 100, 1), normal_positive_pct: round((al.filter((x) => x > 0).length / al.length) * 100, 1) };
}

export async function runBacktest(extraSymbols = []) {
  if (STATE.running) return getStats();
  Object.assign(STATE, { running: true, progress: 'Lade Kursdaten …', last_error: null });
  try {
    const t0 = Date.now();
    const symbols = [...new Set([...S.UNIVERSE.map((u) => u.symbol), ...extraSymbols])];
    const histories = {};
    let done = 0;
    await Promise.all(symbols.map(async (s) => {
      try {
        const h = await Y.history(s, 24);
        if (h.rows.length > 600) histories[s] = h.rows;
      } catch { /* skip symbol */ }
      STATE.progress = `Lade Kursdaten ${++done}/${symbols.length}`;
    }));
    STATE.progress = 'Teste Swing-Signale …';
    const [swingStatus, calib] = await swingPart(histories);
    STATE.progress = 'Teste Momentum- und Trend-Regeln …';
    await tick();
    const pnl = panel(histories);
    const own = (await kvGet('device_rules', null))?.backtest; // the user's thresholds, from the PC; without them only the swing model is tested
    const rule = own && Object.keys(own).length ? own : null;
    const start = Object.values(histories).reduce((m, h) => (h[0].date < m ? h[0].date : m), '9999');
    const stats = {
      generated_at: new Date().toISOString().slice(0, 19), duration_s: round((Date.now() - t0) / 1000, 1), symbols: Object.keys(histories).sort(), period_from: start,
      swing_status: swingStatus, swing_calibration: calib, momentum: momentumPart(pnl, rule), trend_break: trendBreakPart(pnl, rule), rsi_oversold: rsiPart(histories, rule),
      caveat: 'Vergangene Ergebnisse auf einer Auswahl großer Aktien; keine Garantie für die Zukunft. Kosten pauschal 0,25 % pro Trade, Steuern nicht berücksichtigt.',
    };
    await setStats(stats);
    return stats;
  } catch (e) {
    STATE.last_error = String(e?.message || e);
    return getStats();
  } finally {
    Object.assign(STATE, { running: false, progress: '' });
  }
}
export { panel, momentumPart, trendBreakPart, rsiPart, swingPart };
