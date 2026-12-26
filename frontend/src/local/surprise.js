// The banner of the day and of today, and its settings on the phone (port of backend/surprise.py - keep both in sync).
import { getSettings, setSetting, kvGet } from './db';
import { portfolioHistory, portfolioIntraday, pricedShare, symbolCloses, symbolBars } from './portfolio';
import * as Sim from './surpriseSim';
import { isTradingDay } from './tradingCalendar';
import { autoSync } from './backup';
import { EVENTS } from '../surpriseEvents';

const SWITCHES = ['win', 'loss', 'quotes'];
const MIN_DAYS = 20, MIN_MONTH = 5, MIN_WEEK = 3, MIN_PRICED = 0.9;
const PC_WAIT_MS = 5000;
const RUN = 5, LONG_AGO = 20, DIP = 4, MAX_MORE = 2;
const KEEP_SEEN = 60, MIN_RANGES = 10, SPARK = 30;
const STREAKS = [5, 7, 10, 15, 20, 25, 30, 40, 50];
// depot of the app -> book of the simulation; each keeps its own day and seen, the settings count for all
const SIM_DEPOTS = { sim: 'ki', regel: 'regel', live: 'live' };
const named = (key, depot) => (depot === 'real' ? key : `${key}_${depot}`);

const clean = (raw) => ({
  ...Object.fromEntries(SWITCHES.map((k) => [k, raw?.[k] !== false])),
  own: [...new Map((raw?.own || []).map((q) => [String(q?.text || '').trim().slice(0, 200), q?.sprache === 'en' ? 'en' : 'de'])
    .filter(([text]) => text)).entries()].map(([text, sprache]) => ({ text, sprache })).slice(0, 300),
  hidden: [...new Set((raw?.hidden || []).map(String))].slice(0, 1000),
  off: EVENTS.filter((e) => (raw?.off || []).includes(e)),
});

async function stored() {
  try { return JSON.parse((await getSettings()).surprise_config || '{}') || {}; } catch { return {}; }
}

export const config = async () => clean(await stored());
export const raw = async () => ({ updated_at: (await stored()).updated_at || '', ...(await config()) });
export async function save(changes) {
  const next = clean({ ...(await config()), ...changes });
  const d = new Date();
  // local time without zone, like the PC writes it
  const now = new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 19);
  await setSetting('surprise_config', JSON.stringify({ updated_at: now, ...next }));
  return next;
}

export const bannerDay = async (depot = 'real') => (await getSettings())[named('surprise_banner_day', depot)] || '';
const list = (text) => { try { const d = JSON.parse(text || '[]'); return Array.isArray(d) ? d.map(String) : []; } catch { return []; } };
const join = (a, b) => [...new Set([...a, ...b.map((k) => String(k).slice(0, 40))])].sort().slice(-KEEP_SEEN);
export const joinSeen = (a, b) => JSON.stringify(join(list(a), list(b)));
export const seenKeys = async (depot = 'real') => list((await getSettings())[named('surprise_seen', depot)]);
const keyOf = (o) => `${o.date}:${o.tone}.${o.kind}`;
async function remember(keys, depot) {
  const old = await seenKeys(depot);
  const next = join(old, keys);
  if (next.join() !== [...old].sort().join()) await setSetting(named('surprise_seen', depot), JSON.stringify(next));
}

export async function seen(day, keys, depot = 'real') {
  if (day && day > (await bannerDay(depot))) await setSetting(named('surprise_banner_day', depot), day);
  if (Array.isArray(keys)) await remember(keys, depot);
}

/** Day and seen of the Sim-Depots, for the PC and from it. */
export const depotStates = async () => Object.fromEntries(await Promise.all(Object.keys(SIM_DEPOTS)
  .map(async (d) => [d, { banner_day: await bannerDay(d), seen: await seenKeys(d) }])));
