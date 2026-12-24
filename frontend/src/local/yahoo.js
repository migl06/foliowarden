// Yahoo Finance access (charts, quotes, fundamentals, search, FX) with memory + IndexedDB caching.
import { getJson, getText } from './net';
import { t } from '../i18n.js';
import { kvGet, kvSet, kvUpdate } from './db';

const Q = 'https://query1.finance.yahoo.com';
const mem = new Map(); // key -> {time, data}

const memo = async (key, ttlMs, fn) => {
  const hit = mem.get(key);
  if (hit && Date.now() - hit.time < ttlMs) return hit.data;
  const data = await fn();
  mem.set(key, { time: Date.now(), data });
  return data;
};

const isoDay = (ts, offset = 0) => new Date((ts + offset) * 1000).toISOString().slice(0, 10);

function parseChart(d) {
  const r = d?.chart?.result?.[0];
  if (!r) throw new Error(d?.chart?.error?.description || t('err.no_prices'));
  const ts = r.timestamp || [];
  const q = r.indicators?.quote?.[0] || {};
  const adj = r.indicators?.adjclose?.[0]?.adjclose;
  const off = r.meta?.gmtoffset || 0;
  const rows = [];
  for (let i = 0; i < ts.length; i++) {
    const c = q.close?.[i];
    if (c == null || !(c > 0)) continue;
    const a = adj?.[i] ?? c;
    const f = a / c; // split/dividend adjustment factor
    rows.push({
      t: ts[i], date: isoDay(ts[i], off),
      open: (q.open?.[i] ?? c) * f, high: (q.high?.[i] ?? c) * f, low: (q.low?.[i] ?? c) * f,
      close: a, rawClose: c, volume: q.volume?.[i] || 0,
    });
  }
  const dividends = Object.values(r.events?.dividends || {}).map((x) => ({ date: isoDay(x.date, off), amount: x.amount })).sort((a, b) => a.date.localeCompare(b.date));
  const splits = Object.values(r.events?.splits || {}).filter((x) => x.numerator > 0 && x.denominator > 0)
    .map((x) => ({ date: isoDay(x.date, off), ratio: x.numerator / x.denominator }));
  return { meta: r.meta || {}, rows, dividends, splits };
}

export function chart(symbol, range = '2y', interval = '1d') {
  return memo(`chart:${symbol}:${range}:${interval}`, interval === '1d' ? 10 * 60e3 : 2 * 60e3, async () =>
    parseChart(await getJson(`${Q}/v8/finance/chart/${encodeURIComponent(symbol)}?range=${range}&interval=${interval}&events=div%2Csplits&includeAdjustedClose=true`)));
}

/** Daily history up to 10y, persisted on the device (refreshed after maxAgeHours). */
export async function history(symbol, maxAgeHours = 12) {
  const key = `hist:${symbol}`;
  const hit = mem.get(key);
  if (hit && Date.now() - hit.time < maxAgeHours * 3600e3) return hit.data;
  const stored = await kvGet(key);
  if (stored && Date.now() - stored.time < maxAgeHours * 3600e3) {
    mem.set(key, stored);
    return stored.data;
  }
  try {
    const c = await chart(symbol, '10y', '1d');
    const data = { rows: c.rows.map(({ t, ...r }) => r), currency: c.meta.currency, dividends: c.dividends, splits: c.splits, name: c.meta.longName || c.meta.shortName };
    const entry = { time: Date.now(), data };
    mem.set(key, entry);
    await kvSet(key, entry);
    return data;
  } catch (e) {
    if (stored) return stored.data; // stale beats nothing
    throw e;
  }
}

/** Live quote in the instrument's currency (price, previous close, meta). */
export function quote(symbol) {
  return memo(`quote:${symbol}`, 30e3, async () => {
    const c = parseChart(await getJson(`${Q}/v8/finance/chart/${encodeURIComponent(symbol)}?range=1d&interval=15m`));
    const m = c.meta;
    return {
      symbol: m.symbol || symbol, price: m.regularMarketPrice, previousClose: m.chartPreviousClose ?? m.previousClose,
      currency: m.currency || 'EUR', name: m.longName || m.shortName, type: m.instrumentType,
      high52: m.fiftyTwoWeekHigh, low52: m.fiftyTwoWeekLow, exchange: m.fullExchangeName || m.exchangeName,
    };
  });
}

/** Multiply a price in `currency` by this to get EUR. */
export async function eurRate(currency = 'EUR') {
  const cur = (currency || 'EUR').trim();
  if (cur.toUpperCase() === 'EUR') return 1;
  if (cur === 'GBp' || cur === 'GBX') return (await eurRate('GBP')) / 100;
  if (cur === 'ILA') return (await eurRate('ILS')) / 100;
  return memo(`fx:${cur}`, 5 * 60e3, async () => {
    try {
      const q = await quote(`EUR${cur.toUpperCase()}=X`);
      if (q.price > 0) {
        await kvUpdate('fx_last', {}, (m) => ({ ...m, [cur]: 1 / q.price }));
        return 1 / q.price;
      }
    } catch { /* fall through */ }
    // the last rate that worked is far closer than a fixed number
    const last = (await kvGet('fx_last', {}))?.[cur];
    return last || ({ USD: 0.92, GBP: 1.17, CHF: 1.05 }[cur.toUpperCase()] ?? 1);
  });
}

export function search(q, count = 10) {
  return memo(`search:${q.toLowerCase()}:${count}`, 10 * 60e3, async () => {
    const d = await getJson(`${Q}/v1/finance/search?q=${encodeURIComponent(q)}&quotesCount=${count}&newsCount=0&enableFuzzyQuery=false`);
    return d.quotes || [];
  });
}

let crumb = null;
async function getCrumb(force = false) {
  if (crumb && !force) return crumb;
  await getText('https://fc.yahoo.com/').catch(() => {});
  const r = await getText(`${Q}/v1/test/getcrumb`);
  const c = (r.body || '').trim();
  if (r.status !== 200 || !c || c.length > 40 || c.includes('<')) throw new Error(t('err.yahoo_login'));
  crumb = c;
  return crumb;
}

const SUMMARY_MODULES = 'price,summaryDetail,assetProfile,financialData,recommendationTrend,upgradeDowngradeHistory,calendarEvents,defaultKeyStatistics,fundProfile';

/** Fundamentals & analyst data (cached 6h on the device). */
export async function summary(symbol) {
  const key = `fund:${symbol}`;
  return memo(key, 6 * 3600e3, async () => {
    const stored = await kvGet(key);
    if (stored && Date.now() - stored.time < 6 * 3600e3) return stored.data;
    let lastErr;
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const c = await getCrumb(attempt > 0);
        const r = await getText(`${Q}/v10/finance/quoteSummary/${encodeURIComponent(symbol)}?modules=${SUMMARY_MODULES}&crumb=${encodeURIComponent(c)}`);
        if (r.status === 401 || r.status === 403 || /invalid crumb/i.test(r.body)) { lastErr = new Error('crumb'); continue; }
        const d = JSON.parse(r.body);
        const res = d?.quoteSummary?.result?.[0];
        if (!res) { lastErr = new Error(d?.quoteSummary?.error?.description || t('err.no_data')); break; }
        await kvSet(key, { time: Date.now(), data: res });
        return res;
      } catch (e) { lastErr = e; }
    }
    if (stored) return stored.data;
    throw lastErr || new Error(t('err.no_fundamentals'));
  });
}

export const raw = (v) => (v && typeof v === 'object' && 'raw' in v ? v.raw : v ?? null);
