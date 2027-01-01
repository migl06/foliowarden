// The plugin shop and the fetches on the phone (port: backend/plugins.py and backend/plugin_run.py - keep both in sync).
// The browser window is Android's own (BrokerActivity): the user logs in there, and it only reaches the hosts of the manifest.
import * as db from './db';
import { Native, isNative, httpGet, realFetch } from './net';
import { resolveSymbol, updateAllQuotes, searchStocks } from './market';
import { fetching as holdLock } from './lock';
import { openLotCostBasis } from './portfolio';
import { fromBroker, rounded } from './converted';
import * as FX from './fx';
import { sha256 } from './checksum.js';
import { EURO, unit } from '../currency.js';
import source from '../plugins/source.json';
import { t, msg, tx } from '../i18n';

const API = 1, MAX_BYTES = 1e6, ICON_BYTES = 1e5, CACHE_MS = 600000;
const PNG = [137, 80, 78, 71, 13, 10, 26, 10];
const ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const HOST = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/;
const ISIN = /^[A-Z]{2}[A-Z0-9]{9}\d$/;
const KEY = 'plugins';               // { id: { manifest, code } }

/* ---------------------------------------------------------------- the shop */

const usable = (e) => typeof e?.id === 'string' && ID.test(e.id) && typeof e.name === 'string' && !!e.name && typeof e.monogram === 'string' && e.api <= API && /^[0-9a-f]{64}$/.test(e.sha256) && /^\d+\.\d+\.\d+$/.test(e.version)
  && Array.isArray(e.hosts) && e.hosts.length > 0 && e.hosts.every((h) => HOST.test(h))
  && (e.resources === undefined || (Array.isArray(e.resources) && e.resources.every((h) => HOST.test(h)))) && (e.provides === undefined || Array.isArray(e.provides))
  && !!e.description && typeof e.description === 'object' && !Array.isArray(e.description) && Object.values(e.description).every((v) => typeof v === 'string') && ['verified', 'unverified'].includes(e.status);

async function text(url) {
  const r = await httpGet(url, { timeoutMs: 15000 });
  if (r.status !== 200 || r.body.length > MAX_BYTES * 5) throw new Error(t('plug.unreachable'));
  return r.body;
}

/** How often each file was fetched, counted by GitHub over all versions. Empty if GitHub does not say. */
async function downloads(repo) {
  try {
    const out = {};
    for (const r of JSON.parse(await text(`https://api.github.com/repos/${repo}/releases?per_page=100`))) for (const a of r.assets) out[a.name] = (out[a.name] || 0) + a.download_count;
    return out;
  } catch { return {}; }
}

const icons = new Map();             // SHA-256 -> data URL, checked logos only
/** The logo of an entry as a data URL, or null. It is only an ornament: nothing about it is an error. */
async function icon(repo, e) {
  try {
    const { path, sha256: sum } = e.icon;
    if (path !== `icons/${e.id}.png`) return null;
    if (!icons.has(sum)) {
      // the WebView's own fetch: httpGet hands over text, which would damage a picture
      const r = await realFetch(`https://raw.githubusercontent.com/${repo}/main/${path}`, { signal: AbortSignal.timeout(15000) });
      if (r.status !== 200) return null;
      const body = new Uint8Array(await r.arrayBuffer());
      if (body.length > ICON_BYTES || PNG.some((b, i) => body[i] !== b) || await sha256(body) !== sum) return null;
      icons.set(sum, `data:image/png;base64,${btoa(Array.from(body, (b) => String.fromCharCode(b)).join(''))}`);
    }
    return icons.get(sum);
  } catch { return null; }
}

