// The history of a Sim-Depot as the banner needs it (port of backend/surprise_sim.py - keep both in sync).
import { isTradingDay } from './tradingCalendar';

const cents = (v) => Math.round(v * 100) / 100;
const dayAfter = (day, n = 1) => new Date(Date.parse(day) + n * 864e5).toISOString().slice(0, 10);

const factor = (splits, day) => (splits || []).reduce((f, [ex, ratio]) => (ex > day ? f * ratio : f), 1);

/** Cash and holdings (symbol -> {shares in today's units, booking price}) at the end of `day`. */
function holdings(entries, day, splits) {
  let cash = 0;
  const held = new Map();
  for (const e of entries) {
    if (e.date > day) break;
    if (['START', 'BUY', 'SELL', 'DIV'].includes(e.kind)) cash += e.amount || 0;
    if (e.kind === 'BUY') {
      const f = factor(splits[e.symbol], e.date);
      held.set(e.symbol, { shares: (held.get(e.symbol)?.shares || 0) + e.shares * f, price: e.price / f });
    } else if (e.kind === 'SELL') held.delete(e.symbol);
  }
  return { cash, held };
}

/** [date, close] of the last close up to `day`, else []. */
function lastClose(closes, days, day) {
  let lo = 0, hi = days.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (days[mid] <= day) lo = mid + 1; else hi = mid; }
  return lo ? [days[lo - 1], closes[days[lo - 1]]] : [];
}

const sortedDays = (closes) => Object.fromEntries(Object.entries(closes).map(([s, c]) => [s, Object.keys(c).sort()]));

export function daily(b, closes, splits, today) {
  const keys = sortedDays(closes);
  const points = [], priced = {};
  for (let day = b.start; day < today; day = dayAfter(day)) {
    if (!isTradingDay(new Date(`${day}T12:00:00`))) continue;
    const week = dayAfter(day, -6);
    const { cash, held } = holdings(b.entries, day, splits);
    let value = cash, total = 0, real = 0;
    for (const [sym, h] of held) {
      const [on, close] = lastClose(closes[sym] || {}, keys[sym] || [], day);
      const worth = h.shares * (on ? close : h.price);
      value += worth;
      total += worth;
      if (on && on >= week) real += worth;
    }
    points.push({ date: day, profit: cents(value - b.capital) });
    priced[day] = total ? real / total : 1;
  }
  return { points, priced };
}

export function intraday(b, bars, closes, splits, today) {
  const keys = sortedDays(closes);
  const heldToday = holdings(b.entries, today, splits).held;
  const stamps = [...new Set(Object.entries(bars).flatMap(([s, rows]) => rows.map(([ts]) => ts)
    .filter((ts) => (b.start <= ts.slice(0, 10) && ts.slice(0, 10) < today) || (ts.slice(0, 10) === today && heldToday.has(s)))))].sort();
  const ordered = Object.entries(bars).map(([s, rows]) => [s, [...rows].sort((a, z) => (a[0] < z[0] ? -1 : 1))]);
  const at = {}, last = {}, points = [];
  let day = null, state = null;
  for (const ts of stamps) {
    for (const [s, rows] of ordered) {
      at[s] ??= 0;
      while (at[s] < rows.length && rows[at[s]][0] <= ts) { last[s] = rows[at[s]][1]; at[s] += 1; }
    }
    if (ts.slice(0, 10) !== day) {
      day = ts.slice(0, 10);
      state = holdings(b.entries, day, splits);
    }
    let value = state.cash;
    for (const [s, h] of state.held) value += h.shares * (last[s] || lastClose(closes[s] || {}, keys[s] || [], day)[1] || h.price);
    points.push({ date: ts, profit: cents(value - b.capital) });
  }
  return points;
}

export const symbols = (b) => [...new Set(b.entries.filter((e) => e.kind === 'BUY').map((e) => e.symbol))].sort();
