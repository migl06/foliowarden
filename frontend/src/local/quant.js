// Indicators + Monte-Carlo barrier model (port of backend/quant.py). Works on ratios, so currency doesn't matter.
import S from './staticData.json' with { type: 'json' };

export const TRADING_DAYS = 252;
export const EQUITY_DRIFT_PA = 0.07;
export const ROUNDTRIP_COST_PCT = 0.25;
export const TAX_RATE = 0.26375;
export const SWING_HORIZON_DAYS = 20;

const mean = (a) => a.reduce((s, x) => s + x, 0) / (a.length || 1);
const std = (a) => {
  if (a.length < 2) return 0;
  const m = mean(a);
  return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1));
};

/** Wilder smoothing (pandas ewm(alpha=1/n, adjust=False)) – returns the last value. */
function wilderLast(values, n) {
  let y = null;
  const a = 1 / n;
  for (const x of values) {
    if (x == null || Number.isNaN(x)) continue;
    y = y == null ? x : (1 - a) * y + a * x;
  }
  return y;
}

export function wilderRsiSeries(close, n = 14) {
  const out = new Array(close.length).fill(null);
  let g = null, l = null;
  const a = 1 / n;
  for (let i = 1; i < close.length; i++) {
    const d = close[i] - close[i - 1];
    const up = Math.max(d, 0), dn = Math.max(-d, 0);
    g = g == null ? up : (1 - a) * g + a * up;
    l = l == null ? dn : (1 - a) * l + a * dn;
    if (i >= n) out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
  }
  return out;
}

export function wilderRsi(close, n = 14) {
  const s = wilderRsiSeries(close, n);
  return s[s.length - 1] ?? 50;
}

export function wilderAtr(high, low, close, n = 14) {
  const tr = high.map((h, i) => (i === 0 ? h - low[i] : Math.max(h - low[i], Math.abs(h - close[i - 1]), Math.abs(low[i] - close[i - 1]))));
  return wilderLast(tr, n);
}

/** Point-in-time features from rows [{open,high,low,close}] (needs >= 60 rows, ideally >= 260). */
export function features(rows) {
  if (!rows || rows.length < 60) return null;
  const close = rows.map((r) => r.close), high = rows.map((r) => r.high), low = rows.map((r) => r.low);
  const n = close.length;
  const px = close[n - 1];
  const logret = [];
  for (let i = 1; i < n; i++) logret.push(Math.log(close[i] / close[i - 1]));
  const ret = (a, b) => (n > a ? close[n - 1 - b] / close[n - 1 - a] - 1 : null);
  const sma50 = mean(close.slice(-50));
  const sma200 = n >= 200 ? mean(close.slice(-200)) : null;
  const high252 = Math.max(...high.slice(-252));
  const atr = wilderAtr(high, low, close);
  const volD = std(logret.slice(-60));
  const last = logret[logret.length - 1];
  return {
    price: px, sma50, sma200,
    rsi: wilderRsi(close),
    atr, atr_pct: (atr / px) * 100,
    vol_daily: volD, vol_annual_pct: volD * Math.sqrt(TRADING_DAYS) * 100,
    mom_12_1: ret(252, 21), mom_6m: ret(126, 0), mom_1m: ret(21, 0),
    dist_sma200_pct: sma200 ? (px / sma200 - 1) * 100 : null,
    drawdown_pct: (px / high252 - 1) * 100,
    uptrend: Boolean(sma200 && px > sma200 && sma50 > sma200),
    day_change_pct: (close[n - 1] / close[n - 2] - 1) * 100,
    day_sigma: volD > 0 ? Math.abs(last) / volD : 0,
  };
}

export const isFund = (symbol, name = '') => {
  const s = (symbol || '').toUpperCase(), n = (name || '').toUpperCase();
  return s.startsWith('IE') || s.startsWith('LU') || S.BROAD_ETF_HINTS.some((h) => n.includes(h));
};

/** Same strict criteria as backend/advisor.py. `rule`: the user's thresholds (device_rules, from the PC); without them nothing qualifies. */
export const isBuyCandidate = (f, rank, rule) => Boolean(rule?.buy_max) && rank >= rule.buy_rank_min && f.uptrend && (f.dist_sma200_pct || 0) >= rule.buy_above_sma200_pct
  && (f.rsi || 50) >= rule.buy_rsi_min && (f.rsi || 50) <= rule.buy_rsi_max && (f.vol_annual_pct || 0) <= rule.buy_vol_max_pct && (f.atr_pct || 0) <= rule.buy_atr_max_pct;

