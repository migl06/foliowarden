// Run by tests/test_surprise.py: days and live cases on stdin, the phone's occasions for each on stdout.
import { registerHooks } from 'node:module';
import { text } from 'node:stream/consumers';

const stubs = {
  './db': 'export const getSettings = async () => ({}); export const setSetting = async () => {};',
  './portfolio': 'export const portfolioIntraday = async () => ({ points: [] }); export const portfolioHistory = async () => ({ points: [] }); export const pricedShare = () => 1;',
  './backup': 'export const autoSync = async () => null;',
};
registerHooks({
  resolve(spec, context, next) {
    if (spec in stubs) return { url: `stub:${spec}`, shortCircuit: true };
    return next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: stubs[url.slice(5)], shortCircuit: true };
    return next(url, url.includes('/frontend/') ? { ...context, format: 'module' } : context);
  },
});

const { occasions, todayOccasions, dayRanges } = await import('../../frontend/src/local/surprise.js');
const { days = [], live = [] } = JSON.parse(await text(process.stdin));
console.log(JSON.stringify({
  days: days.map(([points, today]) => occasions(points, today)),
  live: live.map(([points, intraday, today]) => { const { series, ranges } = dayRanges(intraday, today); return todayOccasions(points, series, ranges, today); }),
}));
