// Entry point when Android's background worker loads index.html?bg=1 in a headless WebView (every ~15 min).
// Cheap tasks run every time (quotes, own alarms, widget); the full analysis only when it is due.
import { run, nextRun, checkRules } from './advisor';
import { updateAllQuotes } from './market';
import { refreshWidget } from './widget';

// WorkManager wakes up every ~15 min; ask for slightly less so a slightly early wake-up isn't skipped
export const BG_INTERVAL_MS = 14 * 60e3;

// Tradegate (the quote source) trades Mon-Fri 8-22 h: outside that, prices can't change
const marketOpen = (d) => { const wd = d.getDay(), m = d.getHours() * 60 + d.getMinutes(); return wd >= 1 && wd <= 5 && m >= 7 * 60 + 58 && m <= 22 * 60 + 5; };
function nextMarketOpen(from) {
  const d = new Date(from);
  if (d.getHours() >= 8) d.setDate(d.getDate() + 1);
  d.setHours(8, 0, 0, 0);
  while (!marketOpen(d)) d.setDate(d.getDate() + 1);
  return d.getTime();
}

/** Next run: every ~15 min while trading; at night / on weekends only when the scheduled analysis is due. */
export async function nextBackgroundRun(now = new Date()) {
  let next = now.getTime() + BG_INTERVAL_MS;
  if (!marketOpen(new Date(next))) next = nextMarketOpen(next);
  try { const n = await nextRun(now); if (n) next = Math.min(next, n.getTime()); } catch { /* keep default */ }
  return next;
}

export async function runBackgroundJob() {
  const log = (m) => window.DepotBg?.log(String(m));
  const now = new Date();
  try {
    const due = await nextRun(now);
    if (due && due.getTime() <= now.getTime() + 60e3) {
      log('analysis start');
      const r = await run('scheduled');
      log(`analysis done ${JSON.stringify(r.run)}`);
    } else {
      const q = await updateAllQuotes();
      log(`quotes ${q.length}`);
    }
  } catch (e) {
    log(`analysis failed: ${e?.message || e}`);
  }
  try { const f = await checkRules(); if (f.length) log(`alarms fired: ${f.length}`); } catch (e) { log(`alarms failed: ${e?.message || e}`); }
  await refreshWidget();
  window.DepotBg.done(await nextBackgroundRun(new Date()));
}
