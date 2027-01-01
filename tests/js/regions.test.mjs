// How regions write (frontend/src/regions.json, i18n.js) and how typed numbers are read.
// Run by tests/test_regions.py, also in other time zones, or: node --test tests/js/regions.test.mjs
import { test, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const stubs = {
  './db': `export const kvGet = async (k, d) => globalThis.kept[k] ?? d; export const kvSet = async (k, v) => { globalThis.kept[k] = v; };
    export const getTransactions = async () => globalThis.booked;`,
  './comparisons': 'export const books = async () => ({});',
};
registerHooks({
  resolve: (spec, context, next) => (spec in stubs && context.parentURL?.endsWith('/language.js') ? { url: `stub:${spec}`, shortCircuit: true }
    : next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context)),
  load: (url, context, next) => (url.startsWith('stub:') ? { format: 'module', source: stubs[url.slice(5)], shortCircuit: true }
    : next(url, url.includes('/frontend/') && url.endsWith('.js') ? { ...context, format: 'module' } : context)),
});
const I = await import('../../frontend/src/i18n.js');
const U = await import('../../frontend/src/utils.js');
const DATA = (await import('../../frontend/src/regions.json', { with: { type: 'json' } })).default;
const { region } = await import('../../tools/regions.mjs');
const PHONE = await import('../../frontend/src/local/language.js');
const BEFORE = { de: 'de-DE', en: 'en-GB', fr: 'fr-FR', es: 'es-ES' };
const TAGS = Object.keys(DATA.regions);
const use = (tag) => I.setChoice(tag.slice(0, 2), tag.slice(3));
const device = (language, languages = [language]) => Object.defineProperty(globalThis, 'navigator', { value: { language, languages, userAgent: '' }, configurable: true });
afterEach(() => I.setChoice('en', ''));

test('the patterns are those of the browser', () => {
  // other versions of CLDR differ in details of the newer regions; the four that were there first must fit every one
  const same = process.versions.cldr.split('.')[0] === DATA.cldr;
  for (const tag of same ? TAGS : Object.values(BEFORE)) assert.deepEqual(region(tag), DATA.regions[tag], tag);
});

test('who chose no region sees exactly what the browser wrote before', () => {
  const day = new Date(2026, 2, 5, 9, 8), two = { day: '2-digit', month: '2-digit' }, clock = { hour: '2-digit', minute: '2-digit' };
  const all = { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: 'always' };
  for (const [lang, tag] of Object.entries(BEFORE)) {
    I.setChoice(lang, '');
    for (const v of [0, 0.5, -0.001, 2.675, 1234.5, -1234567.891, 1e15]) {
      assert.equal(I.number(v), new Intl.NumberFormat(tag, all).format(v));
      assert.equal(I.euro(v), new Intl.NumberFormat(tag, { ...all, style: 'currency', currency: 'EUR' }).format(v));
      assert.equal(I.fmtNumber(v, { maximumFractionDigits: 4 }), new Intl.NumberFormat(tag, { maximumFractionDigits: 4 }).format(v));
      assert.equal(I.fmtNumber(v, { style: 'currency', currency: 'JPY' }), new Intl.NumberFormat(tag, { style: 'currency', currency: 'JPY' }).format(v));
    }
    for (const v of [1234567, -45e6]) assert.equal(U.compactEur(v), new Intl.NumberFormat(tag, { style: 'currency', currency: 'EUR', notation: 'compact', maximumFractionDigits: 1 }).format(v));
    assert.equal(U.signedEur(5), `+${I.euro(5)}`);
    for (const [f, o] of Object.entries({ date: { ...two, year: 'numeric' }, short: two, time: clock, full: { ...two, year: 'numeric', ...clock }, moment: { ...two, ...clock },
      weekday: { weekday: 'short', ...two }, weekday_moment: { weekday: 'short', ...two, ...clock } })) {
      // Spanish writes 5/3 even when two digits are asked for; the app always meant 05/03, as the server writes it
      assert.equal(I.date(day, f), new Intl.DateTimeFormat(tag, o).format(day).replace(/(?<![\d:])\d(?![\d:])/g, '0$&'), `${tag} ${f}`);
    }
    for (const o of [{ dateStyle: 'medium', timeStyle: 'medium' }, { month: 'long', year: 'numeric' }]) assert.equal(I.fmtDate(day, o), new Intl.DateTimeFormat(tag, o).format(day));
  }
});

