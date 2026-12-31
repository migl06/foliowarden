// Run by tests/test_phone_views.py: Yahoo's answers on stdin, what the phone makes of them on stdout.
import { registerHooks } from 'node:module';
import { readFileSync } from 'node:fs';
import { text } from 'node:stream/consumers';

const input = JSON.parse(await text(process.stdin));
globalThis.fake = input;
const stubs = {
  './yahoo': `
    export const raw = (v) => (v && typeof v === "object" && "raw" in v ? v.raw : v ?? null);
    const need = (v) => { if (v == null) throw new Error("offline"); return v; };
    export const chart = async (s, range, interval) => need(fake.charts?.[s + " " + interval] ?? fake.charts?.[s]);
    export const history = async (s) => need(fake.history?.[s]);
    export const quote = async (s) => need(fake.quotes?.[s]);
    export const summary = async (s) => need(fake.summaries?.[s]);
    export const search = async () => fake.search ?? [];
    export const screener = async () => need(fake.screener);
    export const eurRate = async (c) => fake.rates?.[c] ?? 1;`,
  './db': 'export const kvGet = async (k, d) => (k === "symmap" ? fake.symmap ?? {} : d); export const kvSet = async () => {}; export const kvUpdate = async () => {}; export const getPositions = async () => []; export const getTransactions = async () => []; export const updatePositionPrices = async () => {}; export const getSettings = async () => ({}); export const getSetting = async (k, d) => d; export const setSetting = async () => {};',
  './net': 'export const httpGet = async () => null; export const getJson = async () => null;',
  './fx': 'export const iso = (d) => d; export const rates = async () => ({ latest: () => null });',
  './local/net': 'export const Native = { saveFile: async (f) => { if (fake.full) throw new Error("full"); fake.saved = f; } };',
  './dialog': 'export const confirmDialog = async (m) => { fake.said = m; };',
  './stats': 'export const getStats = async () => null;',
  '../i18n': 'export const t = (k) => k; export const msg = (k) => k;',
  './i18n': 'export const t = (k) => k; export const euro = String; export const number = String; export const percent = String; export const date = String; export const fmtNumber = String; export const fmtDate = String; export const inCurrency = String; export const money = String;',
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

const out = {};
if (input.run === 'hot') {
  const { hotStocks } = await import('../../frontend/src/local/market.js');
  out.hot = await hotStocks();
} else if (input.run === 'stock') {
  const { stockAnalysis, searchStocks } = await import('../../frontend/src/local/market.js');
  out.stock = await stockAnalysis(input.ask, input.period);
  out.search = await searchStocks('x');
} else if (input.run === 'line') {
  const { benchmarkLine } = await import('../../frontend/src/local/compare.js');
  out.lines = [];
  for (const [source, range, now] of input.lines) out.lines.push(await benchmarkLine(source, range, null, now).catch((e) => ({ error: e.message })));
} else {
  globalThis.window = { Capacitor: { isNativePlatform: () => true } };
  const { downloadCsv } = await import('../../frontend/src/utils.js');
  await downloadCsv('a.csv', [['x', 'y"z'], [null, 0]]);
  out.saved = fake.saved ?? null;
  out.said = fake.said;
}
console.log(JSON.stringify(out));