let cache = { at: 0, data: null };
async function catalogue(fresh = false) {
  const repo = source.repository;
  if (!repo) return [];
  if (!fresh && Date.now() - cache.at < CACHE_MS) return cache.data;
  try {
    const [raw, counts] = await Promise.all([text(`https://raw.githubusercontent.com/${repo}/main/index.json`), downloads(repo)]);
    const data = await Promise.all(JSON.parse(raw).plugins.filter(usable).map(async (e) => ({ ...e, icon: await icon(repo, e), downloads: counts[`${e.id}.js`] ?? null })));
    cache = { at: Date.now(), data };
    return cache.data;
  } catch { throw new Error(t('plug.unreachable')); }
}
export const shop = async () => ({ configured: !!source.repository, plugins: await catalogue() });

/* ---------------------------------------------------------------- installed */

const all = () => db.kvGet(KEY, {});
const lastSyncs = async () => { try { return JSON.parse(await db.getSetting('broker_last_sync', '{}')) || {}; } catch { return {}; } };
async function one(id) {
  const p = (await all())[id];
  if (!p) throw new Error(t('plug.unknown'));
  return p;
}
export async function installed() {
  const last = await lastSyncs();
  return { installed: Object.values(await all()).map((p) => ({ ...p.manifest, last_sync: last[p.manifest.name] || null })) };
}
export async function code(id) {
  const p = await one(id);
  if (await sha256(p.code) !== p.manifest.sha256) throw new Error(t('plug.changed', { name: p.manifest.name }));
  return { code: p.code };
}
export async function install(id) {
  const entry = (await catalogue(true)).find((e) => e.id === id);
  if (!entry) throw new Error(t('plug.unknown'));
  let body;
  try {
    body = await text(`https://github.com/${source.repository}/releases/download/${id}-${entry.version}/${id}.js`);
  } catch { throw new Error(t('plug.no_file')); }
  if (new TextEncoder().encode(body).length > MAX_BYTES) throw new Error(t('plug.too_big'));
  if (await sha256(body) !== entry.sha256) throw new Error(t('plug.checksum'));
  const { downloads: _, ...manifest } = entry;
  await db.kvUpdate(KEY, {}, (list) => ({ ...list, [id]: { manifest, code: body } }));
  return manifest;
}
export async function remove(id) {
  await one(id);
  await db.kvUpdate(KEY, {}, (list) => Object.fromEntries(Object.entries(list).filter(([k]) => k !== id)));
  return { success: true };
}

/* ---------------------------------------------------------------- a fetch */

let session = null;                  // { token, manifest, pressed, closed, listeners }
export const fetching = () => !!session;

export function allowed(url, hosts) {
  let u;
  try { u = new URL(url); } catch { return false; }
  return u.protocol === 'https:' && !u.port && !u.username && !u.password && hosts.some((h) => u.hostname === h || u.hostname.endsWith(`.${h}`));
}
const check = (url) => {
  if (!allowed(url, session.manifest.hosts)) throw new Error(t('plug.host', { name: session.manifest.name }));
  return url;
};

export async function start(id) {
  if (!isNative) throw new Error(t('sync_state.app_only'));
  await code(id);
  if (session) await end(session.token);
  const { manifest } = await one(id);
  session = { token: crypto.randomUUID(), manifest, pressed: false, closed: false, listeners: [] };
  await holdLock(true);
  return { token: session.token, platform: 'phone' };
}

const of = (token) => {
  if (!session || session.token !== token) throw new Error(t('sync_state.cancelled'));
  return session;
};

/** The window of the broker answers with a code if it is closed, refuses a server or cannot be opened safely (BrokerLink.java). */
const REFUSED = { closed: () => t('sync_state.window_closed'), host: (name) => t('plug.host', { name }), no_guard: () => t('plug.no_guard') };
async function broker(call) {
  const { name } = session.manifest;
  try { return await call; } catch (e) { throw new Error(REFUSED[e.message]?.(name) ?? t('plug.failed')); }
}

async function evaluate(script) {
  if (session.closed) throw new Error(t('sync_state.window_closed'));
  const state = await Native.brokerState();
  if (state.url) check(state.url);
  const r = await broker(Native.brokerEval({ script }));
  try { return JSON.parse(r.json); } catch { return null; }
}
const q = JSON.stringify;

