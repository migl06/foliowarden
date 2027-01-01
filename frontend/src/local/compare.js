// "What would other investments have made?": returns of the user's comparisons (see comparisons.js) over the same period as
// the depot, and the lines of the chart.
// All data is pulled live: Yahoo (ETFs, gold, bitcoin), ECB (euro yield curve), Eurostat (German house prices).
import { history, chart } from './yahoo';
import { getJson } from './net';
import { kvGet, kvSet } from './db';
import { rates } from './fx';
import { msg, t as text } from '../i18n';

const DAY = 864e5;
const addDays = (iso, n) => new Date(new Date(iso).getTime() + n * DAY).toISOString().slice(0, 10);
const daysBetween = (a, b) => (new Date(b) - new Date(a)) / DAY;

/** Last row on or before `date` (rows sorted ascending); falls back to the first row. */
function rowAt(rows, date) {
  let lo = 0, hi = rows.length - 1, best = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (rows[mid].date <= date) { best = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return rows[best];
}

async function cached(key, ttlMs, fn) {
  const stored = await kvGet(key).catch(() => null);
  if (stored && Date.now() - stored.time < ttlMs) return stored.data;
  try {
    const data = await fn();
    await kvSet(key, { time: Date.now(), data }).catch(() => {});
    return data;
  } catch (e) {
    if (stored) return stored.data; // stale beats nothing (e.g. offline)
    throw e;
  }
}

/** Daily rows of a price; in another currency they are divided by its rate per euro (an index stays in its own unit). */
async function priceRows({ symbol, ccy }, view) {
  const rows = (await history(symbol, 12, view)).rows;
  if (!ccy || ccy.toUpperCase() === 'EUR' || symbol.startsWith('^') || !rows?.length) return rows;
  const fx = (await history(`EUR${ccy.toUpperCase()}=X`, 12, view)).rows;
  return rows.map((r) => ({ ...r, close: r.close / rowAt(fx, r.date).close }));
}

/** `fx`: the rates of the currency the depot is shown in (fx.js), null for euro. */
async function yahooReturn(source, from, to, view, fx) {
  const own = fx && source.ccy?.toUpperCase() === fx.ccy; // quoted in it already
  let rows = await priceRows(own ? { ...source, ccy: null } : source, view);
  if (fx && !own && !source.symbol.startsWith('^')) rows = rows?.map((r) => ({ ...r, close: fx.convert(r.close, r.date) })).filter((r) => r.close != null);
  if (!rows?.length) throw new Error('no prices');
  const a = rowAt(rows, from), b = rowAt(rows, to);
  if (!(a.close > 0) || !(b.close > 0)) throw new Error('no prices');
  // the instrument may be younger than the period: then the return only covers what exists
  const partial = rows[0].date > from ? rows[0].date : null;
  return { ret: (b.close / a.close - 1) * 100, partialFrom: partial };
}

/** Euro-area 1-year government yield (ECB yield curve) on the start date, earned over the period. */
async function ecbReturn(kind, from, to) {
  const url = `https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.${kind}`
    + `?startPeriod=${addDays(from, -10)}&endPeriod=${from}&format=jsondata`;
  const y = await cached(`cmp:ecb:${kind}:${from}`, 7 * 24 * 3600e3, async () => {
    const d = await getJson(url);
    const series = Object.values(d.dataSets?.[0]?.series || {})[0];
    const obs = series?.observations || {};
    const keys = Object.keys(obs).map(Number).sort((p, q) => p - q);
    if (!keys.length) throw new Error('no data');
    return obs[keys[keys.length - 1]][0];
  });
  const days = Math.max(0, daysBetween(from, to));
  return { ret: (Math.pow(1 + y / 100, days / 365) - 1) * 100, yieldPct: y };
}

/** German house price index (Eurostat, quarterly): interpolated linearly between quarter midpoints. */
async function hpiSeries(geo) {
  return cached(`cmp:hpi:${geo}`, 24 * 3600e3, async () => {
    const d = await getJson(`https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hpi_q?format=JSON&lang=en&geo=${geo}&purchase=TOTAL&unit=I15_Q&sinceTimePeriod=2015-Q1`);
    const idx = d.dimension?.time?.category?.index || {};
    const pts = Object.entries(idx).map(([q, i]) => {
      const [y, n] = q.split('-Q').map(Number);
      const mid = new Date(Date.UTC(y, (n - 1) * 3 + 1, 15)).toISOString().slice(0, 10); // middle of the quarter
      return { date: mid, close: d.value?.[i], quarter: q };
    }).filter((p) => p.close > 0).sort((p, q) => p.date.localeCompare(q.date));
    if (!pts.length) throw new Error('no data');
    return pts;
  });
}

/** Consumer prices of a country (HICP, monthly index, 2025 = 100; the series with 2015 = 100 ended in December 2025): inflation between the months of `from` and `to`. */
async function hicpReturn(geo, from, to) {
  const pts = await cached(`cmp:hicp25:${geo}`, 24 * 3600e3, async () => {
    const d = await getJson(`https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&lang=en&geo=${geo}&coicop18=TOTAL&unit=I25&sinceTimePeriod=2015-01`);
    const idx = d.dimension?.time?.category?.index || {};
    const out = Object.entries(idx).map(([m, i]) => ({ month: m, close: d.value?.[i] })).filter((p) => p.close > 0).sort((p, q) => p.month.localeCompare(q.month));
    if (!out.length) throw new Error('no data');
    return out;
  });
  const at = (date) => { const m = date.slice(0, 7); let best = pts[0]; for (const p of pts) if (p.month <= m) best = p; return best; };
  return { ret: (at(to).close / at(from).close - 1) * 100, asOf: at('9999-12').month.replace('-', '/') };
}

/** The ECB's deposit facility rate, changes only. */
const depositChanges = () => cached('cmp:dfr', 24 * 3600e3, async () => {
  const d = await getJson('https://data-api.ecb.europa.eu/service/data/FM/B.U2.EUR.4F.KR.DFR.LEV?startPeriod=2012-01-01&format=jsondata');
  const series = Object.values(d.dataSets?.[0]?.series || {})[0];
  const times = d.structure?.dimensions?.observation?.[0]?.values || [];
  const out = Object.entries(series?.observations || {}).map(([k, v]) => ({ date: times[Number(k)]?.id, rate: v[0] })).filter((c) => c.date && c.rate != null).sort((a, b) => a.date.localeCompare(b.date));
  if (!out.length) throw new Error('no data');
  return out;
});

const rateAt = (changes, date) => { let r = changes[0].rate; for (const c of changes) if (c.date <= date) r = c.rate; return r; };

/** Tagesgeld: the deposit rate compounded daily over the period. */
async function depositReturn(from, to) {
  const changes = await depositChanges();
  let factor = 1, cur = from;
  for (const c of changes) {
    if (c.date <= from || c.date >= to) continue;
    factor *= Math.pow(1 + Math.max(0, rateAt(changes, cur)) / 100, daysBetween(cur, c.date) / 365);
    cur = c.date;
  }
  factor *= Math.pow(1 + Math.max(0, rateAt(changes, cur)) / 100, daysBetween(cur, to) / 365);
  return { ret: (factor - 1) * 100, rateNow: rateAt(changes, to) };
}

/** A fixed interest rate, compounded daily. */
export const rateReturn = (rate, from, to) => (Math.pow(1 + rate / 100, Math.max(0, daysBetween(from, to)) / 365) - 1) * 100;

/** { points: [{date, close}] } of a comparison for the chart: prices as they are, interest as a value growing from 100. */
export async function linePoints(source, since = '2015-01-01', view = null) {
  if (source.type === 'price') return { points: (await priceRows(source, view)).map((r) => ({ date: r.date, close: r.close })) };
  const changes = source.type === 'ecb_deposit' ? await depositChanges() : null;
  const points = [];
  let value = 100;
  for (let date = since, today = new Date().toISOString().slice(0, 10); date <= today; date = addDays(date, 1)) {
    points.push({ date, close: value });
    value *= Math.pow(1 + (changes ? Math.max(0, rateAt(changes, date)) : source.rate) / 100, 1 / 365);
  }
  return { points };
}

const interp = (pts, date) => {
  if (date <= pts[0].date) return pts[0].close;
  const last = pts[pts.length - 1];
  if (date >= last.date) return last.close; // newest published quarter, nothing newer exists yet
  for (let i = 1; i < pts.length; i++) {
    if (date <= pts[i].date) {
      const p = pts[i - 1], q = pts[i];
      const t = daysBetween(p.date, date) / daysBetween(p.date, q.date);
      return p.close + (q.close - p.close) * t;
    }
  }
  return last.close;
};

async function hpiReturn(geo, from, to) {
  const pts = await hpiSeries(geo);
  const last = pts[pts.length - 1];
  return { ret: (interp(pts, to) / interp(pts, from) - 1) * 100, asOf: last.quarter.replace('-', ' ') };
}

// Yahoo's range and interval of the short periods, and what of the answer the PC shows (history.py, INTRADAY_BM)
const INTRADAY_LINE = { '1D': ['5d', '5m'], '1W': ['1mo', '15m'], '1M': ['1mo', '60m'] };
const stamp = (sec) => { const d = new Date(sec * 1000); return new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16); };
const cents = (v) => Math.round(v * 100) / 100;

