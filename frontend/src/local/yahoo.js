// Yahoo Finance access (charts, quotes, fundamentals, search, FX) with memory + IndexedDB caching.
import { getJson, getText } from './net';
import { t } from '../i18n.js';
import { kvGet, kvSet, kvUpdate } from './db';

const Q = 'https://query1.finance.yahoo.com';
const mem = new Map(); // key -> {time, data}

const underWay = new Map(); // key -> promise: whoever asks for the same meanwhile gets the same answer
const memo = async (key, ttlMs, fn) => {
  const hit = mem.get(key);
  if (hit && Date.now() - hit.time < ttlMs) return hit.data;
  if (!underWay.has(key)) {
    underWay.set(key, (async () => {
      try {
        const data = await fn();
        mem.set(key, { time: Date.now(), data });
        return data;
      } finally { underWay.delete(key); }
    })());
  }
  return underWay.get(key);
};

/* What the depot's own pages show (api.js hands them a `view`) may rest on the last known data, whatever its age: it comes at once and
 * is renewed in the background, one request per key. view.refreshing: newer data is on its way; view.old: something was outdated.
 * Without a view (banner, advisor, simulation) everything is fetched as ever. */
export const newView = () => ({ refreshing: false, old: false });
/** What make(view) returns, marked `refreshing` while newer data is on its way (cache.js then asks again). */
export async function viewed(make) {
  const view = newView();
  const out = await make(view);
  if (view.refreshing) out.refreshing = true;
  return out;
}
const RETRY = 240e3; // a failed request is not repeated before
const renewing = new Set(), failed = new Map();
export function renew(key, view, fetch) {
  view.old = true;
  if (!renewing.has(key) && Date.now() - (failed.get(key) || 0) > RETRY) {
    renewing.add(key);
    fetch().then(() => failed.delete(key), () => failed.set(key, Date.now())).finally(() => renewing.delete(key));
  }
  if (renewing.has(key)) view.refreshing = true;
}
// what was asked for once without an answer, so that no page waits for it again
export const missed = async (key) => key in (await kvGet('market_misses', {}));
export const miss = (key) => kvUpdate('market_misses', {}, (m) => ({ ...m, [key]: Date.now() }));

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

/* A split rewrites a share's past prices. Every chart answer names the splits of its range, so noticing one takes no request: stored
 * daily rows without it are stale at once, and again an hour later while Yahoo's daily rows do not list it yet. */
const NEW_SPLIT = 45 * 864e5, AGAIN = 3600e3; // an older one is not looked for: it may lie before the stored rows
async function noteSplits(symbol, splits) {
  const recent = splits.filter((s) => Date.now() - Date.parse(s.date) < NEW_SPLIT);
  if (!recent.length) return;
  const key = `hist:${symbol}`, stored = await kvGet(key);
  if (!stored?.data || stored.stale) return;
  const missing = recent.map((s) => s.date).filter((d) => !stored.data.splits?.some((s) => s.date === d));
  if (!missing.length || (Date.now() - stored.time < AGAIN && missing.every((d) => stored.asked?.includes(d)))) return;
  await kvSet(key, { ...stored, stale: missing });
  mem.delete(key);
  for (const k of [...mem.keys()]) if (k.startsWith(`chart:${symbol}:`)) mem.delete(k); // also bars asked for just before
  await kvUpdate('split_seen', {}, (m) => ({ ...m, [symbol]: Date.now() }));
}

/** When a split last made stored daily rows stale, of one symbol or of any: what was made from them before is outdated. */
export async function splitSeen(symbol) {
  const seen = await kvGet('split_seen', {});
  return symbol ? seen[symbol] || 0 : Math.max(0, ...Object.values(seen));
}

const parseAndNote = async (symbol, answer) => {
  const c = parseChart(answer);
  await noteSplits(symbol, c.splits).catch(() => {}); // the prices count even if this cannot be kept
  return c;
};

export function chart(symbol, range = '2y', interval = '1d') {
  return memo(`chart:${symbol}:${range}:${interval}`, interval === '1d' ? 10 * 60e3 : 2 * 60e3, async () =>
    parseAndNote(symbol, await getJson(`${Q}/v8/finance/chart/${encodeURIComponent(symbol)}?range=${range}&interval=${interval}&events=div%2Csplits&includeAdjustedClose=true`)));
}

async function loadHistory(symbol, key, stored) {
  const c = await chart(symbol, '10y', '1d');
  const old = stored?.data?.rows || [];
  // an empty answer or one with holes does not replace a whole series, unless that one has long ended
  if (c.rows.length < 0.9 * old.length && !(c.rows.length && Date.parse(c.rows.at(-1).date) - Date.parse(old.at(-1).date) > 7 * 864e5)) throw new Error(t('err.no_prices'));
  const data = { rows: c.rows.map(({ t, ...r }) => r), currency: c.meta.currency, dividends: c.dividends, splits: c.splits, name: c.meta.longName || c.meta.shortName };
  const asked = (await kvGet(key))?.stale; // the splits this was fetched for
  const entry = { time: Date.now(), data, ...(asked && { asked }) };
  mem.set(key, entry);
  await kvSet(key, entry);
  return data;
}