test('what is special in some regions', () => {
  const at = (lang, place, fn) => { I.setChoice(lang, place); return fn().replaceAll('\u00a0', ' '); };
  const euro = () => I.euro(-1234567.5), moment = () => I.date('2026-11-05 14:05', 'full');
  assert.equal(at('de', 'CH', euro), 'EUR-1\u2019234\u2019567.50');
  assert.equal(at('de', 'CH', () => U.signedEur(5)), 'EUR+5.00');
  assert.equal(at('de', 'AT', () => `${I.number(1234.5)} ${euro()}`), '1 234,50 -€ 1.234.567,50');
  assert.equal(at('fr', 'CH', () => `${I.number(1234.5)} ${euro()}`), '1\u2019234,50 -1\u2019234\u2019567.50 €');
  assert.equal(at('fr', 'FR', euro), '-1\u202f234\u202f567,50 €');
  assert.equal(at('en', 'IN', euro), '-€12,34,567.50');
  assert.equal(at('en', 'US', moment), '11/05/2026, 2:05 PM');
  assert.equal(at('en', 'US', () => I.date('2026-11-05 00:05', 'time') + I.date('12:05', 'time')), '12:05 AM12:05 PM');
  assert.equal(at('fr', 'CA', moment), '2026-11-05 14 h 05');
  // another language than that of the region: its figures, the words stay
  assert.equal(at('en', 'DE', () => `${euro()} ${moment()}`), '-1.234.567,50 € 05.11.2026, 14:05');
  assert.equal(at('de', 'US', () => I.t('common.clock', { time: { date: '14:05', f: 'time' } })), '2:05 PM');
  assert.match(at('de', 'US', () => I.fmtDate(new Date(2026, 2, 5), { month: 'long', year: 'numeric' })), /März/);
  assert.equal(at('en', 'XX', () => I.getRegion() + I.number(1.5)), '1.50');
});

test('typed numbers: read as the region writes, never guessed', () => {
  const cases = {
    'de-DE': { '1.500': 1500, '1,5': 1.5, '1.5': 1.5, '1.234.567,89': 1234567.89, '1 500': 1500, '0.500': 0.5, '1234.567': 1234.567, ',5': 0.5, '-3,5': -3.5, '\u22122': -2, '5,': 5, '1.5.0': null, '1,50.3': null, '1,2,3': null, '1.50.000': null },
    'de-AT': { '1.500': 1500, '1 500,5': 1500.5, '1,500': 1.5 },
    'de-CH': { "1'500.50": 1500.5, '1\u2019500': 1500, '1.500': 1.5, '1,5': 1.5, '1,500': null, '1.234,5': null },
    'fr-CH': { '1.500': 1.5, '1,500': 1.5, "1'500,25": 1500.25, '1.500,2': null },
    'fr-FR': { '1\u202f500,5': 1500.5, '1.5': 1.5, '1.500': null, '1 5': null },
    'en-US': { '1,500': 1500, '1.500': 1.5, '1,234,567.8': 1234567.8, '1,50': 1.5, '1,50.3': null, '1.5.0': null, '1.500,5': null },
    'en-IN': { '12,34,567.5': 1234567.5, '1,234,567': 1234567, '1,23,45': null, '123,45,678': null },
  };
  for (const [tag, all] of Object.entries(cases)) {
    use(tag);
    for (const [text, n] of Object.entries(all)) assert.equal(I.readNumber(text), n, `${tag} ${text}`);
  }
  for (const text of ['', ' ', null, undefined, '-', '.', ',', 'abc', '5 €', '1e5', 'NaN', 'Infinity', '0x10', '1\n2', '--5', '9'.repeat(16), '9'.repeat(400)]) assert.equal(I.readNumber(text), null, String(text));
});

