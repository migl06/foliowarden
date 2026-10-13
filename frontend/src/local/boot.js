// Start-up tasks for the on-device engine.
import { scheduleBackground } from './sync';
import { isStale } from './stats';
import { runBacktest } from './backtest';
import { getPositions } from './db';
import { Native, isNative } from './net';

export function startLocalServices() {
  scheduleBackground();
  if (isNative) Native.requestNotificationPermission().catch(() => {});
  // keep the backtest fresh (weekly), but not while the user is busy starting the app
  setTimeout(async () => {
    if (await isStale(7)) {
      const extra = (await getPositions()).map((p) => p.symbol).filter((s) => s && !/^(IE|LU)/.test(s));
      runBacktest(extra).catch(() => {});
    }
  }, 60000);
}
