// Entry point when Android's background worker loads index.html?bg=1 in a headless WebView.
import { run, nextRun } from './advisor';

export async function runBackgroundJob() {
  const log = (m) => window.DepotBg?.log(String(m));
  try {
    log('analysis start');
    const r = await run('scheduled');
    log(`analysis done ${JSON.stringify(r.run)}`);
  } catch (e) {
    log(`analysis failed: ${e?.message || e}`);
  }
  let next = null;
  try { next = await nextRun(new Date()); } catch { /* keep default */ }
  window.DepotBg.done(next ? next.getTime() : Date.now() + 2 * 3600e3);
}
