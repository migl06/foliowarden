// The dashboards that still wait for the server. A failed send is repeated with a growing pause, a newer change replaces the
// older one, and content the server refuses is given up.
import { send } from './send.js';

const PAUSES = [2, 5, 15, 30, 60, 120];   // seconds
const REFUSED = new Set([400, 413, 422]);
const KEEPALIVE = 60000;   // browsers allow up to 64 KB while a page is closed

export function boardSaver(tell, post = send) {
  const waiting = new Map();   // depot -> dashboards
  const running = new Map();   // depot -> { list, done }
  const failed = new Set();
  const refused = new Map();   // depot -> the server's words
  let held = null, timer = null, tries = 0;

  const report = () => tell({ failing: failed.size > 0, refused: [...refused.values()][0] || null });

  const start = (depot, list) => {
    const body = JSON.stringify({ depot, dashboards: list });
    const run = { list };
    running.set(depot, run);
    const current = () => waiting.get(depot) === list;
    run.done = post('/api/dashboards', body, { keepalive: body.length < KEEPALIVE }).then(() => {
      if (current()) waiting.delete(depot);
      failed.delete(depot);
      refused.delete(depot);
      if (!failed.size) tries = 0;
    }, (e) => {
      if (!REFUSED.has(e.status)) {
        if (waiting.has(depot)) failed.add(depot);   // not if a newer one has arrived meanwhile
      } else if (current()) {
        waiting.delete(depot);
        failed.delete(depot);
        refused.set(depot, e.message);
      }
    }).then(() => {
      if (running.get(depot) === run) running.delete(depot);
      report();
      // changed while this one was under way: the newer one follows at once
      if (waiting.has(depot) && !current() && depot !== held && !running.has(depot)) return start(depot, waiting.get(depot));
      retry();
      return undefined;
    });
    return run.done;
  };

  const retry = () => {
    if (timer || !failed.size) return;
    timer = setTimeout(() => { timer = null; flush(); }, PAUSES[Math.min(tries++, PAUSES.length - 1)] * 1000);
  };

  /** Sends what waits. One request per depot at a time, so that an older one cannot arrive last. `all`: the page is closing or
      locking, so everything goes out now, also what is being edited or has a request under way. */
  function flush(all = false) {
    const sent = [];
    for (const [depot, list] of waiting) {
      const run = running.get(depot);
      if (run && (!all || run.list === list)) sent.push(run.done);
      else if (all || depot !== held) sent.push(start(depot, list));
    }
    return Promise.all(sent);
  }

  return {
    flush,
    change(depot, list) {
      waiting.set(depot, list);
      clearTimeout(timer);
      timer = null;
      tries = 0;
      if (depot === held) retry();   // the others go on while this one is edited
    },
    /** The depot being edited is only stored once that ends. */
    hold(depot) { held = depot; },
    waits: (depot) => waiting.has(depot),
  };
}
