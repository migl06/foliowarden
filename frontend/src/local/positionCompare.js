// "Which position runs best?": price return of every depot position over the same period, in percent only,
// so a small position counts exactly as much as a large one (equal weighting).
import { history } from './yahoo';
import { positionSymbol } from './market';

export const PERIODS = [
  { v: '1D', l: 'Heute' }, { v: '1W', l: '1 Woche' }, { v: '2W', l: '2 Wochen' }, { v: '1M', l: '1 Monat' },
  { v: '3M', l: '3 Monate' }, { v: '6M', l: '6 Monate' }, { v: 'YTD', l: 'Seit Jahresbeginn' }, { v: '1Y', l: '1 Jahr' },
];

const DAY = 864e5;
const iso = (d) => d.toISOString().slice(0, 10);

/** First day of the period, relative to the last available trading day `last` (ISO). */
function startOf(range, last) {
  const d = new Date(`${last}T00:00:00Z`);
  if (range === 'YTD') return `${d.getUTCFullYear() - 1}-12-31`; // last close of the previous year
  if (range === '1D') return null; // previous trading day, handled by the caller
  if (range === '1W') return iso(new Date(d - 7 * DAY));
  if (range === '2W') return iso(new Date(d - 14 * DAY));
  if (range === '1Y') { d.setUTCFullYear(d.getUTCFullYear() - 1); return iso(d); }
  d.setUTCMonth(d.getUTCMonth() - { '1M': 1, '3M': 3, '6M': 6 }[range]);
  return iso(d);
}

/** Last row on or before `date` (rows ascending); null if the series starts later. */
function rowOnOrBefore(rows, date) {
  let lo = 0, hi = rows.length - 1, best = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (rows[mid].date <= date) { best = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return best < 0 ? null : best;
}

/** Daily closes in euro (foreign currencies converted with the daily exchange rate). */
async function eurRows(symbol) {
  const h = await history(symbol);
  let rows = h.rows;
  const cur = (h.currency || 'EUR').trim();
  if (cur.toUpperCase() !== 'EUR' && rows?.length) {
    const pence = cur === 'GBp' || cur === 'GBX';
    const code = pence ? 'GBP' : cur.toUpperCase();
    try {
      const fx = (await history(`EUR${code}=X`)).rows;
      rows = rows.map((r) => {
        const i = rowOnOrBefore(fx, r.date);
        const rate = fx[i ?? 0].close;
        return { ...r, close: r.close / (pence ? 100 : 1) / rate };
      });
    } catch { /* keep the price in its own currency: still close enough for a ranking */ }
  }
  return rows;
}

async function positionReturn(p, range) {
  const symbol = await positionSymbol(p);
  const rows = await eurRows(symbol);
  if (!rows?.length || rows.length < 2) throw new Error('keine Kursdaten');
  const last = rows[rows.length - 1];
  let a;
  if (range === '1D') a = rows[rows.length - 2];
  else {
    const i = rowOnOrBefore(rows, startOf(range, last.date));
    a = i == null ? rows[0] : rows[i];
  }
  if (!(a.close > 0) || !(last.close > 0)) throw new Error('keine Kursdaten');
  const startDate = range === '1D' ? a.date : startOf(range, last.date);
  return { ret: (last.close / a.close - 1) * 100, from: a.date, to: last.date, partial: rows[0].date > startDate };
}

/** [{ key, name, ret (%), from, to, partial, weight, error? }] sorted best first, one entry per security. */
export async function comparePositions(positions, range) {
  const seen = new Map();
  for (const p of positions) { // same security at two brokers: one row
    const key = p.isin && !p.isin.startsWith('MB_') ? p.isin : p.symbol || p.name;
    const prev = seen.get(key);
    if (prev) prev.value += Number(p.total_value) || 0;
    else seen.set(key, { key, p, name: p.name || p.symbol, value: Number(p.total_value) || 0 });
  }
  const out = await Promise.all([...seen.values()].map(async ({ key, p, name, value }) => {
    try { return { key, name, p, value, ...(await positionReturn(p, range)) }; }
    catch (e) { return { key, name, p, value, ret: null, error: e?.message || 'nicht verfügbar' }; }
  }));
  return out.sort((a, b) => (b.ret ?? -Infinity) - (a.ret ?? -Infinity));
}
