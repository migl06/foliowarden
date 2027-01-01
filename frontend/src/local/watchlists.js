// Watchlists (port of backend/watchlists.py - keep both in sync).
// kv 'watchlists' = { lists: [{ id, name, private, created_at, updated_at, items: [{ symbol, name, note, target_price, target_typed, added_at, updated_at, added_price, added_by }] }],
//                     removed: { 'list:<id>': ts, 'item:<id>|<SYMBOL>': ts } }
// A target is in euro. Typed in another currency it has target_typed beside it (typed() in converted.js), and that one counts.
// Two-way sync with the PC: merge() = union, newer edit wins, explicit deletions (tombstones) win.
import { kvGet, kvUpdate } from './db';
import { liveQuote, resolveSymbol } from './market';
import { dayPercent, priceIn, typed } from './converted';
import { rates } from './fx';
import { EURO, asTyped } from '../currency.js';
import { t } from '../i18n';

const DEFAULT_NAME = 'Meine Watchlist';
const TOMBSTONE_DAYS = 180;
export const nowIso = () => new Date().toISOString();
const empty = () => ({ lists: [], removed: {} });

export const slug = (name) => (name || '').trim().toLowerCase()
  .replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss')
  .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'liste';

export const load = async () => ({ ...empty(), ...(await kvGet('watchlists', null) || {}) });
export const save = (data) => kvUpdate('watchlists', empty(), () => data);
const update = (fn) => kvUpdate('watchlists', empty(), async (d) => { const data = { ...empty(), ...d }; await fn(data); return data; });

const find = (data, ref) => {
  const l = String(ref || '').trim().toLowerCase();
  return data.lists.find((w) => w.id === ref || w.name.toLowerCase() === l) || null;
};

function newList(d, name, priv = false) {
  const n = (name || '').trim() || DEFAULT_NAME;
  const base = slug(n);
  let id = base;
  for (let i = 2; d.lists.some((w) => w.id === id); i++) id = `${base}-${i}`;
  const ts = nowIso();
  const wl = { id, name: n, private: Boolean(priv), created_at: ts, updated_at: ts, items: [] };
  d.lists.push(wl);
  return wl;
}

export async function create(name, priv = false) {
  let out;
  await update((d) => { out = find(d, name) || newList(d, name, priv); });
  return out;
}

export async function updateList(ref, { name, private: priv } = {}) {
  let out;
  await update((d) => {
    out = find(d, ref);
    if (!out) throw new Error(t('watchlist.not_found'));
    if (name && name.trim()) out.name = name.trim();
    if (priv != null) out.private = Boolean(priv);
    out.updated_at = nowIso();
  });
  return out;
}

export async function remove(ref) {
  let ok = false;
  await update((d) => {
    const wl = find(d, ref);
    if (!wl) return;
    d.removed[`list:${wl.id}`] = nowIso();
    d.lists = d.lists.filter((w) => w !== wl);
    ok = true;
  });
  return { success: ok };
}

export async function addItem(ref, { symbol, name, note, target_price, currency = null }) {
  const [target, kept] = target_price ? await typed(target_price, currency) : [null, null];
  const sym = (await resolveSymbol(symbol)) || symbol;
  const q = await liveQuote(sym).catch(() => null);
  let out;
  await update((d) => {
    const wl = find(d, ref) || newList(d, ref);
    const ts = nowIso();
    let it = wl.items.find((i) => i.symbol.toUpperCase() === sym.toUpperCase());
    if (!it) { it = { symbol: sym, added_at: ts, added_price: q?.price ?? null, added_by: 'app' }; wl.items.push(it); }
    if (name || q?.name) it.name = name || it.name || q.name;
    if (note != null) it.note = note;
    if (target_price !== undefined) {
      it.target_price = target;
      delete it.target_typed;
      if (kept) it.target_typed = kept;
    }
    it.updated_at = ts;
    delete d.removed[`item:${wl.id}|${sym.toUpperCase()}`];
    out = wl;
  });
  return out;
}

export async function removeItem(ref, symbol) {
  let ok = false;
  await update((d) => {
    const wl = find(d, ref);
    if (!wl) return;
    const before = wl.items.length;
    wl.items = wl.items.filter((i) => i.symbol.toUpperCase() !== symbol.toUpperCase());
    ok = wl.items.length < before;
    if (ok) d.removed[`item:${wl.id}|${symbol.toUpperCase()}`] = nowIso();
  });
  return { success: ok };
}