/** The line of a price comparison in the value chart, like get_benchmark_history of the PC: not adjusted for dividends, in euros
 * unless it is an index. `range` 1D, 1W or 1M: intraday prices in local time. */
export async function benchmarkLine({ symbol, ccy }, range, view = null, now = Date.now()) {
  const intraday = INTRADAY_LINE[String(range || '').toUpperCase()];
  let points;
  if (intraday) {
    let { rows } = await chart(symbol, ...intraday);
    if (range.toUpperCase() === '1D') {
      const days = [...new Set(rows.map((r) => r.date))].slice(-2);
      rows = rows.filter((r) => days.includes(r.date));
    } else if (range.toUpperCase() === '1W') rows = rows.filter((r) => r.t * 1000 >= now - 7 * DAY);
    points = rows.map((r) => ({ date: stamp(r.t), close: cents(r.rawClose) }));
  } else {
    points = (await history(symbol, 12, view)).rows.filter((r) => r.date >= '2015-01-01').map((r) => ({ date: r.date, close: cents(r.rawClose ?? r.close) }));
  }
  const code = symbol.startsWith('^') ? '' : (ccy || '').toUpperCase();
  if (!points.length || !code || code === 'EUR') return { points };
  const rates = (await history(`EUR${code}=X`, 12, view)).rows.map((r) => ({ date: r.date, close: r.rawClose ?? r.close })).filter((r) => r.close > 0);
  if (!rates.length) throw new Error(text('err.no_prices'));
  return { points: points.map((p) => ({ date: p.date, close: Math.round((p.close / rowAt(rates, p.date.slice(0, 10)).close) * 1e4) / 1e4 })) };
}

