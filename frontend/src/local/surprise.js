// The banner of the day and of today, and its settings on the phone (port of backend/surprise.py - keep both in sync).
// What this phone has shown is its own (kv surprise_shown) and never leaves it; what is shown today goes to the PC and comes from it
// (kv surprise_events), so that each of them shows the same event once. An event of the real depot is in the chosen currency
// (converted.js) and keeps it: `currency`, and `day` then reads "2026-12-31 CHF". An older app takes that for another day and leaves
// the event out, instead of showing the amount in euro.
import { getSettings, setSetting, kvGet, kvUpdate, getPositions } from './db';
import { portfolioHistory, portfolioIntraday, pricedShare, symbolCloses, symbolBars, courseFresh } from './portfolio';
import * as Sim from './surpriseSim';
import { isTradingDay } from './tradingCalendar';
import { autoSync } from './backup';
import { EVENTS } from '../surpriseEvents';
import { depot as depotRates } from './converted';
import { known } from '../currency.js';

const SWITCHES = ['win', 'loss', 'quotes'];
const MIN_DAYS = 20, MIN_MONTH = 5, MIN_WEEK = 3, MIN_PRICED = 0.9;
const MAX_EVENTS = 20, BARS_TTL = 300e3;
const NEEDS = { mark: ['mark'], recovered: ['days'], run: ['amount', 'days'], rebound: ['amount', 'days'], drawdown: ['amount'], streak: ['amount', 'days'],
  best_month: ['amount'], turnaround: ['amount'], swing: ['amount', 'days'] };
const RUN = 5, LONG_AGO = 20, DIP = 4, MAX_MORE = 2;
const KEEP_SEEN = 60, MIN_RANGES = 10, SPARK = 30;
const STREAKS = [5, 7, 10, 15, 20, 25, 30, 40, 50];
// depot of the app -> book of the simulation; each keeps its own day and seen, the settings count for all
const SIM_DEPOTS = { sim: 'ki', regel: 'regel', live: 'live' };
const DEPOTS = ['real', ...Object.keys(SIM_DEPOTS)];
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

const localDay = () => new Date().toLocaleDateString('sv-SE');
const list = (text) => { try { const d = JSON.parse(text || '[]'); return Array.isArray(d) ? d.map(String) : []; } catch { return []; } };
const keyOf = (o) => `${o.date}:${o.tone}.${o.kind}`;

const SHOWN = 'surprise_shown', SHARED = 'surprise_events';
/** Earlier versions kept this among the settings, which an import replaces. */
const taken = async () => {
  const s = (await getSettings()) || {};
  return Object.fromEntries(DEPOTS.map((d) => [d, { day: s[named('surprise_banner_day', d)] || '', seen: list(s[named('surprise_seen', d)]) }]));
};
/** Before settings are replaced: what has been shown here must not come again. */
export const migrate = async () => { if (!(await kvGet(SHOWN, null))) await kvUpdate(SHOWN, null, async (all) => all || taken()); };
const change = async (depot, fn) => {
  await migrate();
  return kvUpdate(SHOWN, {}, (all) => ({ ...all, [depot]: fn({ day: '', seen: [], ...all[depot] }) }));
};
const shown = async (depot) => { await migrate(); return { day: '', seen: [], ...(await kvGet(SHOWN, {}))[depot] }; };
export const bannerDay = async (depot = 'real') => (await shown(depot)).day;
export const seenKeys = async (depot = 'real') => (await shown(depot)).seen;

/** Picks what this phone has not shown yet and remembers it. `day`: the look back of that day is used up with it, `once`: only if it
 * was not before. */
async function take(depot, found, cfg, { day = '', once = false } = {}) {
  const choose = (s) => (once && s.day >= day ? null : pick(found.filter((o) => !s.seen.includes(keyOf(o))), cfg));
  if (!once && !choose(await shown(depot))) return null; // asked often: nothing is written
  let picked = null;
  await change(depot, (s) => {
    picked = choose(s);
    const seen = picked ? [...new Set([...s.seen, ...[picked, ...picked.more].map(keyOf)])].sort().slice(-KEEP_SEEN) : s.seen;
    return { day: (picked || once) && day > s.day ? day : s.day, seen };
  });
  return picked;
}

