// The browser keeps views and filters per address. A copy on the PC carries them over to another name or browser.
const MINE = /^(depot\.|depotlive_)/;
const STAYS = new Set(['depot.local', 'depot.carried', 'depot.language', 'depot.region']); // belong to this browser only
const DONE = 'depot.carried';
const URL_ = '/api/ui-storage';

const mine = () => Object.fromEntries(Object.keys(localStorage).filter((k) => MINE.test(k) && !STAYS.has(k)).map((k) => [k, localStorage.getItem(k)]));
const send = (changes) => fetch(URL_, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(changes), keepalive: JSON.stringify(changes).length < 60000 });

let sent = null; // what the copy knows of this browser
let ready = false;

/** Call before the first render: fills a browser that has not seen this address yet, then keeps the copy up to date. */
export async function carryStorage() {
  try {
    const res = await fetch(URL_, { signal: AbortSignal.timeout(3000) });
    if (!res.ok) return;
    const { values } = await res.json();
    if (!localStorage.getItem(DONE)) {
      for (const [k, v] of Object.entries(values)) if (localStorage.getItem(k) === null) localStorage.setItem(k, v);
      localStorage.setItem(DONE, '1');
    }
    // what only this browser has goes into the copy with the next flush; what both have stays until it changes here
    sent = Object.fromEntries(Object.entries(mine()).filter(([k]) => k in values));
    ready = true;
    setInterval(flushStorage, 3000);
    window.addEventListener('pagehide', () => { flushStorage(); });
  } catch { /* server not reachable or private mode: the app works without the copy */ }
}

export async function flushStorage(always = false) {
  if (!ready) return;
  const now = mine();
  const changes = {};
  for (const [k, v] of Object.entries(now)) if (sent[k] !== v) changes[k] = v;
  for (const k of Object.keys(sent)) if (!(k in now)) changes[k] = null;
  if (!always && !Object.keys(changes).length) return;
  const before = sent;
  sent = now;
  try {
    if (!(await send(changes)).ok) sent = before;
  } catch { sent = before; }
}

/** The one visit at the old address (see backend/launcher.py): store the copy, then go to the new one. */
export async function handOver() {
  if (!new URLSearchParams(location.search).has('uebernehmen')) return false;
  await flushStorage(true);
  try {
    const { url } = await (await fetch('/api/app')).json();
    if (new URL(url).host === location.host) return false;
    location.replace(url);
    return true;
  } catch { return false; }
}
