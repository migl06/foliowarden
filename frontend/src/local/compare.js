// "What would other investments have made?": returns of alternatives over the same period as the depot.
// All data is pulled live: Yahoo (ETFs, gold, bitcoin), ECB (euro yield curve), Eurostat (German house prices).
import { history } from './yahoo';
import { getJson } from './net';
import { kvGet, kvSet } from './db';

export const GROUPS = { stocks: 'Aktien & Fonds', safe: 'Sichere Anlagen & Inflation', real: 'Sachwerte' };

// Yahoo series use the adjusted close, so dividends/distributions are counted (total return).
export const ASSETS = [
  { id: 'inflation', label: 'Inflation Deutschland', sub: 'Kaufkraftverlust: so viel hättest du nur halten müssen (Eurostat, monatlich)', group: 'safe', hicp: 'DE' },
  { id: 'deposit', label: 'Tagesgeld', sub: 'Zinsen auf Höhe des EZB-Einlagenzinses, laufend verzinst', group: 'safe', depo: true },
  { id: 'bund1y', label: 'Staatsanleihe 1 Jahr', sub: 'Euro-Staatsanleihen, Rendite zum Start gesichert (EZB)', group: 'safe', ecb: 'SR_1Y' },
  { id: 'bund10y', label: 'Staatsanleihe 10 Jahre', sub: 'Euro-Staatsanleihen, Rendite zum Start gesichert (EZB)', group: 'safe', ecb: 'SR_10Y' },
  { id: 'bonds', label: 'Staatsanleihen-Fonds', sub: 'iShares Core € Govt Bond (ETF)', group: 'safe', yahoo: 'EUNH.DE' },
  { id: 'msci_world', label: 'MSCI World', sub: 'Industrieländer weltweit (ETF)', group: 'stocks', yahoo: 'EUNL.DE' },
  { id: 'ftse_all', label: 'FTSE All-World', sub: 'Industrie- und Schwellenländer (Vanguard-ETF)', group: 'stocks', yahoo: 'VWCE.DE' },
  { id: 'sp500', label: 'S&P 500', sub: 'Die 500 größten US-Firmen (ETF)', group: 'stocks', yahoo: 'SXR8.DE' },
  { id: 'stoxx50', label: 'Euro Stoxx 50', sub: 'Die 50 größten Firmen der Eurozone (ETF)', group: 'stocks', yahoo: 'EXW1.DE' },
  { id: 'dax', label: 'DAX', sub: 'Deutsche Großkonzerne (ETF)', group: 'stocks', yahoo: 'EXS1.DE' },
  { id: 'gold', label: 'Gold', sub: 'Goldpreis in Euro (ETC)', group: 'real', yahoo: 'EWG2.SG' },
  { id: 'silver', label: 'Silber', sub: 'Silberpreis, in Euro umgerechnet (ETC)', group: 'real', yahoo: 'ISLN.L', usd: true },
  { id: 'house_de', label: 'Immobilien Deutschland', sub: 'Wohnimmobilien-Preisindex (Eurostat, quartalsweise), ohne Mieteinnahmen', group: 'real', hpi: 'DE' },
  { id: 'reit', label: 'Immobilien-Aktien', sub: 'Börsennotierte Immobilienfirmen weltweit (ETF)', group: 'real', yahoo: 'IQQ6.DE' },
  { id: 'btc', label: 'Bitcoin', sub: 'Kryptowährung in Euro', group: 'real', yahoo: 'BTC-EUR' },
];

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

async function yahooReturn(symbol, from, to, usd = false) {
  const h = await history(symbol);
  let rows = h.rows;
  if (usd) { // priced in USD: divide by USD per EUR to get the euro price
    const fx = (await history('EURUSD=X')).rows;
    rows = rows.map((r) => ({ ...r, close: r.close / rowAt(fx, r.date).close }));
  }
  if (!rows?.length) throw new Error('keine Kursdaten');
  const a = rowAt(rows, from), b = rowAt(rows, to);
  if (!(a.close > 0) || !(b.close > 0)) throw new Error('keine Kursdaten');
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
    if (!keys.length) throw new Error('keine Daten');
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
    if (!pts.length) throw new Error('keine Daten');
    return pts;
  });
}

