// Network access for the on-device engine.
// Yahoo rejects non-browser HTTP clients (429), so every request is loaded as a page in a hidden
// Android WebView (Chrome network stack, no CORS). In the desktop browser (dev/test) requests go
// through the PC server's /api/dev/proxy.
import { Capacitor, registerPlugin } from '@capacitor/core';
import { t } from '../i18n';

export const Native = registerPlugin('DepotNative');
export const isNative = Capacitor.isNativePlatform();
export const realFetch = typeof window !== 'undefined' ? window.fetch.bind(window) : fetch;

const MAX_PARALLEL = 4;
let active = 0;
const waiting = [];
const acquire = (first) => new Promise((resolve) => {
  if (active < MAX_PARALLEL) { active++; resolve(); } else if (first) waiting.unshift(resolve); else waiting.push(resolve);
});
const release = () => { const next = waiting.shift(); if (next) next(); else active--; };

// Background worker bridge (headless WebView started by Android WorkManager)
let bgSeq = 0;
const bgPending = new Map();
if (typeof window !== 'undefined') {
  window.__depotBgCb = (id, status, body, error) => {
    const p = bgPending.get(id);
    if (!p) return;
    bgPending.delete(id);
    if (error) p.reject(new Error(error)); else p.resolve({ status, body });
  };
}
const viaBgBridge = (url, timeoutMs) => new Promise((resolve, reject) => {
  const id = ++bgSeq;
  bgPending.set(id, { resolve, reject });
  window.DepotBg.webGet(id, url, timeoutMs);
});

/** One request to the paired PC (IrohSync.kt), from the app or from the background worker. */
export function pcSync(args) {
  if (typeof window !== 'undefined' && window.DepotBg) {
    if (!window.DepotBg.pcSync) return Promise.reject(new Error(t('device.no_background')));
    return new Promise((resolve, reject) => {
      const id = ++bgSeq;
      bgPending.set(id, { resolve, reject });
      window.DepotBg.pcSync(id, JSON.stringify(args));
    });
  }
  return Native.pcSync(args);
}

/** `first`: before everything that already waits (the quotes on the screen before long series). */
export async function getText(url, { timeoutMs = 25000, first = false } = {}) {
  await acquire(first);
  try {
    if (typeof window !== 'undefined' && window.DepotBg) return await viaBgBridge(url, timeoutMs);
    if (isNative) return await Native.webGet({ url, timeoutMs });
    // desktop browser: Yahoo via the PC server's proxy, anything else (e.g. the PC sync) directly
    const yahoo = /(^|\.)yahoo\.com$/.test(new URL(url).hostname);
    const r = await realFetch(yahoo ? `/api/dev/proxy?url=${encodeURIComponent(url)}` : url);
    return { status: r.status, body: await r.text() };
  } finally {
    release();
  }
}

/** Plain HTTP GET without the WebView detour, for APIs that serve JSON to any client (Tradegate). */
export async function httpGet(url, { timeoutMs = 10000 } = {}) {
  if (typeof window !== 'undefined' && window.DepotBg) {
    if (!window.DepotBg.httpGet) return getText(url, { timeoutMs });
    return new Promise((resolve, reject) => {
      const id = ++bgSeq;
      bgPending.set(id, { resolve, reject });
      window.DepotBg.httpGet(id, url, timeoutMs);
    });
  }
  if (isNative) return Native.httpGet({ url, timeoutMs, headers: { 'User-Agent': 'Mozilla/5.0' } });
  const r = await realFetch(`/api/dev/proxy?url=${encodeURIComponent(url)}`);
  return { status: r.status, body: await r.text() };
}

export async function getJson(url, opts) {
  const r = await getText(url, opts);
  if (r.status >= 400) throw new Error(`HTTP ${r.status}`);
  try {
    return JSON.parse(r.body);
  } catch {
    throw new Error(t('err.bad_answer', { host: new URL(url).host }));
  }
}
