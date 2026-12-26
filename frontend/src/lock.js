// The optional password of the app. On the PC the server enforces it (backend/applock.py), on the phone AppLock.java does, behind the
// same routes (local/lock.js). This file reports the user's activity and takes everything off the screen when it locks, in every open tab.
import { APP } from './i18n.js';
import { clear } from './cache.js';
import { updateFavicon } from './favicon.js';

const URL_ = '/api/lock';
let send = (...args) => window.fetch(...args);      // without the check below; the phone app puts its own fetch in place first
const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('depot.lock');
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const MARK = 'x-app-locked';    // on every refusal of the server
const EARLY_S = 3;             // a tab locks a moment before the server does, so that it can still store what is unsaved
const REPORT_MS = 5000;

let state = { on: false };
let until = Infinity;          // when this tab expects the lock
let locking = false;
const listeners = new Set();
const unsaved = new Set();

export const lockState = () => state;
export const subscribeLock = (f) => { listeners.add(f); return () => listeners.delete(f); };
/** fn stores what waits to be saved and returns its request. */
export const beforeLock = (fn) => { unsaved.add(fn); return () => unsaved.delete(fn); };

function take(next) {
  state = { ...state, ...next };
  until = state.on && state.remaining != null ? Date.now() + state.remaining * 1000 : Infinity;
  listeners.forEach((f) => f());
  return state;
}

/** Null if the server does not say. */
export async function askLock() {
  try {
    const res = await send(URL_, { cache: 'no-store' });
    return res.ok ? take(await res.json()) : null;
  } catch { return null; }
}

/** login, reset, on, off, password, minutes; on the phone also biometric and forget. Throws the server's text. */
export async function postLock(path, body = {}) {
  const res = await send(`${URL_}/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '');
  take(data);
  if (!['login', 'reset'].includes(path)) channel?.postMessage('changed');
  return data;
}

let clearPage = () => {};

/** all: this tab locks the app; otherwise it only follows. The reload drops everything the page still has in memory. */
export async function lock(all) {
  if (locking) return;
  locking = true;
  if (all) channel?.postMessage('lock');
  const saved = Promise.allSettled([...unsaved].map((f) => f()));
  clearPage();
  clear();
  document.title = APP;
  updateFavicon(null);
  if (all) {
    await Promise.race([saved, pause(1500)]);
    await send(`${URL_}/now`, { method: 'POST' }).catch(() => {});
  }
  for (let i = 0; i < 10; i++) {              // the tab that locks may still be storing
    const now = await askLock();
    if (!now || now.locked) break;
    await pause(300);
  }
  location.reload();
}

let waiting = null, again = false;
function used(e) {
  if (!e.isTrusted || !state.on || state.remaining == null || locking) return;
  if (waiting) { again = true; return; }
  report();
}
function report() {
  again = false;
  waiting = setTimeout(() => { waiting = null; if (again) report(); }, REPORT_MS);
  window.fetch(`${URL_}/activity`, { method: 'POST' }).then((r) => (r.ok ? r.json() : null)).then((s) => s && !locking && take(s)).catch(() => {});
}

let asking = false;
async function look(anyway) {
  if (asking || locking || (!anyway && Date.now() < until - EARLY_S * 1000)) return;
  asking = true;
  const now = await askLock();                // another tab may be in use
  asking = false;
  if (!now || now.locked || (now.on && now.remaining != null && now.remaining <= EARLY_S)) lock(true);
}

/** Call once the app may be shown. clearPage takes it off the screen at once. */
export function watchLock(onClear) {
  clearPage = onClear;
  send = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const res = await send(...args);
    if (res.status === 401 && res.headers.get(MARK)) lock(false);
    return res;
  };
  channel?.addEventListener('message', (e) => { if (e.data === 'lock') lock(false); else askLock(); });
  for (const type of ['pointerdown', 'keydown', 'wheel', 'touchmove']) window.addEventListener(type, used, { capture: true, passive: true });
  setInterval(() => look(), 1000);
  document.addEventListener('visibilitychange', () => {
    if (!state.on || locking) return;
    if (document.visibilityState === 'visible') look(state.phone);      // the clock of the phone may have been set back
    else unsaved.forEach((f) => f());         // a hidden tab may notice the lock too late
  });
  // the browser may keep the whole page to show it again with "back"
  window.addEventListener('pageshow', (e) => { if (e.persisted && state.on) location.reload(); });
  window.addEventListener('pagehide', () => { if (state.on) document.documentElement.style.visibility = 'hidden'; });
}