/** Share of all historical holding periods of `years` that ended with a gain (past data, no guarantee). */
export function rollingPositiveRate(rows, years = 3) {
  if (!rows) return null;
  const close = rows.map((r) => r.close);
  const w = Math.round(years * TRADING_DAYS);
  if (close.length < w + TRADING_DAYS) return null;
  const fwd = [];
  for (let i = 0; i + w < close.length; i++) fwd.push(close[i + w] / close[i] - 1);
  const sorted = [...fwd].sort((a, b) => a - b);
  return {
    years, positive_pct: round((fwd.filter((x) => x > 0).length / fwd.length) * 100, 1),
    worst_pct: round(sorted[0] * 100, 1), median_pct: round(sorted[Math.floor(sorted.length / 2)] * 100, 1), samples: fwd.length,
  };
}

export const round = (v, d = 2) => (v == null || Number.isNaN(v) ? null : Math.round(v * 10 ** d) / 10 ** d);

/* ---------------------------------------------------------------- barrier model */

const PATHS = 4000, STEPS = 60;
let Z = null;
function normals() {
  if (Z) return Z;
  // deterministic standard normals (mulberry32 + Box-Muller)
  let s = 42 >>> 0;
  const rnd = () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  Z = new Float64Array(PATHS * STEPS);
  for (let i = 0; i < Z.length; i += 2) {
    const u = Math.max(rnd(), 1e-12), v = rnd();
    const r = Math.sqrt(-2 * Math.log(u));
    Z[i] = r * Math.cos(2 * Math.PI * v);
    Z[i + 1] = r * Math.sin(2 * Math.PI * v);
  }
  return Z;
}

/**
 * Probability that the price touches +upPct before -downPct within `horizon` trading days
 * (random walk with drift, continuity-corrected for intraday touches) and the expected trade
 * return after costs vs. simply holding.
 */
export function barrierModel(upPct, downPct, volDaily, { horizon = SWING_HORIZON_DAYS, driftPa = EQUITY_DRIFT_PA, paths = PATHS } = {}) {
  const z = normals();
  horizon = Math.min(horizon, STEPS);
  paths = Math.min(paths, PATHS);
  const vol = Math.max(Number(volDaily) || 0, 1e-4);
  const mu = driftPa / TRADING_DAYS - 0.5 * vol * vol;
  const up = Math.log(1 + Math.max(upPct, 0.05) / 100);
  const dn = Math.log(1 - Math.min(Math.max(downPct, 0.05), 95) / 100);
  const shift = 0.5826 * vol;
  const upEff = Math.max(up - shift, 1e-6), dnEff = Math.min(dn + shift, -1e-6);
  let wins = 0, losses = 0, sumRet = 0, sumDays = 0;
  for (let p = 0; p < paths; p++) {
    let x = 0, outcome = 0, day = horizon;
    const base = p * STEPS;
    for (let t = 0; t < horizon; t++) {
      x += mu + vol * z[base + t];
      if (x >= upEff) { outcome = 1; day = t + 1; break; }
      if (x <= dnEff) { outcome = -1; day = t + 1; break; }
    }
    if (outcome === 1) { wins++; sumRet += Math.exp(up) - 1; } else if (outcome === -1) { losses++; sumRet += Math.exp(dn) - 1; } else sumRet += Math.exp(x) - 1;
    sumDays += day;
  }
  const expRet = (sumRet / paths) * 100 - ROUNDTRIP_COST_PCT;
  const holdRet = (Math.exp((driftPa / TRADING_DAYS) * horizon) - 1) * 100;
  return {
    p_target: round((wins / paths) * 100, 1), p_stop: round((losses / paths) * 100, 1),
    p_timeout: round(((paths - wins - losses) / paths) * 100, 1),
    expected_return_pct: round(expRet, 2), expected_days: round(sumDays / paths, 1),
    hold_return_pct: round(holdRet, 2), edge_vs_hold_pct: round(expRet - holdRet, 2),
  };
}

/** Estimated German capital-gains tax when selling (ignores allowance / loss pot). */
export function saleTax(shares, buyPrice, price) {
  const gain = shares * (price - buyPrice);
  return { tax: Math.max(gain, 0) * TAX_RATE, gain };
}

const erf = (x) => { // Abramowitz-Stegun 7.1.26
  const t = 1 / (1 + 0.3275911 * Math.abs(x));
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return x >= 0 ? y : -y;
};
const phi = (x) => 0.5 * (1 + erf(x / Math.SQRT2));

/** Probability (%) that the price touches +upPct at least once within `days` trading days (no stop). */
export function touchProbability(upPct, volDaily, days, driftPa = EQUITY_DRIFT_PA) {
  if (upPct <= 0) return 100;
  const vol = Math.max(Number(volDaily) || 0, 1e-4);
  const m = driftPa / TRADING_DAYS - 0.5 * vol * vol;
  const a = Math.log(1 + upPct / 100), s = vol * Math.sqrt(days);
  const p = phi((m * days - a) / s) + Math.exp(Math.min((2 * m * a) / (vol * vol), 50)) * phi((-a - m * days) / s);
  return round(Math.min(Math.max(p, 0), 1) * 100, 1);
}
