// Is there a newer release? The phone's copy of backend/updates.py - keep both in sync. No imports: store, network and clock
// come from the caller.
export const LATEST = 'https://api.github.com/repos/migl06/foliowarden/releases/latest';
const RELEASE = 'https://github.com/migl06/foliowarden/releases/tag/v'; // the link is built here, never taken from the answer
const DAY = 86400, WEEK = 7 * DAY;

/** [major, minor, patch], or null for anything else. */
export function version(text) {
  const m = typeof text === 'string' && /^v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})$/.exec(text);
  return m ? m.slice(1).map(Number) : null;
}
const later = (a, b) => (a[0] - b[0] || a[1] - b[1] || a[2] - b[2]) > 0;

/** `update(fn)` changes the stored state in one step, `get(url)` answers { status, body }, `now` is in seconds. */
export function updates({ load, update, get, installed, now = () => Date.now() / 1000 }) {
  const state = async () => { const s = await load(); return s && typeof s === 'object' ? s : {}; };
  const keep = (changes) => update((s) => ({ ...(s && typeof s === 'object' ? s : {}), ...changes }));
  // a time in the future comes from a clock that was wrong and holds nothing back
  const recent = (at, span) => typeof at === 'number' && now() - at >= 0 && now() - at < span;
  const due = (s) => s.weekly === true && !recent(s.checked, WEEK) && !recent(s.tried, DAY);
  let asking = null;

  async function ask() {
    const at = now();
    await keep({ tried: at, failed: true }); // first, so that whatever goes wrong counts as a try
    let answer;
    try {
      const r = await get(LATEST);
      if (r.status !== 200) return;
      answer = JSON.parse(r.body);
    } catch { return; } // offline, refused, not JSON: what was known before stays
    const found = version(answer?.tag_name);
    await keep(found ? { latest: found.join('.'), checked: at, failed: false } : { latest: null });
  }
  const check = () => (asking ??= ask().finally(() => { asking = null; }));

  async function view() {
    if (asking || due(await state())) await check();
    const s = await state(), mine = version(installed), latest = version(s.latest);
    const newer = !!(mine && latest && later(latest, mine));
    const status = newer ? 'newer' : !s.tried ? 'none' : mine && latest && !s.failed ? 'current' : 'unknown';
    const text = latest ? latest.join('.') : null;
    return { installed, weekly: s.weekly === true, latest: text, status, newer, url: newer ? RELEASE + text : null };
  }

  return {
    view,
    setWeekly: async (on) => { await keep({ weekly: on === true }); return view(); },
    checkNow: async () => { await check(); return view(); },
  };
}
