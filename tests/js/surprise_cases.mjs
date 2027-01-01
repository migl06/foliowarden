// Run by tests/test_surprise.py: days and live cases on stdin, the phone's occasions for each on stdout.
import { registerHooks } from 'node:module';
import { text } from 'node:stream/consumers';

const input = JSON.parse(await text(process.stdin));
const { days = [], live = [], sim = null, claims = null } = input;
globalThis.fake = { settings: {}, ...claims };
const stubs = {
  './db': 'export const getSettings = async () => fake.settings; export const setSetting = async (k, v) => { fake.settings[k] = v; }; export const kvGet = async (k, d) => (k === "sim_snapshot" ? fake.snapshot : fake[k] ?? d); export const kvUpdate = async (k, d, fn) => (fake[k] = await fn(fake[k] ?? d)); export const getPositions = async () => []; export const getTransactions = async () => []; export const getSetting = async (k, d) => fake.settings[k] ?? d; export const kvSet = async () => {};',
  './portfolio': 'export const portfolioIntraday = async () => ({ points: [] }); export const portfolioHistory = async () => ({ points: [] }); export const pricedShare = () => 1; export const symbolCloses = async (s) => ({ closes: fake.closes[s], splits: [] }); export const symbolBars = async () => []; export const courseFresh = () => true;',
  './fx': 'export const iso = (d) => d; export const rates = async () => ({ latest: () => null });',
  './backup': 'export const autoSync = async () => null;',
};
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs) return { url: `stub:${spec}`, shortCircuit: true };
    return next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    return next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context);
  },
});

const { occasions, todayOccasions, dayRanges, claim, events } = await import('../../frontend/src/local/surprise.js');
const Sim = await import('../../frontend/src/local/surpriseSim.js');
const claimed = [];
for (const depot of claims?.depots || []) claimed.push(await claim(depot));
console.log(JSON.stringify({
  claimed,
  events: claims ? await events() : null,
  sim: sim && { daily: Sim.daily(sim.basis, sim.closes, sim.splits, sim.today), intraday: Sim.intraday(sim.basis, sim.bars, sim.closes, sim.splits, sim.today) },
  days: days.map(([points, today]) => occasions(points, today)),
  live: live.map(([points, intraday, today]) => { const { series, ranges } = dayRanges(intraday, today); return todayOccasions(points, series, ranges, today); }),
}));