export async function seenDepots(states) {
  for (const d of Object.keys(SIM_DEPOTS)) await seen(states?.[d]?.banner_day, states?.[d]?.seen, d);
}
/** A backup from the PC must not forget what this phone has shown. */
export function keepShown(mine, theirs, out) {
  for (const depot of ['real', ...Object.keys(SIM_DEPOTS)]) {
    const s = named('surprise_seen', depot), d = named('surprise_banner_day', depot);
    if (mine[s]) out[s] = joinSeen(mine[s], theirs?.[s]);
    if ((mine[d] || '') > (theirs?.[d] || '')) out[d] = mine[d];
  }
}

const iso = (d) => d.toISOString().slice(0, 10);
const trading = (day) => isTradingDay(new Date(`${day}T12:00:00`));

export function lastCompleted(today) {
  let d = new Date(`${today}T12:00:00Z`);
  do d = new Date(d.getTime() - 864e5); while (!trading(iso(d)));
  return iso(d);
}

export function tradingDays(points, today) {
  const rows = [];
  let before = 0;
  for (const p of points) {
    if (p.date < today && trading(p.date)) {
      rows.push({ day: p.date, change: Math.round((p.profit - before) * 100) / 100, profit: p.profit });
      before = p.profit;
    }
  }
  return rows;
}

const MARKS = [3, 4, 5, 6, 7, 8, 9].flatMap((n) => [1, 2, 5].map((m) => m * 10 ** n));
const mondayOf = (day) => { const t = Date.parse(day); return iso(new Date(t - ((new Date(t).getUTCDay() + 6) % 7) * 864e5)); };

const cents = (v) => Math.round(v * 100) / 100;
const sumOf = (rows) => cents(rows.reduce((s, r) => s + r.change, 0));

function streakOf(rows, sign) {
  let n = 0;
  while (n < rows.length && sign * rows[rows.length - 1 - n].change > 0) n += 1;
  return n;
}