/** Daily history up to 10y, persisted on the device (refreshed after maxAgeHours). `tally` counts the requests that were answered and failed. */
export async function history(symbol, maxAgeHours = 12, view = null, tally = null) {
  const key = `hist:${symbol}`;
  const hit = mem.get(key);
  if (hit && Date.now() - hit.time < maxAgeHours * 3600e3) return hit.data;
  const stored = await kvGet(key);
  const split = !!stored?.stale; // a split changed these prices: waited for, also by a display
  if (!split && stored && Date.now() - stored.time < maxAgeHours * 3600e3) {
    mem.set(key, stored);
    return stored.data;
  }
  if (split && Date.now() - (failed.get(key) || 0) < RETRY) return stored.data;
  if (!split && view && (stored || await missed(key))) {
    renew(key, view, () => loadHistory(symbol, key, stored));
    if (stored) return stored.data;
    throw new Error(t('err.no_prices'));
  }
  try {
    const data = await loadHistory(symbol, key, stored);
    if (tally) tally.got++;
    return data;
  } catch (e) {
    if (tally && stored) tally.failed++;
    if (split) failed.set(key, Date.now());
    if (stored) return stored.data; // stale beats nothing
    if (view) await miss(key);
    throw e;
  }
}

/** Live quote in the instrument's currency (price, previous close, meta). */
export function quote(symbol) {
  return memo(`quote:${symbol}`, 30e3, async () => {
    const c = await parseAndNote(symbol, await getJson(`${Q}/v8/finance/chart/${encodeURIComponent(symbol)}?range=1d&interval=15m&events=splits`, { first: true }));
    const m = c.meta;
    return {
      symbol: m.symbol || symbol, price: m.regularMarketPrice, previousClose: m.chartPreviousClose ?? m.previousClose,
      currency: m.currency || 'EUR', name: m.longName || m.shortName, type: m.instrumentType,
      high52: m.fiftyTwoWeekHigh, low52: m.fiftyTwoWeekLow, exchange: m.fullExchangeName || m.exchangeName,
    };
  });
}

/** Multiply a price in `currency` by this to get EUR. */
export async function eurRate(currency = 'EUR', view = null) {
  const cur = (currency || 'EUR').trim();
  if (cur.toUpperCase() === 'EUR') return 1;
  if (cur === 'GBp' || cur === 'GBX') return (await eurRate('GBP', view)) / 100;
  if (cur === 'ILA') return (await eurRate('ILS', view)) / 100;
  if (view) {
    const hit = mem.get(`fx:${cur}`);
    if (hit && Date.now() - hit.time < 3600e3) return hit.data;
    const last = (await kvGet('fx_last', {}))?.[cur];
    if (last) { renew(`fx:${cur}`, view, () => eurRate(cur)); return last; }
  }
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

/** One of Yahoo's ready-made lists, e.g. 'most_actives'. */
export function screener(id) {
  return memo(`screen:${id}`, 2 * 60e3, async () => {
    let answer;
    for (let attempt = 0; attempt < 2; attempt++) {
      const c = await getCrumb(attempt > 0);
      answer = await getText(`${Q}/v1/finance/screener/predefined/saved?scrIds=${id}&count=25&formatted=false&crumb=${encodeURIComponent(c)}`); // i18n-ok
      if (answer.status !== 401 && answer.status !== 403) break;
    }
    const quotes = JSON.parse(answer.body)?.finance?.result?.[0]?.quotes;
    if (!quotes) throw new Error(t('err.no_data'));
    return quotes;
  });
}

const SUMMARY_MODULES = 'price,summaryDetail,assetProfile,financialData,recommendationTrend,upgradeDowngradeHistory,calendarEvents,defaultKeyStatistics,fundProfile';

async function loadSummary(symbol, key) {
  let lastErr;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const c = await getCrumb(attempt > 0);
      const r = await getText(`${Q}/v10/finance/quoteSummary/${encodeURIComponent(symbol)}?modules=${SUMMARY_MODULES}&crumb=${encodeURIComponent(c)}`);
      if (r.status === 401 || r.status === 403 || /invalid crumb/i.test(r.body)) { lastErr = new Error('crumb'); continue; }
      const d = JSON.parse(r.body);
      const res = d?.quoteSummary?.result?.[0];
      if (!res) { lastErr = new Error(d?.quoteSummary?.error?.description || t('err.no_data')); break; }
      const entry = { time: Date.now(), data: res };
      mem.set(key, entry);
      await kvSet(key, entry);
      return res;
    } catch (e) { lastErr = e; }
  }
  throw lastErr || new Error(t('err.no_fundamentals'));
}

/** Fundamentals & analyst data (cached 6h on the device). */
export async function summary(symbol, view = null) {
  const key = `fund:${symbol}`, ttl = 6 * 3600e3;
  if (view && !(Date.now() - mem.get(key)?.time < ttl)) {
    const stored = await kvGet(key);
    const fresh = stored && Date.now() - stored.time < ttl;
    if (!fresh && (stored || await missed(key))) renew(key, view, () => loadSummary(symbol, key));
    if (stored) return stored.data;
    if (await missed(key)) throw new Error(t('err.no_fundamentals'));
  }
  return memo(key, ttl, async () => {
    const stored = await kvGet(key);
    if (stored && Date.now() - stored.time < ttl) return stored.data;
    try {
      return await loadSummary(symbol, key);
    } catch (e) {
      if (stored) return stored.data;
      if (view) await miss(key);
      throw e;
    }
  });
}

export const raw = (v) => (v && typeof v === 'object' && 'raw' in v ? v.raw : v ?? null);
