// One shared cache for everything a tab shows, so that opening a tab never starts with loading.
//
// Rule for new cards and tabs: never fetch in your own useEffect. Read with useData(key) (an /api/ URL, or your own key plus
// loader) and add the request to prefetch.js, so it is there before the first click. While there is nothing yet, show a
// Placeholder in the final size of the content, and a short note in the same place if there is no data at all.
import { useEffect, useState } from 'react';

const entries = new Map(); // key -> { data, error, at, loader, promise, subs, timer, tries, followers }
const STALE_AFTER = 30000;  // opening a view shows the last state at once and reloads it if it is older than this
// market data: our own changes do not affect it and it is slow to compute
const MARKET = /^\/api\/(swing-trades|analysts\/radar|market\/|portfolio\/benchmark|search)/;

export const getJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(url))));

function entry(key, loader) {
  let e = entries.get(key);
  if (!e) entries.set(key, e = { at: 0, subs: new Set() });
  if (loader) e.loader = loader;
  return e;
}
const tell = (e) => e.subs.forEach((f) => f());

// An answer marked `refreshing` rests on stored market data and newer data is on its way: ask again after so many seconds each.
// Then it is over until an answer comes without the mark, so a source that never answers does not make the page ask forever.
const AGAIN = [2, 3, 5, 8, 13, 20];
const watchers = new Set();
function followUp(key, e) {
  const waited = !!e.timer;
  plan(key, e);
  if (waited !== !!e.timer) watchers.forEach((f) => f());
}
function plan(key, e) {
  clearTimeout(e.timer);
  e.timer = null;
  if (!e.data?.refreshing) { e.tries = 0; return; }
  if ((e.tries || 0) >= AGAIN.length) return;
  e.timer = setTimeout(() => {
    if (entries.get(key) !== e) return; // forgotten, or the app was locked
    e.tries = (e.tries || 0) + 1;
    load(key).then((data) => e.followers?.forEach((f) => f(data)), () => { e.timer = null; watchers.forEach((f) => f()); });
  }, AGAIN[e.tries || 0] * 1000);
}

/** Is newer data for this answer still on its way? */
export const awaited = (key) => !!entries.get(key)?.timer;
export const subscribeAwaited = (f) => { watchers.add(f); return () => watchers.delete(f); };
/** Resolves when nothing newer is on its way for these any more, after `ms` at the latest. */
export const settled = (keys, ms = 60000) => new Promise((done) => {
  let stop = () => {};
  const look = () => { if (!keys.some(awaited)) { stop(); done(); } };
  const off = subscribeAwaited(look), timer = setTimeout(() => { stop(); done(); }, ms);
  stop = () => { off(); clearTimeout(timer); };
  look();
});

/** For views that keep the answers in a state of their own: parts are [key, apply], called with what such a second request brings. */
export function follow(parts) {
  parts.forEach(([key, apply]) => { const e = entry(key); (e.followers ??= new Set()).add(apply); });
  return () => parts.forEach(([key, apply]) => entries.get(key)?.followers?.delete(apply));
}

/** Fetches now (or joins the request under way). The old data stays if it fails. */
export function load(key, loader) {
  const e = entry(key, loader);
  if (e.promise) return e.promise;
  const p = (e.loader || (() => getJson(key)))().then((data) => {
    if (e.promise !== p) return load(key); // outdated while it was under way
    Object.assign(e, { data, error: null, at: Date.now(), promise: null });
    tell(e);
    followUp(key, e);
    return data;
  }, (error) => {
    if (e.promise !== p) return load(key);
    Object.assign(e, { error, at: 0, promise: null });
    tell(e);
    throw error;
  });
  e.promise = p;
  return p;
}

/** Loads it unless it is there already; errors are kept in the entry. */
export function prefetch(key, loader) {
  const e = entry(key, loader);
  return e.at ? Promise.resolve(e.data) : load(key).catch(() => undefined);
}

export const peek = (key) => entries.get(key)?.data;

/**
 * Loads answers that belong together; parts are [key, apply, fail, start]. When all are known they are applied at once. When
 * one is missing, everything is applied in one go after all have answered, at the latest after `ms`, and what comes later
 * follows by itself. `fail` runs instead of `apply` if there is nothing to show; `start` replaces the request (to order two).
 */
export async function loadTogether(parts, ms = 3000) {
  const known = ([key]) => entries.get(key)?.data !== undefined || !!entries.get(key)?.error;
  const show = ([key, apply, fail]) => {
    if (peek(key) !== undefined) apply(peek(key));
    else if (entries.get(key)?.error) fail?.();
  };
  let held = !parts.every(known);
  if (!held) parts.forEach(show);
  const all = Promise.allSettled(parts.map(([key, apply, fail, start]) => (start ? start() : load(key)).then(
    (data) => { if (!held) apply(data); },
    () => { if (!held && peek(key) === undefined) fail?.(); },
  )));
  if (!held) return all;
  let timer;
  await Promise.race([all, new Promise((done) => { timer = setTimeout(done, ms); })]);
  clearTimeout(timer);
  held = false;
  parts.forEach(show);
  return all;
}