/** The amounts of a row: the price when it was added at the rate of that day. Where the stock is quoted in the chosen currency its own
 *  price counts. */
function inCurrency(row, fx) {
  const raw = row.raw_currency === fx.ccy ? row.raw_price : null;
  return { ...row, price: raw || fx.now(row.price), added_price: fx.convert(row.added_price, row.added_at), target_price: fx.now(row.target_price),
    target_price_eur: row.target_price ?? null, currency: fx.ccy, ...(raw ? {} : { day_change_percent: dayPercent(row.day_change_percent, fx) }) };
}

/** A target in another currency counts in that one: the row with what it is now in the currency of the row, without a rate what was stored,
 * and the distance in percent, null without a price or rate. A target in euro: the row as it is. */
async function typedTarget({ target_typed: kept, ...row }, fx, quote) {
  const [amount, ccy] = asTyped(row.target_price_eur ?? row.target_price, kept);
  if (ccy === EURO) return [row];
  const now = fx?.ccy === ccy ? fx : await rates(ccy), rate = now.latest()?.rate;
  const price = await priceIn(ccy, quote.price ?? null, quote.raw_price, quote.raw_currency);
  return [{ ...row, target_typed: { amount, currency: ccy }, ...(rate ? { target_price: now === fx ? amount : fx ? fx.now(amount / rate) : amount / rate } : {}) },
    price ? Math.round((amount / price - 1) * 10000) / 100 : null];
}

/** fx: see converted.js. */
export async function withQuotes(fx = null) {
  const data = await load();
  const syms = [...new Set(data.lists.flatMap((w) => w.items.map((i) => i.symbol)))];
  const quotes = Object.fromEntries(await Promise.all(syms.map(async (s) => [s, await liveQuote(s).catch(() => null)])));
  const lists = await Promise.all(data.lists.map(async (wl) => ({
    ...wl,
    items: await Promise.all(wl.items.map(async (stored) => {
      const q = quotes[stored.symbol] || {};
      const row = { ...stored, price: q.price ?? null, day_change_percent: q.day_change_percent ?? null, raw_price: q.raw_price, raw_currency: q.raw_currency };
      const [it, distance] = await typedTarget(fx ? inCurrency(row, fx) : row, fx, q), px = it.price;
      return {
        ...it,
        since_added_percent: px && it.added_price ? Math.round((px / it.added_price - 1) * 10000) / 100 : null,
        to_target_percent: distance !== undefined ? distance : px && it.target_price ? Math.round((it.target_price / px - 1) * 10000) / 100 : null,
      };
    })),
  })));
  return { lists, updated: Date.now() / 1000 };
}

const mergeRemoved = (a, b) => {
  const out = { ...(a || {}) };
  for (const [k, v] of Object.entries(b || {})) if (v > (out[k] || '')) out[k] = v;
  return out;
};
const pruneRemoved = (removed) => {
  const cutoff = new Date(Date.now() - TOMBSTONE_DAYS * 864e5).toISOString().slice(0, 19);
  return Object.fromEntries(Object.entries(removed).filter(([, v]) => v >= cutoff));
};

/** Two-way merge of two watchlist states (same algorithm as backend/watchlists.py). */
export function merge(a, b) {
  a = a || {}; b = b || {};
  const removed = mergeRemoved(a.removed, b.removed);
  const lists = new Map();
  for (const src of [a, b]) {
    for (const wl of src.lists || []) {
      const cur = lists.get(wl.id);
      if (!cur) { lists.set(wl.id, { ...wl, items: new Map((wl.items || []).map((i) => [i.symbol.toUpperCase(), i])) }); continue; }
      if ((wl.updated_at || '') > (cur.updated_at || '')) { const { items, ...meta } = wl; Object.assign(cur, meta); }
      for (const it of wl.items || []) {
        const k = it.symbol.toUpperCase();
        const mine = cur.items.get(k);
        if (!mine || (it.updated_at || '') > (mine.updated_at || '')) cur.items.set(k, it);
      }
    }
  }
  const out = [];
  for (const [id, wl] of lists) {
    if ((removed[`list:${id}`] || '') >= (wl.updated_at || '~')) continue;
    const items = [...wl.items].filter(([k, it]) => (removed[`item:${id}|${k}`] || '') < (it.updated_at || it.added_at || '~')).map(([, it]) => it);
    out.push({ ...wl, items });
  }
  return { lists: out, removed: pruneRemoved(removed) };
}

export { mergeRemoved, pruneRemoved };