/** Consumer prices Germany (HICP, monthly index): inflation between the months of `from` and `to`. */
async function hicpReturn(geo, from, to) {
  const pts = await cached(`cmp:hicp:${geo}`, 24 * 3600e3, async () => {
    const d = await getJson(`https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_midx?format=JSON&lang=en&geo=${geo}&coicop=CP00&unit=I15&sinceTimePeriod=2015-01`);
    const idx = d.dimension?.time?.category?.index || {};
    const out = Object.entries(idx).map(([m, i]) => ({ month: m, close: d.value?.[i] })).filter((p) => p.close > 0).sort((p, q) => p.month.localeCompare(q.month));
    if (!out.length) throw new Error('keine Daten');
    return out;
  });
  const at = (date) => { const m = date.slice(0, 7); let best = pts[0]; for (const p of pts) if (p.month <= m) best = p; return best; };
  return { ret: (at(to).close / at(from).close - 1) * 100, asOf: at('9999-12').month.replace('-', '/') };
}

/** Tagesgeld: ECB deposit facility rate (changes only), compounded daily over the period. */
async function depositReturn(from, to) {
  const changes = await cached('cmp:dfr', 24 * 3600e3, async () => {
    const d = await getJson('https://data-api.ecb.europa.eu/service/data/FM/B.U2.EUR.4F.KR.DFR.LEV?startPeriod=2012-01-01&format=jsondata');
    const series = Object.values(d.dataSets?.[0]?.series || {})[0];
    const times = d.structure?.dimensions?.observation?.[0]?.values || [];
    const out = Object.entries(series?.observations || {}).map(([k, v]) => ({ date: times[Number(k)]?.id, rate: v[0] })).filter((c) => c.date && c.rate != null).sort((a, b) => a.date.localeCompare(b.date));
    if (!out.length) throw new Error('keine Daten');
    return out;
  });
  let factor = 1, cur = from;
  const rateAt = (date) => { let r = changes[0].rate; for (const c of changes) if (c.date <= date) r = c.rate; return r; };
  for (const c of changes) {
    if (c.date <= from || c.date >= to) continue;
    factor *= Math.pow(1 + Math.max(0, rateAt(cur)) / 100, daysBetween(cur, c.date) / 365);
    cur = c.date;
  }
  factor *= Math.pow(1 + Math.max(0, rateAt(cur)) / 100, daysBetween(cur, to) / 365);
  return { ret: (factor - 1) * 100, rateNow: rateAt(to) };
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

/**
 * Returns [{...asset, ret (%), error?, note?}] for the period from..to (ISO dates).
 * Every asset loads independently, so one failing source never blanks the whole list.
 */
export async function compareReturns(from, to) {
  const f = from.slice(0, 10), t = to.slice(0, 10);
  return Promise.all(ASSETS.map(async (a) => {
    try {
      let r;
      if (a.yahoo) r = await yahooReturn(a.yahoo, f, t, a.usd);
      else if (a.hicp) r = await hicpReturn(a.hicp, f, t);
      else if (a.depo) r = await depositReturn(f, t);
      else if (a.ecb) r = await ecbReturn(a.ecb, f, t);
      else r = await hpiReturn(a.hpi, f, t);
      let note = null;
      if (r.partialFrom) note = `Daten erst ab ${r.partialFrom.split('-').reverse().join('.')}`;
      else if (r.yieldPct != null) note = `${r.yieldPct.toFixed(2).replace('.', ',')} % p. a. zum Start`;
      else if (r.rateNow != null) note = `Zins aktuell ${r.rateNow.toFixed(2).replace('.', ',')} %`;
      else if (r.asOf) note = `Stand ${r.asOf}`;
      return { ...a, ret: r.ret, note };
    } catch (e) {
      return { ...a, ret: null, error: e?.message || 'nicht verfügbar' };
    }
  }));
}
