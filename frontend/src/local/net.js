// Network access for the on-device engine.
// Yahoo rejects non-browser HTTP clients (429), so every request is loaded as a page in a hidden
// Android WebView (Chrome network stack, no CORS). In the desktop browser (dev/test) requests go
// through the PC server's /api/dev/proxy.
import { Capacitor, registerPlugin } from '@capacitor/core';

export const Native = registerPlugin('DepotNative');
export const isNative = Capacitor.isNativePlatform();
export const realFetch = typeof window !== 'undefined' ? window.fetch.bind(window) : fetch;

const MAX_PARALLEL = 4;
let active = 0;
const waiting = [];
const acquire = () => new Promise((resolve) => {
  if (active < MAX_PARALLEL) { active++; resolve(); } else waiting.push(resolve);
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

export async function getText(url, { timeoutMs = 25000 } = {}) {
  await acquire();
  try {
    if (typeof window !== 'undefined' && window.DepotBg) return await viaBgBridge(url, timeoutMs);
    if (isNative) return await Native.webGet({ url, timeoutMs });
    const r = await realFetch(`/api/dev/proxy?url=${encodeURIComponent(url)}`);
    return { status: r.status, body: await r.text() };
  } finally {
    release();
  }
}

export async function getJson(url, opts) {
  const r = await getText(url, opts);
  if (r.status >= 400) throw new Error(`HTTP ${r.status}`);
  try {
    return JSON.parse(r.body);
  } catch {
    throw new Error(`Ungültige Antwort von ${new URL(url).host}`);
  }
}