const median = (values) => {
  const s = [...values].sort((a, b) => a - b);
  return (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2;
};

function comeback(rows) {
  const days = streakOf(rows.slice(0, -1), -1);
  const amount = sumOf(rows.slice(-1 - days, -1));
  if (days < 2 || rows[rows.length - 1].change < -amount) return null;
  const usual = median(rows.slice(-1 - LONG_AGO, -1).map((r) => Math.abs(r.change)));
  return -amount > DIP * usual ? { days, amount } : null;
}

function bestMonth(rows) {
  const { day } = rows[rows.length - 1];
  let after = new Date(`${day}T12:00:00Z`);
  do after = new Date(after.getTime() + 864e5); while (!trading(iso(after)));
  if (iso(after).slice(0, 7) === day.slice(0, 7)) return null;
  const sums = new Map();
  for (const r of rows) sums.set(r.day.slice(0, 7), (sums.get(r.day.slice(0, 7)) || 0) + r.change);
  const months = [...sums.values()].map(cents).slice(1); // the first month of a history is rarely a full one
  const last = months[months.length - 1];
  return months.length >= 3 && last > 0 && last > Math.max(...months.slice(0, -1)) ? last : null;
}

export function occasions(points, today) {
  const rows = tradingDays(points, today);
  const end = rows[rows.length - 1];
  if (!end || end.day !== lastCompleted(today) || !end.change) return [];
  const { day, change, profit } = end;
  const sign = change > 0 ? 1 : -1;
  const long = rows.length >= MIN_DAYS;
  const base = { tone: sign > 0 ? 'win' : 'loss', date: day, change, profit: cents(profit) };
  const found = [];
  const add = (kind, more) => found.push({ ...base, kind, ...more });
  const best = (days, atLeast) => days.length >= atLeast && days.slice(0, -1).every((r) => sign * change > sign * r.change);
  const record = long && best(rows, MIN_DAYS);
  if (record) add('record');
  if (sign > 0) {
    if (long) {
      const earlier = rows.slice(0, -1);
      const top = Math.max(0, ...earlier.map((r) => r.profit));
      let below = 0;
      for (let i = 0; i < earlier.length; i++) if (earlier[earlier.length - 1 - i].profit >= top) { below = i; break; }
      if (top > 0 && profit > top && below >= LONG_AGO) add('recovered', { days: below });
      const mark = MARKS.filter((m) => top < m && m <= profit).pop();
      if (mark) add('mark', { mark });
      else if (profit > top && found[found.length - 1]?.kind !== 'recovered') add('high');
    }
  }
  if (long) {
    const runs = rows.slice(RUN - 1).map((r, i) => cents(r.profit - (i ? rows[i - 1].profit : 0)));
    const run = runs[runs.length - 1];
    if (sign * run > 0 && runs.slice(0, -1).every((r) => sign * run > sign * r)) add('run', { amount: run, days: RUN });
  }
  if (sign > 0) {
    const back = comeback(rows);
    if (back) add('rebound', back);
  } else if (long) {
    let high = 0, worst = 0, older = 0, before = 0;
    for (const r of rows.slice(0, -1)) {
      high = Math.max(high, r.profit);
      before = cents(high - r.profit);
      older = worst;
      worst = Math.max(worst, before);
    }
    const drop = cents(high - profit);
    if (drop > worst && before <= older && high > 0) add('drawdown', { amount: -drop });
  }
  const streak = streakOf(rows, sign);
  if (STREAKS.includes(streak)) add('streak', { days: streak, amount: sumOf(rows.slice(-streak)) });
  if (sign > 0) {
    const month = bestMonth(rows);
    if (month !== null) add('best_month', { amount: month });
  }
  if (!record) {
    if (best(rows.filter((r) => r.day.slice(0, 7) === day.slice(0, 7)), MIN_MONTH)) add('month');
    else if (best(rows.filter((r) => mondayOf(r.day) === mondayOf(day)), MIN_WEEK)) add('week');
  }
  return found;
}

export function pick(found, cfg) {
  const on = found.filter((o) => cfg[o.tone] && !cfg.off.includes(`${o.tone}.${o.kind}`));
  return on.length ? { ...on[0], more: on.slice(1, 1 + MAX_MORE) } : null;
}

export function dayRanges(intraday, today) {
  const days = new Map();
  for (const p of intraday) {
    const key = p.date.slice(0, 10);
    if (!days.has(key)) days.set(key, []);
    days.get(key).push(p.profit);
  }
  const ranges = [];
  let now = [], before = null;
  for (const key of [...days.keys()].sort()) {
    const values = days.get(key);
    if (before !== null) {
      if (key === today) now = values;
      else if (key < today) ranges.push(cents(Math.max(before, ...values) - Math.min(before, ...values)));
    }
    before = values[values.length - 1];
  }
  return { series: now, ranges };
}

export function todayOccasions(points, series, ranges, today) {
  const rows = tradingDays(points, today);
  const prior = rows[rows.length - 1];
  if (!trading(today) || !prior || prior.day !== lastCompleted(today) || series.length < 2) return [];
  const base = prior.profit, now = series[series.length - 1];
  const change = cents(now - base);
  if (!change) return [];
  const sign = change > 0 ? 1 : -1;
  const long = rows.length >= MIN_DAYS;
  const low = cents(Math.min(base, ...series) - base), high = cents(Math.max(base, ...series) - base);
  const head = { tone: sign > 0 ? 'win' : 'loss', date: today, change, profit: cents(now), live: true };
  const found = [];
  const add = (kind, more) => found.push({ ...head, kind, ...more });
  if (long && rows.every((r) => sign * change > sign * r.change)) add('record');
  if (sign > 0 && long) {
    const top = Math.max(0, ...rows.map((r) => r.profit));
    let below = 0;
    for (let i = 0; i < rows.length; i++) if (rows[rows.length - 1 - i].profit >= top) { below = i; break; }
    if (top > 0 && now > top && below >= LONG_AGO) add('recovered', { days: below });
    const mark = MARKS.filter((m) => top < m && m <= now).pop();
    if (mark) add('mark', { mark });
    else if (now > top && found[found.length - 1]?.kind !== 'recovered') add('high');
  }
  if (sign > 0) {
    const back = comeback([...rows, { day: today, change, profit: now }]);
    if (back) add('rebound', back);
  }
  if (rows.length >= MIN_WEEK + 2) {
    const usual = median(rows.slice(-LONG_AGO).map((r) => Math.abs(r.change)));
    const far = sign > 0 ? low : high;
    if (usual > 0 && -sign * far >= usual && sign * (change - far) >= 2 * usual) add('turnaround', { amount: far });
  }
  const swing = cents(high - low);
  if (ranges.length >= MIN_RANGES && swing > Math.max(...ranges)) add('swing', { amount: swing, days: ranges.length });
  return found;
}

async function show(points, found, cfg, depot) {
  const picked = pick(found, cfg);
  if (!picked) return null;
  await remember([picked, ...picked.more].map(keyOf), depot);
  const spark = points.filter((p) => p.date < picked.date).slice(-SPARK).map((p) => cents(p.profit));
  autoSync('claimed').catch(() => {}); // so that the PC knows
  return { ...picked, spark: [...spark, picked.profit] };
}

const localDay = () => new Date().toLocaleDateString('sv-SE');

const REAL = {
  load: async () => {
    const { points } = await portfolioHistory();
    return { points, priced: pricedShare, intraday: async () => (await portfolioIntraday('1M')).points };
  },
};

/** A Sim-Depot from the ledger the PC copied; without a running simulation there is nothing. */
function simSource(book, today) {
  return {
    load: async () => {
      const b = (await kvGet('sim_snapshot', null))?.books?.[book]?.surprise;
      if (!b?.entries) return { points: [] };
      const names = Sim.symbols(b);
      const closes = {}, splits = {};
      await Promise.all(names.map(async (s) => {
        try { ({ closes: closes[s], splits: splits[s] } = await symbolCloses(s)); } catch { /* booking prices */ }
      }));
      const { points, priced } = Sim.daily(b, closes, splits, today);
      const intraday = async () => {
        const bars = {};
        await Promise.all(names.map(async (s) => { bars[s] = await symbolBars(s).catch(() => []); }));
        return Sim.intraday(b, bars, closes, splits, today);
      };
      return { points, priced: (day) => priced[day] || 0, intraday };
    },
  };
}

export async function claim(depot = 'real') {
  const today = localDay();
  if (depot !== 'real' && !SIM_DEPOTS[depot]) return null;
  // the PC may have shown it already: ask it first, without waiting long for one that is away
  if ((await bannerDay(depot)) < today) await Promise.race([autoSync('open'), new Promise((r) => setTimeout(r, PC_WAIT_MS))]);
  const cfg = await config();
  if (!(cfg.win || cfg.loss)) {
    await seen(today, null, depot);
    return null;
  }
  const source = await (depot === 'real' ? REAL : simSource(SIM_DEPOTS[depot], today)).load();
  const { points } = source;
  if (!points.length) return null;
  if ((await bannerDay(depot)) < today && source.priced(lastCompleted(today)) >= MIN_PRICED) {
    await seen(today, null, depot);
    const known = new Set(await seenKeys(depot));
    const found = await show(points, occasions(points, today).filter((o) => !known.has(keyOf(o))), cfg, depot);
    if (found) return found;
    autoSync('claimed').catch(() => {});
  }
  if (!trading(today)) return null;
  const { series, ranges } = dayRanges(await source.intraday(), today);
  const found = todayOccasions(points, series, ranges, today);
  const known = new Set(await seenKeys(depot));
  return show(points, found.filter((o) => !known.has(keyOf(o))), cfg, depot);
}