const STEPS = {
  async open({ url, title, button }) {
    const s = session;
    check(url);
    s.listeners.push(await Native.addListener('brokerClosed', () => { s.closed = true; }), await Native.addListener('brokerCapture', () => { s.pressed = true; }));
    await broker(Native.brokerOpen({ url, title: title || s.manifest.name, capture: !!button, hosts: s.manifest.hosts, resources: s.manifest.resources || [] }));
    await new Promise((r) => setTimeout(r, 800));
  },
  load: ({ url }) => broker(Native.brokerLoad({ url: check(url) })).then(() => null),
  eval: ({ script }) => evaluate(script),
  fill: ({ selector, value }) => evaluate(/* i18n-ok: a script */ `(() => { const i = document.querySelector(${q(selector)}); if (!i) return false; i.value = ${q(String(value))};
    i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`),
  click: ({ selector }) => evaluate(`(() => { const e = document.querySelector(${q(selector)}); if (!e) return false; e.click(); return true; })()`),  // i18n-ok: a script
  find: ({ selector }) => evaluate(`(() => { const l = document.querySelectorAll(${q(selector)}); return { count: l.length, visible: !!l[0] && l[0].offsetParent !== null, text: l[0] ? l[0].textContent.trim() : '' }; })()`),  // i18n-ok: a script
  async pressed() {
    if (session.closed) throw new Error(t('sync_state.window_closed'));
    const was = session.pressed;
    session.pressed = false;
    return was;
  },
};

export async function step(token, name, args) {
  of(token);
  if (!Object.hasOwn(STEPS, name)) throw new Error(t('plug.failed'));
  return { result: (await STEPS[name](args)) ?? null };
}

export async function end(token, failed = false) {
  if (!session || session.token !== token) return { success: true };
  const s = session;
  session = null;
  s.listeners.forEach((l) => l.remove?.());
  await Native.brokerClose().catch(() => {});
  await holdLock(false);
  if (failed) await db.logSync(s.manifest.name, 'error', 'Abruf nicht abgeschlossen');   // i18n-ok: the log stays German
  return { success: true };
}

export async function finish(token, result) {
  const { manifest } = of(token);
  await holdLock(true);      // storing is never cut off
  try {
    const message = await save(manifest, result);
    await end(token);
    return { message };
  } catch (e) {
    await end(token, true);
    throw e;
  }
}

/* ---------------------------------------------------------------- checking and storing the result */

const num = (v, low = 0) => {
  const n = Number(v || 0);
  if (!Number.isFinite(n) || n < low || n > 1e12) throw new Error('number');
  return n;
};
const day = (v) => {
  if (!/^(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})$/.test(v || '')) throw new Error('date');
  return v;
};