test('the field says how it read what could mean two things', () => {
  use('de-DE');
  assert.deepEqual(['1.500', '1.5', '1500', '1,50', '5,', '', '-', '1.5.0', '1,50.3', '0.0000001'].map(I.readAs), ['1500', '1,5', '', '', '', '', '', null, null, '0,0000001']);
  use('en-US');
  assert.deepEqual(['1,500', '1.500', '1,50'].map(I.readAs), ['1500', '', '1.5']);
  assert.deepEqual([null, undefined, '', NaN, 0].map(I.typedNumber), ['', '', '', '', '0']);
});

test('written and read again it is the same number, everywhere', () => {
  for (const tag of TAGS) {
    use(tag);
    for (const v of [0, 0.01, 1.5, -2.25, 999, 1000, 1500, 12345.67, 123456.78, -1234567.89, 98765432.1, 999999999999.99]) {
      assert.equal(I.readNumber(I.number(v)), v, `${tag} ${I.number(v)}`);
      assert.equal(I.readNumber(I.typedNumber(v)), v, `${tag} ${I.typedNumber(v)}`);
      const amount = I.money(Math.abs(v), 'XXX').replace('XXX', '');
      assert.equal(I.readNumber(amount), Math.abs(v), `${tag} ${amount}`);
      if (v) assert.equal(I.readAs(I.typedNumber(v)), '');
    }
    for (const v of [1.234, 0.1 + 0.2, 1e-7, 123456789.123456]) assert.equal(I.readNumber(I.typedNumber(v)), v, `${tag} ${v}`);
  }
});

test('the country of the device', () => {
  const found = [['de-AT'], ['de', ['de', 'en-US', 'de-CH']], ['de', ['de', 'en-US']], ['zh-Hans-CN'], ['en-SE'], ['es-419'], ['']].map((x) => { device(...x); return I.deviceRegion(); });
  assert.deepEqual(found, ['AT', 'CH', '', '', '', '', '']);
  device('de-AT');
  I.setChoice('auto', 'auto');
  assert.equal(I.euro(5), '€\u00a05,00');
  I.setChoice('auto', '');
  assert.equal(I.euro(5), '5,00\u00a0€');
});

test('the phone: who used the app keeps the form, new ones follow the device', async () => {
  const first = async (kept, booked) => { Object.assign(globalThis, { kept, booked }); return PHONE.settings(); };
  assert.equal((await first({ language: { choice: 'en', seen: 'en' } }, [])).region, '');
  assert.equal((await first({}, [{}])).region, '');
  assert.equal((await first({}, [])).region, 'auto');
  assert.equal((await PHONE.save({ region: 'CH', region_seen: 'AT' })).region, 'CH');
  assert.deepEqual(await PHONE.save({ seen: 'de', region: 'XX' }), { choice: 'auto', seen: 'de', region: 'CH', region_seen: 'AT' });
  await PHONE.start();
  assert.equal(I.getRegion(), 'CH');
});

test('clocks: the change to summer time, and German times elsewhere', () => {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  use('en-US');
  const text = (iso) => I.date(new Date(iso), 'full').replaceAll('\u00a0', ' '), round = (iso) => I.germanTime('sim.at_time', '12:00', new Date(iso)).replaceAll('\u00a0', ' ');
  if (zone === 'Europe/Berlin') {
    assert.deepEqual(['2026-03-29T00:59Z', '2026-03-29T01:00Z', '2026-10-25T00:59Z', '2026-10-25T01:00Z'].map(text),
      ['03/29/2026, 1:59 AM', '03/29/2026, 3:00 AM', '10/25/2026, 2:59 AM', '10/25/2026, 2:00 AM']);
    assert.equal(round('2026-07-01T10:00Z'), 'at 12:00 PM');
  }
  if (zone === 'America/New_York') assert.equal(round('2026-07-01T10:00Z'), 'at 12:00 PM (German time)');
  // Tunis is an hour behind in summer only
  if (zone === 'Africa/Tunis') assert.deepEqual(['2026-01-15T10:00Z', '2026-07-01T10:00Z'].map(round), ['at 12:00 PM', 'at 12:00 PM (German time)']);
  // a bare day stays that day, also where midnight does not exist
  for (const d of ['2026-03-29', '29.03.2026', '2026-09-06']) assert.equal(I.date(d).slice(3, 5), d === '2026-09-06' ? '06' : '29');
});
