// Writes frontend/src/regions.json: how each region writes numbers, amounts, dates and times, as CLDR has it (through Intl).
// A new region: add its tag below, then: node tools/regions.mjs. Two tags of one country: the first one also serves other languages.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const TAGS = ['de-DE', 'de-AT', 'de-CH', 'en-GB', 'en-US', 'en-IE', 'en-IN', 'en-CA', 'en-AU', 'fr-FR', 'fr-CH', 'fr-BE', 'fr-CA', 'es-ES', 'es-MX'];
const SRC = new URL('../frontend/src/', import.meta.url);
const plain = (s) => s.replace(/[\u00a0\u202f]/g, ' ');
// CLDR 48 has the typewriter apostrophe for Switzerland, earlier ones and Swiss typesetting the curly one
const group = (s) => s.replace("'", '\u2019');
const parts = (f, v) => Object.fromEntries(f.formatToParts(v).map((p) => [p.type, p.value]));

export function region(tag) {
  const number = parts(new Intl.NumberFormat(tag, { useGrouping: 'always', minimumFractionDigits: 2 }), 12345678.5);
  const amount = (ccy, v = 5, more) => new Intl.NumberFormat(tag, { style: 'currency', currency: ccy, useGrouping: 'always', ...more }).formatToParts(v);
  const euros = Object.fromEntries(amount('EUR', 1234567.5).map((p) => [p.type, p.value]));
  const pattern = (ccy) => plain(amount(ccy).map((p) => (p.type === 'integer' ? '{n}' : ['decimal', 'fraction'].includes(p.type) ? '' : p.value)).join(''));
  const { currencies } = JSON.parse(readFileSync(new URL('currencies.json', SRC), 'utf8'));
  const all = Object.fromEntries(['EUR', ...Object.keys(currencies)].map((c) => [c, pattern(c)]));
  const other = pattern('XTS').replace(/XTS|¤/, '{c}');   // a code for tests, never with a sign of its own
  const day = new Date(2031, 10, 25, 9, 8), date = { day: '2-digit', month: '2-digit' };
  const text = (o, d = day) => new Intl.DateTimeFormat(tag, o).formatToParts(d);
  const holes = { day: '{dd}', month: '{mm}', year: '{yyyy}', weekday: '{weekday}' };
  const fill = (ps) => plain(ps.map((p) => holes[p.type] ?? p.value).join(''));
  const half = new Intl.DateTimeFormat(tag, { hour: 'numeric' }).resolvedOptions().hour12;
  const clock = (d) => text({ hour: half ? 'numeric' : '2-digit', minute: '2-digit' }, d);
  const ap = (h) => plain(clock(new Date(2031, 10, 25, h, 8)).find((p) => p.type === 'dayPeriod')?.value ?? '');
  const full = text({ ...date, year: 'numeric', hour: '2-digit', minute: '2-digit' }), from = full.findIndex((p) => p.type === 'hour');
  const named = text({ weekday: 'short', ...date });
  return {
    decimal: number.decimal, group: group(number.group),
    ...(euros.decimal !== number.decimal || euros.group !== number.group ? { money_decimal: euros.decimal, money_group: group(euros.group) } : {}),
    ...(/^1.23.45/.test(new Intl.NumberFormat(tag).format(12345678)) ? { lakh: true } : {}),       // 1,23,45,678
    // the sign stands before the number and not before the currency: CHF-5.00
    ...(amount('EUR', -5)[0].type === 'currency' ? { sign: 'number' } : {}),
    percent: plain(new Intl.NumberFormat(tag, { style: 'percent' }).format(0.05)).replace('5', '{n}'),
    money: { other, ...Object.fromEntries(Object.entries(all).filter(([c, p]) => p !== other.replace('{c}', c))) },
    date: fill(text({ ...date, year: 'numeric' })), date_short: fill(text(date)), date_time: `{date}${plain(full[from - 1].value)}{time}`,
    weekday: `{weekday}${plain(named[named.findIndex((p) => p.type === 'weekday') + 1].value)}{date}`,
    time: plain(clock(day).map((p) => ({ hour: half ? '{h}' : '{hh}', minute: '{min}', dayPeriod: '{ap}' })[p.type] ?? p.value).join('')),
    ...(half ? { am: ap(9), pm: ap(21) } : {}),
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const out = TAGS.map((t) => `    ${JSON.stringify(t)}: ${JSON.stringify(region(t))}`).join(',\n');
  writeFileSync(new URL('regions.json', SRC), `{\n  "cldr": ${JSON.stringify(process.versions.cldr.split('.')[0])},\n  "regions": {\n${out}\n  }\n}\n`);
}