/** Known fields only, pence already as pounds. One wrong value refuses the whole result: half a depot is worse than none. */
export function checked(manifest, result) {
  const broker = manifest.name;
  /** The amounts in whole units of their currency; only what is not in euro names it. An unknown currency is never taken for euro. */
  const whole = (row, { currency }, names) => {
    const found = currency == null || currency === '' ? [EURO, 1] : unit(currency);
    if (!found) throw Object.assign(new Error(t('plug.currency', { name: broker, currency: String(currency).slice(0, 20) })), { told: true });
    return found[0] === EURO ? row : { ...row, ...Object.fromEntries(names.map((k) => [k, row[k] / found[1]])), currency: found[0] };
  };
  try {
    const positions = (result.positions || []).slice(0, 5000).map((p) => {
      const name = String(p.name ?? '').trim().slice(0, 200);
      if (!name || (p.isin && !ISIN.test(p.isin))) throw new Error('position');
      return whole({ isin: p.isin || null, wkn: String(p.wkn || '').slice(0, 10), name, shares: num(p.shares), price: num(p.price), buy_price: num(p.buy_price) }, p, ['price', 'buy_price']);
    });
    const booked = (result.transactions || []).slice(0, 20000).map((x) => {
      if (!ISIN.test(x.isin) || !['BUY', 'SELL', 'DIVIDEND'].includes(x.type)) throw new Error('booking');
      return whole({ broker, isin: x.isin, name: String(x.name ?? '').slice(0, 200), type: x.type, shares: num(x.shares), price: num(x.price), total_amount: num(x.total_amount),
        fees: num(x.fees, -1e12), taxes: num(x.taxes, -1e12), date: day(x.date), order_no: x.order_no ? String(x.order_no).slice(0, 80) : null, source_file: `${broker} ${String(x.source || 'Plugin').slice(0, 60)}` }, x, ['price', 'total_amount', 'fees', 'taxes']);  // i18n-ok: how it is stored
    });
    return { positions: positions.filter((p) => p.shares > 0), booked: booked.filter((x) => x.shares > 0) };
  } catch (e) { throw e.told ? e : new Error(t('plug.bad_result', { name: broker })); }
}

/** Both in euro as they are stored, with the amounts of the broker beside them: a booking at the rate of its day, a holding at the newest.
 * Without a rate nothing is stored. */
async function inEuro(broker, positions, booked) {
  const tables = new Map(), today = new Date(Date.now() - new Date().getTimezoneOffset() * 60e3).toISOString().slice(0, 10);
  const rateOn = async (ccy, when = today) => {
    if (!tables.has(ccy)) tables.set(ccy, await FX.rates(ccy));
    const found = tables.get(ccy).near(when);
    if (!found) throw new Error(t('plug.no_rate', { name: broker, currency: ccy, day: when === today ? today.split('-').reverse().join('.') : when }));
    return found.rate;
  };
  const bookings = [], holdings = [];
  for (const { currency, ...x } of booked) bookings.push(currency ? fromBroker(x, currency, await rateOn(currency, x.date), 'ecb') : x);
  for (const { currency, ...p } of positions) {
    const now = currency ? await rateOn(currency) : 1;
    holdings.push(currency ? { ...p, price: rounded(p.price / now, 6), buy_price: p.buy_price / now, own: [currency, p.buy_price] } : { ...p, own: null });
  }
  return [holdings, bookings];
}

/** Units per euro for the purchase price of a holding. No purchase day is known, so what is held keeps the rate of the day it was first
 * seen, or its cost would change with every fetch; only what was added counts at today's. */
function costRate(before, ccy, shares, price, now) {
  if (before?.orig_currency !== ccy || !(before.orig_rate > 0) || !(before.orig_buy_price > 0)) return now;
  const had = before.shares * before.orig_buy_price, cost = shares * price;
  return cost <= had * 1.000001 ? before.orig_rate : cost / (had / before.orig_rate + (cost - had) / now);
}

/** The purchase price in the currency of the broker, if all parts of the holding are in the same one. */
function asTold(m, before) {
  if (!m.priced) return before?.orig_currency ? { orig_currency: before.orig_currency, orig_buy_price: before.orig_buy_price, orig_rate: before.orig_rate } : null; // the stored price stays
  const kinds = new Set(m.told.map(([own]) => own?.[0]));
  if (kinds.size !== 1 || kinds.has(undefined) || !m.cost) return null;
  const [ccy] = kinds, cost = m.told.reduce((s, [own, shares]) => s + own[1] * shares, 0), price = rounded(cost / m.shares, 6);
  return { orig_currency: ccy, orig_buy_price: price, orig_rate: rounded(costRate(before, ccy, m.shares, price, cost / m.cost), 9) };
}

const round = (v, d) => Math.round(v * 10 ** d) / 10 ** d;

