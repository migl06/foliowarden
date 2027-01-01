// Backtest statistics: computed on the device (backtest.js); until then the values computed on the PC are used.
import { kvGet, kvSet } from './db';
import staticData from './staticData.json' with { type: 'json' };

let cache = null;

export async function getStats() {
  if (cache) return cache;
  const own = await kvGet('backtest_stats');
  cache = own?.generated_at ? own : { ...staticData.BACKTEST_SEED, seeded: true };
  return cache;
}

export async function setStats(stats) {
  cache = stats;
  await kvSet('backtest_stats', stats);
}

export async function isStale(days = 7) {
  const s = await getStats();
  if (s.seeded || !s.generated_at) return true;
  return (Date.now() - new Date(s.generated_at).getTime()) / 864e5 >= days;
}

export const swingStatusStats = async (status) => (await getStats()).swing_status?.[status] || null;