const isNumber = (v) => typeof v === 'number' && Math.abs(v) < 1e15;
const isDay = (v) => typeof v === 'string' && /^\d{4}-\d\d-\d\d$/.test(v) && !Number.isNaN(Date.parse(v)) && iso(new Date(v)) === v;

/** One occasion from another device, null if it is broken or this version does not know its kind. */
function occasion(raw) {
  if (!raw || typeof raw !== 'object' || !EVENTS.includes(`${raw.tone}.${raw.kind}`) || !isDay(raw.date)) return null;
  const needs = ['change', 'profit', ...(NEEDS[raw.kind] || [])];
  if (!needs.every((k) => isNumber(raw[k]))) return null;
  return { ...Object.fromEntries(['tone', 'kind', 'date', ...needs].map((k) => [k, raw[k]])), ...(known(raw.currency) ? { currency: raw.currency } : {}), ...(raw.live === true ? { live: true } : {}) };
}
const stamp = (o, today) => (o.currency ? `${today} ${o.currency}` : today);

/** A banner from another device or the storage; only one of today counts. */
function event(raw, today) {
  const o = occasion(raw);
  if (!o || raw.day !== stamp(o, today) || !(o.live ? o.date === today : o.date < today)) return null;
  const more = (Array.isArray(raw.more) ? raw.more : []).slice(0, MAX_MORE).map(occasion).filter((m) => m?.date === o.date && m.currency === o.currency);
  const spark = (Array.isArray(raw.spark) ? raw.spark : []).slice(-SPARK - 1);
  return { ...o, more, spark: spark.every(isNumber) ? spark : [], day: raw.day };
}

function checked(data, today) {
  const out = {};
  for (const depot of DEPOTS) {
    const rows = Array.isArray(data?.[depot]) ? data[depot].slice(0, MAX_EVENTS).map((r) => event(r, today)).filter(Boolean) : [];
    if (rows.length) out[depot] = rows.filter((e, i) => rows.findIndex((x) => keyOf(x) === keyOf(e)) === i);
  }
  return out;
}

/** { depot: [banner] } of today, shown here or on another device; this goes to the PC. */
export const events = async () => checked(await kvGet(SHARED, null), localDay());
/** Keeps what is new among these events of another device (an older one sends none). */
export async function receive(theirs) {
  const today = localDay(), found = checked(theirs, today);
  if (!Object.keys(found).length) return;
  await kvUpdate(SHARED, null, (all) => {
    const mine = checked(all, today);
    for (const [depot, rows] of Object.entries(found)) {
      const have = mine[depot] || [];
      mine[depot] = [...have, ...rows.filter((e) => !have.some((h) => keyOf(h) === keyOf(e)))].slice(0, MAX_EVENTS);
    }
    return mine;
  });
}
/** Changes as soon as there is another event today, also one the background worker brought: the open app asks at once. */
export const news = async () => Object.entries(await events()).flatMap(([depot, rows]) => rows.map((e) => `${depot}:${keyOf(e)}`)).join(' ');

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

async function show(source, found, cfg, depot, today, how) {
  const { points, currency } = source;
  const picked = await take(depot, currency ? found.map((o) => ({ ...o, currency })) : found, cfg, how);
  if (!picked) return null;
  const spark = points.filter((p) => p.date < picked.date).slice(-SPARK).map((p) => cents(p.profit));
  const banner = { ...picked, spark: [...spark, picked.profit] };
  await receive({ [depot]: [{ ...banner, day: stamp(banner, today) }] });
  autoSync('claimed').catch(() => {}); // the PC shows it, too
  return banner;
}