export function put(key, data) {
  const e = entry(key);
  Object.assign(e, { data, error: null, at: Date.now(), promise: null });
  tell(e);
  followUp(key, e);
}

/** [{ data, error }] per key; data is the last known state. An empty key loads nothing. */
export function useMany(keys, loader) { // loader: one for all, or one per key
  const [, render] = useState(0);
  useEffect(() => {
    const f = () => render((n) => n + 1);
    const loaderOf = (i) => (Array.isArray(loader) ? loader[i] : loader);
    const used = keys.map((key, i) => [key, loaderOf(i)]).filter(([key]) => key).map(([key, own]) => {
      const e = entry(key, own);
      e.subs.add(f);
      if (Date.now() - e.at > STALE_AFTER) load(key).catch(() => {});
      return e;
    });
    f(); // something may have arrived between render and effect
    return () => used.forEach((e) => e.subs.delete(f));
  }, [keys.join('\n')]); // eslint-disable-line react-hooks/exhaustive-deps
  return keys.map((key) => { const e = key ? entries.get(key) : null; return { data: e?.data, error: e?.error }; });
}

export const useData = (key, loader) => useMany([key], loader)[0];

let kept = new Set();
/** The requests of the saved dashboards' cards: kept up to date although their cards are not on screen. */
export function keep(keys) { kept = new Set(keys); }

// keys with "#" carry their request in the key (a dashboard's cards, a tax what-if): only kept while on screen or saved
const forgotten = (key, e) => key.includes('#') && !e.subs.size && !kept.has(key) && entries.delete(key);

/** Reloads everything known, silently. */
export function refreshAll() {
  for (const [key, e] of entries) {
    if (forgotten(key, e) || (MARKET.test(key) && Date.now() - e.at < 15 * 60000)) continue;
    load(key).catch(() => {});
  }
}

/** The app was locked: nothing stays in memory. */
export function clear() {
  entries.forEach((e) => { clearTimeout(e.timer); e.timer = null; });
  entries.clear();
  watchers.forEach((f) => f());
}

/** Something changed (broker sync, import, own edit): old answers must not be shown as current. */
export function invalidate(only) {
  for (const [key, e] of entries) {
    if (!key.startsWith('/api/') || (only && !only.test(key)) || MARKET.test(key) || forgotten(key, e)) continue;
    e.promise = null;
    e.at = 0;
    if (!e.subs.size) e.data = e.error = undefined; // nothing on screen: better gone than old
    load(key).catch(() => {});
  }
}

/** The language changed: also market data come with texts. */
export function reloadAll() {
  for (const [key, e] of entries) {
    if (forgotten(key, e)) continue;
    e.promise = null;
    e.at = 0;
    if (!e.subs.size) e.data = undefined;
    load(key).catch(() => {});
  }
}

// answers without amounts, or always in euro
const NO_AMOUNTS = /^\/api\/(currency$|comparisons|update|language|sim\/|ki\/|notifications|plugins|dashboards|lock)/;

/** Another currency: no amount of before may stay, not even while the new one is on its way. */
export function startOver() {
  for (const [key, e] of entries) {
    if (forgotten(key, e) || NO_AMOUNTS.test(key)) continue;
    clearTimeout(e.timer);
    Object.assign(e, { data: undefined, error: undefined, promise: null, at: 0, timer: null, tries: 0 });
    tell(e);
    if (e.subs.size) load(key).catch(() => {});
  }
  watchers.forEach((f) => f());
}

// changes to these leave the depot as it is: only their own answers and the dashboard cards that list them are outdated
const OWN_LISTS = /^\/api\/(watchlists|alert-rules|surprise|comparisons)/;
// requests that change nothing a view shows
// (another currency: App.jsx starts over as soon as it knows)
const HARMLESS = /^\/api\/(heartbeat|app$|update|language|currency$|mcp|ui-storage|dashboards|ki\/(data|ask)|tax\/(simulate|profiles\/check)|surprise\/banner|portfolio\/refresh-prices|alerts\/(\d+\/)?(read|read-all|dismiss|test)$)/;

/** Every successful change sent through fetch outdates the cache; call once, after the phone's local API is installed. */
export function watchChanges() {
  const send = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const res = await send(input, init);
    const url = typeof input === 'string' ? input : input?.url || '';
    if (res.ok && url.startsWith('/api/') && (init?.method || 'GET') !== 'GET' && !HARMLESS.test(url)) {
      const list = url.match(OWN_LISTS);
      // switching an alarm on can also switch the notifications for alarms on
      invalidate(list ? new RegExp(`^(${list[0]}|/api/ki/data|/api/notifications)`) : undefined);
    }
    return res;
  };
  setInterval(() => document.visibilityState === 'visible' && refreshAll(), 5 * 60 * 1000);
}
