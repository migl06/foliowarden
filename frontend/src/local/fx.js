// Rates for showing amounts in another currency than euro: the daily reference rates of the European Central Bank
// (port of backend/fx.py - keep both in sync, both run tests/fx_cases.json).
//
//   const table = await rates('CHF', view)
//   table.convert(100, '2026-03-02')    a past amount, at the rate of its day
//   table.now(100)                      an amount of today, at the newest rate
//
// Everything stored stays in euro. There is never a guess: without a rate both answer null, and the caller shows the amount in
// euro and says so. Quotes in a foreign currency become euros elsewhere (eurRate in yahoo.js).
import { getJson } from './net';
import { kvGet, kvSet } from './db';
import { miss, missed, renew } from './yahoo';
import { EURO, known } from '../currency.js';

const TTL = 3 * 3600e3;
const GAP = 10; // days: weekends and holidays are shorter. In a longer pause (the krona 2008 to 2018) there was no rate
const days = (from, to) => (Date.parse(to) - Date.parse(from)) / 864e5;

/** '2026-03-02' of '2026-03-02T…' or '02.03.2026 …'; null for anything else. */
export function iso(day) {
  const text = (typeof day === 'string' ? day : '').trim().replace(/^(\d\d)\.(\d\d)\.(\d{4})/, '$3-$2-$1').slice(0, 10);
  if (!/^\d{4}-\d\d-\d\d$/.test(text)) return null;
  const at = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(at.getTime()) && at.toISOString().slice(0, 10) === text ? text : null;
}

/** rows: [[day, units per euro], …], oldest first. */
export function table(ccy, rows) {
  /** {rate, day}: of that day or the last one before; null before the first rate and in a long pause. */
  const on = (when) => {
    const day = iso(when);
    if (!day) return null;
    if (ccy === EURO) return { rate: 1, day };
    let lo = 0, hi = rows.length; // the first row after the day
    while (lo < hi) { const mid = (lo + hi) >> 1; if (rows[mid][0] <= day) lo = mid + 1; else hi = mid; }
    if (!lo) return null;
    const [found, rate] = rows[lo - 1];
    return lo < rows.length && days(found, rows[lo][0]) > GAP && days(found, day) > GAP ? null : { rate, day: found };
  };
  /** on(), but null if the last rate is more than some holidays older than the day: for what is stored for good. */
  const near = (when) => { const found = on(when); return found && days(found.day, iso(when)) <= GAP ? found : null; };
  /** {rate, day}, null without any. Euro has no day. */
  const latest = () => (ccy === EURO ? { rate: 1, day: null } : rows.length ? { rate: rows.at(-1)[1], day: rows.at(-1)[0] } : null);
  /** Does every day from this one on have a rate? */
  const covers = (day) => {
    if (ccy === EURO) return true;
    const found = on(day), now = new Date().toISOString().slice(0, 10);
    if (!found) return false;
    const known = rows.map((r) => r[0]).filter((d) => d >= found.day && d <= now);
    return known.every((d, i) => !i || days(known[i - 1], d) <= GAP);
  };
  const times = (amount, found) => (amount == null ? null : ccy === EURO ? amount : found ? amount * found.rate : null);
  return { ccy, rows, on, near, latest, covers, convert: (amount, day) => times(amount, ccy === EURO ? null : on(day)), now: (amount) => times(amount, latest()) };
}

/** The rows of an answer of the ECB; what is no rate is left out, an unreadable answer has none. */
export function parse(data) {
  try {
    const found = Object.values(data.dataSets[0].series)[0].observations;
    const at = data.structure.dimensions.observation[0].values.map((d) => d.id);
    return Object.entries(found).map(([i, v]) => [at[Number(i)], v?.[0]])
      .filter(([d, r]) => typeof d === 'string' && iso(d) === d && typeof r === 'number' && Number.isFinite(r) && r > 0)
      .sort((a, b) => (a[0] < b[0] ? -1 : 1));
  } catch { return []; }
}

const mem = new Map(); // currency -> {time, rows}
const underWay = new Map();

/** The last stored day is asked for again, so a right answer is never empty. */
async function load(ccy, old) {
  const since = old.length ? `startPeriod=${old.at(-1)[0]}&` : ''; // i18n-ok
  const fresh = parse(await getJson(`https://data-api.ecb.europa.eu/service/data/EXR/D.${ccy}.EUR.SP00.A?${since}detail=dataonly&format=jsondata`));
  if (!fresh.length) throw new Error('no rates'); // i18n-ok
  const rows = Object.entries({ ...Object.fromEntries(old), ...Object.fromEntries(fresh) }).sort((a, b) => (a[0] < b[0] ? -1 : 1));
  const entry = { time: Date.now(), rows };
  mem.set(ccy, entry);
  await kvSet(`ecb:${ccy}`, entry).catch(() => {}); // a full storage: then only for this run
  return rows;
}
const loadOnce = (ccy, old) => {
  if (!underWay.has(ccy)) underWay.set(ccy, load(ccy, old).finally(() => underWay.delete(ccy)));
  return underWay.get(ccy);
};

/** The stored rates. With a `view` (yahoo.js) old ones come at once and are renewed in the background; only the first time somebody
 * waits for them. Offline the stored ones count, whatever their age. Euro asks nobody. */
export async function rates(ccy, view = null) {
  if (ccy === EURO) return table(EURO, []);
  if (!known(ccy)) throw new Error('currency');
  const key = `ecb:${ccy}`;
  const kept = mem.get(ccy) || await kvGet(key).catch(() => null);
  const have = Array.isArray(kept?.rows) ? kept : { time: 0, rows: [] };
  if (have.rows.length) mem.set(ccy, have);
  const age = Date.now() - have.time;
  if (have.rows.length && age >= 0 && age < TTL) return table(ccy, have.rows);
  if (view && (have.rows.length || await missed(key))) {
    renew(key, view, () => loadOnce(ccy, have.rows));
    return table(ccy, have.rows);
  }
  try {
    return table(ccy, await loadOnce(ccy, have.rows));
  } catch {
    if (view) await miss(key);
    return table(ccy, have.rows);
  }
}