export async function save(manifest, result) {
  const broker = manifest.name;
  const read = checked(manifest, result);
  if (!read.positions.length) throw new Error(t('plug.empty', { name: broker }));       // an empty answer never clears the depot
  const [positions, booked] = await inEuro(broker, read.positions, read.booked);
  await db.kvUpdate('local_depot_at', 0, () => Date.now());      // the automatic sync must not overwrite this with older data of the PC
  for (const x of booked) await db.addTransaction(x);
  const before = await db.getPositions();
  const own = Object.fromEntries(before.filter((p) => p.broker === broker).map((p) => [p.isin, p]));
  const known = [...(await db.getTransactions(null, null)), ...before].filter((x) => ISIN.test(x.isin || '')).map((x) => [(x.name || '').toUpperCase().trim(), x.isin]);
  const byName = (name) => { const up = name.toUpperCase().trim(); return known.find(([n]) => n && (up.includes(n) || n.includes(up)))?.[1]; };
  const merged = {};
  for (const p of positions) {
    const isin = p.isin || byName(p.name) || `${manifest.monogram}_${(p.wkn || p.name).toUpperCase().replace(/[^A-Z0-9]+/g, '_')}`;
    const m = (merged[isin] ??= { ...p, isin, shares: 0, cost: 0, priced: true, told: [] });
    m.shares = round(m.shares + p.shares, 6);
    m.cost += p.buy_price * p.shares;
    m.told.push([p.own, p.shares]);
    m.priced &&= p.buy_price > 0;
    m.price = p.price || m.price;
  }
  const rows = [];
  for (const m of Object.values(merged)) {
    const prev = own[m.isin];
    let told = asTold(m, prev);
    let buy = !m.priced ? prev?.buy_price || m.price : told ? told.orig_buy_price / told.orig_rate : m.cost / m.shares;
    const [lotShares, lotAvg] = await openLotCostBasis(m.isin, broker);
    if (booked.length && lotAvg > 0 && Math.abs(lotShares - m.shares) < 0.001) [buy, told] = [lotAvg, null];    // exact from the bookings, what the portal shows is rounded
    const symbol = prev?.symbol || (ISIN.test(m.isin) ? await resolveSymbol(m.isin) : (await searchStocks(m.name, 3).catch(() => []))[0]?.symbol) || m.name;
    rows.push({ broker, isin: m.isin, symbol, wkn: m.wkn, name: prev?.name || m.name, shares: m.shares, buy_price: round(buy, told ? 6 : 4), current_price: m.price || null,
      day_change_percent: null, day_change_amount: null, currency: 'EUR', ...told });
  }
  await db.kvUpdate('positions', [], (list) => list.filter((p) => p.broker !== broker));
  for (const p of rows) await db.savePosition(p);
  if (!(manifest.provides || []).includes('transactions')) {
    // the broker tells no purchases: one start lot per holding, replaced by a real statement later
    for (const r of rows) {
      const lot = { broker, isin: r.isin, name: r.name, type: 'BUY', shares: r.shares, price: r.buy_price, total_amount: round(r.shares * r.buy_price, 2),
        fees: 0, taxes: 0, order_no: `${broker}-${r.isin}`, date: new Date().toISOString().slice(0, 10), source_file: `${broker} Direkt-Depot` };  // i18n-ok: how it is stored
      await db.addTransaction(!r.orig_currency ? lot
        : fromBroker({ ...lot, price: r.orig_buy_price, total_amount: rounded(r.shares * r.orig_buy_price, 2) }, r.orig_currency, r.orig_rate, 'ecb'));
    }
  }
  await updateAllQuotes().catch(() => {});
  const now = new Date().toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).replace(',', ''); // i18n-ok: how it is stored, on the PC too
  await db.setSetting('broker_last_sync', JSON.stringify({ ...(await lastSyncs()), [broker]: now }));
  const done = msg('plug.done', { n: rows.length, name: broker });
  await db.logSync(broker, 'success', tx(done));
  return done;
}
