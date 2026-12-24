// Start-up tasks for the on-device engine.
import { scheduleBackground, STATE as BROKERS } from './sync';
import { autoSync, syncState } from './backup';
import { isStale } from './stats';
import { runBacktest } from './backtest';
import { getPositions } from './db';
import { isNative } from './net';
import { migrate, config, askPermission } from './notify';

const brokerBusy = () => Object.values(BROKERS).some((s) => ['connecting', 'waiting_for_2fa', 'fetching'].includes(s.status));

let shownImport = null;   // newest import the screen has loaded

/** Fetch news from the paired PC; tell the screen if data arrived, also data the background worker imported meanwhile. */
async function phoneSync(reason) {
  await autoSync(reason, { busy: brokerBusy });
  const at = (await syncState()).imported_at || 0;
  const imported = shownImport != null && at > shownImport;
  shownImport = at;
  window.dispatchEvent(new CustomEvent('depot:sync', { detail: { imported } }));
}

export function startLocalServices() {
  if (isNative) {
    syncState().then((s) => { shownImport = s.imported_at || 0; return phoneSync('open'); }).catch(() => {});
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') phoneSync('resume').catch(() => {}); });
  }
  // everything off on the first start; the permission is only asked for by someone who wants system notifications
  migrate().catch(() => {}).then(async () => {
    scheduleBackground();
    if (isNative && Object.values(await config()).some((k) => k.on && k.system)) await askPermission();
  });
  // keep the backtest fresh (weekly), but not while the user is busy starting the app
  setTimeout(async () => {
    if (await isStale(7)) {
      const extra = (await getPositions()).map((p) => p.symbol).filter((s) => s && !/^(IE|LU)/.test(s));
      runBacktest(extra).catch(() => {});
    }
  }, 60000);
}