/**
 * Returns [{...comparison, sub, ret (%), error?, note? (a msg)}] for the period from..to (ISO dates).
 * Every one loads independently, so one failing source never blanks the whole list.
 * `ccy`: the currency of the depot, nothing for euro. Prices follow it, each at the rate of its day. Interest, bonds, inflation and
 * house prices are those of the euro area in every currency; `euro` marks them.
 */
export async function compareReturns(from, to, items, view = null, ccy = null) {
  const f = from.slice(0, 10), t = to.slice(0, 10);
  const fx = ccy ? await rates(ccy, view) : null;
  return Promise.all(items.map(async (item) => {
    const s = item.source, a = { ...item, label: item.name, sub: item.hint };
    try {
      let r;
      if (s.type === 'price') r = await yahooReturn(s, f, t, view, fx);
      else if (s.type === 'rate') r = { ret: rateReturn(s.rate, f, t), fixed: s.rate };
      else if (s.type === 'hicp') r = await hicpReturn(s.geo, f, t);
      else if (s.type === 'ecb_deposit') r = await depositReturn(f, t);
      else if (s.type === 'ecb_yield') r = await ecbReturn(s.series, f, t);
      else r = await hpiReturn(s.geo, f, t);
      let note = null;
      if (r.partialFrom) note = msg('cmp.data_from', { from: { date: r.partialFrom } });
      else if (r.yieldPct != null) note = msg('cmp.note_yield', { rate: { pct: r.yieldPct } });
      else if (r.rateNow != null) note = msg('cmp.note_rate', { rate: { pct: r.rateNow } });
      else if (r.fixed != null) note = msg('cmp.note_fixed', { rate: { pct: r.fixed } });
      else if (r.asOf) note = msg('cmp.note_as_of', { when: r.asOf });
      return { ...a, ret: r.ret, note, ...(fx && s.type !== 'price' ? { euro: true } : {}) };
    } catch (e) {
      return { ...a, ret: null, error: e?.message || 'not available' };
    }
  }));
}