/** What another device shows today and this phone has not shown yet, the look back first. */
async function received(cfg, depot, today) {
  const rows = (await events())[depot] || [];
  for (const e of [...rows].sort((a, b) => !!a.live - !!b.live)) {
    const { more, spark } = e;
    const picked = await take(depot, [occasion(e), ...more], cfg, { day: e.live ? '' : today });
    if (picked) return { ...picked, spark };
  }
  return null;
}

/** The banner is looked for after every price update; hourly prices are fetched at most every five minutes (sooner after a booking or
 * if there were none). */
const kept = new Map(); // depot -> { at, basis, bars }
async function barsOf(depot, basis, load) {
  const hit = kept.get(depot);
  if (hit?.basis === basis && Date.now() - hit.at < (hit.bars.length ? BARS_TTL : 60e3)) return hit.bars;
  const bars = await load();
  kept.set(depot, { at: Date.now(), basis, bars });
  return bars;
}

async function realSource(today) {
  const fx = await depotRates();
  const { points } = await portfolioHistory(null, null, fx);
  const intraday = async () => {
    const now = points[points.length - 1]; // follows the quotes
    const held = (await getPositions()).map((p) => `${p.isin}|${p.shares}`).sort();
    const found = await barsOf('real', JSON.stringify([today, fx?.ccy, now.net_invested, held]), async () => (await portfolioIntraday('1M', null, fx)).points);
    if (found.at(-1)?.date.slice(0, 10) !== today || now.date !== today) return found; // nothing trades today
    const d = new Date();
    return [...found, { date: new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16), profit: now.profit }];
  };
  return { points, priced: pricedShare, intraday, currency: fx?.ccy };
}

/** A Sim-Depot from the ledger the PC copied. */
async function simSource(b, depot, today) {
  const names = Sim.symbols(b);
  const closes = {}, splits = {};
  await Promise.all(names.map(async (s) => {
    try { ({ closes: closes[s], splits: splits[s] } = await symbolCloses(s)); } catch { /* booking prices */ }
  }));
  const { points, priced } = Sim.daily(b, closes, splits, today);
  const intraday = () => barsOf(depot, JSON.stringify([today, b.entries]), async () => {
    const bars = {};
    await Promise.all(names.map(async (s) => { bars[s] = await symbolBars(s).catch(() => []); }));
    return Sim.intraday(b, bars, closes, splits, today);
  });
  return { points, priced: (day) => priced[day] || 0, intraday };
}

const tried = new Map(); // depot -> when its own prices were last asked

export async function claim(depot = 'real') {
  const today = localDay();
  if (!DEPOTS.includes(depot)) return null;
  const cfg = await config();
  const open = (await bannerDay(depot)) < today;
  if (!(cfg.win || cfg.loss)) {
    if (open) await change(depot, (s) => ({ ...s, day: today }));
    return null;
  }
  // without a running simulation there is nothing
  const basis = depot === 'real' ? null : (await kvGet('sim_snapshot', null))?.books?.[SIM_DEPOTS[depot]]?.surprise;
  if (depot !== 'real' && !basis?.entries) return null;
  // the PC may have something, but nobody waits for it: what it brings is asked for as soon as it is there (news)
  if (open) autoSync('resume').catch(() => {});
  const theirs = await received(cfg, depot, today);
  if (theirs) return theirs;
  // without a network, or in a Sim-Depot whose prices only come from the hourly ones, not with every price update
  if (!(depot === 'real' && courseFresh()) && Date.now() - (tried.get(depot) || 0) < 60e3) return null;
  tried.set(depot, Date.now());
  const source = await (depot === 'real' ? realSource(today) : simSource(basis, depot, today));
  const { points } = source;
  if (!points.length) return null;
  if ((await bannerDay(depot)) < today && source.priced(lastCompleted(today)) >= MIN_PRICED) {
    const found = await show(source, occasions(points, today), cfg, depot, today, { day: today, once: true });
    if (found) return found;
  }
  if (!trading(today)) return null;
  const { series, ranges } = dayRanges(await source.intraday(), today);
  return show(source, todayOccasions(points, series, ranges, today), cfg, depot, today);
}
