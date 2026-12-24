// The day's banner and its settings on the phone (port of backend/surprise.py - keep both in sync).
import { getSettings, setSetting } from './db';
import { portfolioHistory, pricedShare } from './portfolio';
import { isTradingDay } from './tradingCalendar';
import { autoSync } from './backup';

const SWITCHES = ['win', 'loss', 'quotes'];
const MIN_DAYS = 20, MIN_MONTH = 5, MIN_WEEK = 3, MIN_PRICED = 0.9;
const PC_WAIT_MS = 5000;

const clean = (raw) => ({
  ...Object.fromEntries(SWITCHES.map((k) => [k, raw?.[k] !== false])),
  own: [...new Map((raw?.own || []).map((q) => [String(q?.text || '').trim().slice(0, 200), q?.sprache === 'en' ? 'en' : 'de'])
    .filter(([text]) => text)).entries()].map(([text, sprache]) => ({ text, sprache })).slice(0, 300),
  hidden: [...new Set((raw?.hidden || []).map(String))].slice(0, 1000),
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

export const bannerDay = async () => (await getSettings()).surprise_banner_day || '';
export async function seen(day) {
  if (day && day > (await bannerDay())) await setSetting('surprise_banner_day', day);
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

export function occasion(points, today) {
  const rows = tradingDays(points, today);
  const last = rows[rows.length - 1];
  if (!last || last.day !== lastCompleted(today) || !last.change) return null;
  const { day, change, profit } = last;
  const sign = change > 0 ? 1 : -1;
  const long = rows.length >= MIN_DAYS;
  const best = (days, atLeast) => days.length >= atLeast && days.slice(0, -1).every((r) => sign * change > sign * r.change);
  const out = { tone: sign > 0 ? 'win' : 'loss', date: day, change, profit };
  if (long && best(rows, MIN_DAYS)) return { ...out, kind: 'record' };
  if (long && sign > 0) {
    const high = Math.max(0, ...rows.slice(0, -1).map((r) => r.profit));
    const mark = MARKS.filter((m) => high < m && m <= profit).pop();
    if (mark) return { ...out, kind: 'mark', mark };
    if (profit > high) return { ...out, kind: 'high' };
  }
  if (best(rows.filter((r) => r.day.slice(0, 7) === day.slice(0, 7)), MIN_MONTH)) return { ...out, kind: 'month' };
  if (best(rows.filter((r) => mondayOf(r.day) === mondayOf(day)), MIN_WEEK)) return { ...out, kind: 'week' };
  return null;
}

const localDay = () => new Date().toLocaleDateString('sv-SE');

export async function claim() {
  const today = localDay();
  // the PC may have shown today's banner already: ask it first, without waiting long for one that is away
  if ((await bannerDay()) < today) await Promise.race([autoSync('open'), new Promise((r) => setTimeout(r, PC_WAIT_MS))]);
  const cfg = await config();
  if ((await bannerDay()) >= today || !(cfg.win || cfg.loss)) return null;
  const { points } = await portfolioHistory();
  if (!points.length || pricedShare(lastCompleted(today)) < MIN_PRICED) return null;
  const found = occasion(points, today);
  if ((await bannerDay()) >= today) return null;
  await seen(today);
  autoSync('claimed').catch(() => {}); // so that the PC knows
  return found && cfg[found.tone] ? found : null;
}
