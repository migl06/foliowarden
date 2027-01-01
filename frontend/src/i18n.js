// Texts, numbers and dates in the language of the app (port: backend/i18n.py - keep both in sync).
// The texts are in locales/<language>.json, one flat key each; how to use them is described in docs/translating.md.
//
//   t('kpi.today')                      the text, now
//   t('x.days', { n: 3 })               {n} is filled in; a text with "one" and "other" is chosen by n
//   msg('x.days', { n: 3 })             the same as data {k, v}, for texts that are stored or shown later: tx() turns it into text
// Values may be typed, so that they are formatted when shown: {n, d, s}, {eur, d, s}, {n, c, d, s} (c: a currency), {pct, d, s}, {date, f}, {term: [kind, name]} or another msg().
// A text missing in the language appears in English, never as its key. Where Windows needs other words there is a second text,
// <key>.windows; only raw() chooses.
import { LOCALES } from './locales/index.js';
import appName from './appname.json' with { type: 'json' };
import { REGIONS } from './regions.js';
import CURRENCIES from './currencies.json' with { type: 'json' };

// Only on a computer do the two differ, never on the phone. The server says in the page which one it runs on; without it (the dev
// server) the browser tells, which runs on the same computer.
const SERVER = globalThis.document?.querySelector?.('meta[name="app-system"]')?.content;
export const WINDOWS = SERVER ? SERVER === 'windows' : typeof navigator !== 'undefined' && /\bWindows NT\b/.test(navigator.userAgent);

export const APP = appName.name;   // the visible name; texts say {app}

export const FALLBACK = 'en';
// what this browser showed last, so that the first picture is right (storage.js leaves both here)
const CACHE = 'depot.language', REGION_CACHE = 'depot.region';
const store = typeof localStorage === 'undefined' ? null : localStorage;

let lang = FALLBACK;
let choice = 'auto';              // 'auto' or a language
let region = '';                  // 'auto', a country (AT) or '': as the language always wrote, for who used the app before there was a choice
const listeners = new Set();
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const getLang = () => lang;
export const getChoice = () => choice;
export const getRegion = () => region;
/** Changes with everything a shown text depends on. */
export const getShown = () => `${lang} ${formsTag()}`;
export const languages = () => Object.entries(LOCALES).map(([code, l]) => [code, l._meta.name]);

/** 'de-AT' -> 'de'; anything unknown -> English. */
export function offered(tag) {
  const code = String(tag || '').toLowerCase().split(/[-_]/)[0];
  return Object.hasOwn(LOCALES, code) ? code : FALLBACK;
}
const system = () => offered(typeof navigator === 'undefined' ? '' : navigator.language);
export const resolve = (c) => (Object.hasOwn(LOCALES, c) ? c : system());

export const regions = () => [...new Set(Object.keys(REGIONS).map((tag) => tag.slice(3)))];
const country = (c) => (regions().includes(c) ? c : '');
/** The country this device is set to: of its first language that names one ("de" is followed by "de-AT"); '' for one without formats of its own. */
export function deviceRegion() {
  if (typeof navigator === 'undefined') return '';
  const tags = [navigator.language, ...(navigator.languages || [])].map(String), spoken = tags[0].split(/[-_]/)[0];
  const named = tags.filter((x) => x.split(/[-_]/)[0] === spoken).map((x) => /[-_]([A-Za-z]{2})\b/.exec(x)?.[1].toUpperCase()).find(Boolean);
  return country(named);
}
/** The country whose forms the language writes without a region. */
export const languageRegion = () => LOCALES[lang]._meta.locale.slice(3);
const regionChoice = (r) => (r === 'auto' ? r : country(r));
const where = () => (region === 'auto' ? deviceRegion() : region);
/** de + AT: de-AT. A country without this language (en + DE) writes as its first one does. */
function formsTag() {
  const own = LOCALES[lang]._meta.locale, at = where();
  return !at ? own : Object.hasOwn(REGIONS, `${lang}-${at}`) ? `${lang}-${at}` : Object.keys(REGIONS).find((tag) => tag.endsWith(at)) || own;
}
const forms = () => REGIONS[formsTag()];
/** Is it the form the language had before there were regions? Finished German texts may then stay as they are. */
export const plainForms = () => formsTag() === LOCALES[lang]._meta.locale;

export function setChoice(c, r = region) {
  const before = getShown();
  choice = Object.hasOwn(LOCALES, c) ? c : 'auto';
  region = regionChoice(r);
  const next = resolve(choice);
  try { store?.setItem(CACHE, next); store?.setItem(REGION_CACHE, region); } catch { /* private mode */ }
  if (typeof document !== 'undefined') document.documentElement.lang = next;
  lang = next;
  if (getShown() !== before) listeners.forEach((fn) => fn());
}

let sending = Promise.resolve();      // one after the other: of two quick choices the last one counts
const post = (body) => {
  const now = sending.then(() => fetch('/api/language', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }));
  sending = now.catch(() => {});
  return now;
};

/** Before the first render. Waits only if this browser has not shown the app yet; a different choice arrives a moment later. */
export async function startLanguage() {
  let known = null;
  try { known = store?.getItem(CACHE); region = regionChoice(store?.getItem(REGION_CACHE)); } catch { /* private mode */ }
  lang = known ? offered(known) : system();
  if (typeof document !== 'undefined') document.documentElement.lang = lang;
  const ask = (async () => {
    const res = await fetch('/api/language', { signal: AbortSignal.timeout(3000) });
    if (!res.ok) return;
    const s = await res.json();
    setChoice(s.choice, s.region);
    // notifications and texts made without a window use the language and the region the interface found
    if (s.seen !== lang || (s.region_seen || '') !== deviceRegion()) await post({ seen: lang, region_seen: deviceRegion() });
  })().catch(() => { /* no server: the language of the system */ });
  if (!known) await ask;
}

/** Takes effect at once; the caller reloads what the server had already put into words. */
export async function setLanguage(c) {
  const res = await post({ choice: c, seen: resolve(c) });
  if (!res.ok) throw new Error(t('common.failed'));
  setChoice(c);
}

/** Only how numbers, amounts, dates and times are written; never the currency, the tax country or a text. */
export async function setRegion(r) {
  const res = await post({ region: r, region_seen: deviceRegion() });
  if (!res.ok) throw new Error(t('common.failed'));
  setChoice(choice, r);
}

/* ---------- numbers and dates ---------- */
// The patterns are in regions.json, the same for server and widgets. Intl only rounds, groups and knows the names of months and days.
const formats = new Map();
function format(kind, tag, opts) {
  const key = `${tag}|${kind}|${JSON.stringify(opts)}`;
  let f = formats.get(key);
  if (!f) formats.set(key, f = new Intl[kind](tag, opts));
  return f;
}
/** For Intl: the words of the language, the habits of the region. */
export const locale = () => { const at = where(); return at ? `${lang}-${at}` : LOCALES[lang]._meta.locale; };
const hard = (s) => s.replaceAll(' ', '\u00a0');
function written(f, v, decimal, group) {
  return f.formatToParts(v).map((p) => (p.type === 'decimal' ? decimal : p.type === 'group' ? group : p.type === 'minusSign' ? '-' : p.value)).join('');
}
/** With a unit or a word ("1,2 Mio."), or with other places than number(). */
export function fmtNumber(v, opts = {}) {
  const r = forms(), money = opts.style === 'currency';
  return written(format('NumberFormat', opts.style || opts.notation ? locale() : formsTag(), opts), v,
    (money && r.money_decimal) || r.decimal, (money && r.money_group) || r.group);
}
/** A date with names in it ("5 March 2026"); everything in figures alone: date(). */
export function fmtDate(v, opts) {
  const clock = opts.hour || opts.timeStyle;
  return format('DateTimeFormat', locale(), clock ? { ...opts, hourCycle: forms().am ? 'h12' : 'h23' } : opts).format(v);   // i18n-ok
}
// Spanish would leave out the separator in four-digit numbers, the backend does not
const digits = (d) => ({ minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always' });
export const number = (v, d = 2) => fmtNumber(v, digits(d));
const amount = (v, d) => written(format('NumberFormat', formsTag(), digits(d)), v, forms().money_decimal || forms().decimal, forms().money_group || forms().group);   // i18n-ok
export const euro = (v, d = 2, sign = '') => {
  const text = amount(v, d), below = text.startsWith('-');
  return inCurrency(below ? text.slice(1) : text, 'EUR', below ? '-' : sign);
};
/** How amounts of a currency are written, also for the widgets: its pattern and its places. */
export function moneyFormat(ccy) {
  const patterns = forms().money;
  return { pattern: patterns[ccy] ?? patterns.other.replace('{c}', ccy), digits: CURRENCIES.currencies[ccy]?.digits ?? 2 };
}
/** The region as the widgets need it, see Forms.java. */
export const widgetForms = () => ({ ...forms(), money: undefined });
/** A finished number without a sign, in the currency. The sign stands before it: -CHF 5.00, in Switzerland before the number: CHF-5.00 */
export const inCurrency = (text, ccy, sign = '') => {
  const { pattern } = moneyFormat(ccy);
  return sign && forms().sign ? hard(pattern.replace(/ ?\{n\}/, '{n}')).replace('{n}', sign + text) : sign + hard(pattern).replace('{n}', text);
};
/** The sign alone, for headings and switches: € or what the region writes for the currency. */
export const currencySign = (ccy = 'EUR') => (ccy === 'EUR' ? '€' : moneyFormat(ccy).pattern.replace('{n}', '').trim());
/** An amount that is in `ccy` already (local/fx.js). d counts as for euro: a currency without cents shows two digits less. */
export function money(v, ccy, d = 2, sign = false) {
  if (ccy === 'EUR') return euro(v, d, sign && v > 0 ? '+' : '');
  const text = amount(Math.abs(v), Math.max(0, d - 2 + moneyFormat(ccy).digits));
  return inCurrency(text, ccy, !/[1-9]/.test(text) ? '' : v < 0 ? '-' : sign ? '+' : '');
}
/** "12,3 %" in German, "12.3%" in English; also for a number that is text already. */
export const percent = (v, d = 2) => forms().percent.replace('{n}', typeof v === 'string' ? v : number(v, d));
/** Gives every percent figure in a finished German text two places, for the patterns that translate such texts
    (they expect a dot, German shows a comma). */
export const twoPlaces = (text) => text.replace(/(\d+(?:[.,]\d+)?)(?= %)/g, (n) => {
  const out = Number(n.replace(',', '.')).toFixed(2);
  return lang === 'de' ? out.replace('.', ',') : out;
});
/** How a date is written: pattern of regions.json, and whether the day of the week stands before it. */
const DATES = { date: ['date'], short: ['date_short'], time: ['time'], full: ['date', 'time'], moment: ['date_short', 'time'],
  weekday: ['date_short', null, true], weekday_moment: ['date_short', 'time', true] };
/** A day (2026-11-05 or 05.11.2026) stays that day in every time zone. */
export function toDate(v) {
  if (v instanceof Date || typeof v === 'number') return new Date(v);
  const s = String(v ?? '');
  const de = /^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:,? (\d{2}):(\d{2}))?/.exec(s);
  if (de) return new Date(+de[3], +de[2] - 1, +de[1], +(de[4] || 0), +(de[5] || 0));
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  return iso ? new Date(+iso[1], +iso[2] - 1, +iso[3]) : new Date(s);
}
const two = (n) => String(n).padStart(2, '0');
/** f: a name of DATES. With 'time' also a bare 14:05. */
export function date(v, f = 'date') {
  const bare = f === 'time' && /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(v), d = bare ? new Date(2000, 0, 1, +bare[1], +bare[2]) : toDate(v), r = forms();
  if (Number.isNaN(d.getTime())) return String(v ?? '');
  const h = d.getHours();
  const fill = (name) => r[name].replace('{dd}', two(d.getDate())).replace('{mm}', two(d.getMonth() + 1)).replace('{yyyy}', d.getFullYear())
    .replace('{hh}', two(h)).replace('{h}', h % 12 || 12).replace('{min}', two(d.getMinutes())).replace('{ap}', h < 12 ? r.am : r.pm);
  const [day, clock, named] = DATES[f] || DATES.date, time = clock && hard(fill(clock));
  let text = day === 'time' ? hard(fill(day)) : fill(day);
  if (named) {
    const word = format('DateTimeFormat', locale(), { weekday: 'short', day: '2-digit', month: '2-digit' }).formatToParts(d).find((p) => p.type === 'weekday').value;
    text = r.weekday.replace('{weekday}', word).replace('{date}', text);
  }
  return time ? r.date_time.replace('{date}', text).replace('{time}', time) : text;
}

/** Is it another time on this device than in Germany, whose exchange hours and rounds the app names? At the moment `at`: not every country changes its clocks. */
export function awayFromGermany(at = new Date()) {
  const clock = (timeZone) => new Intl.DateTimeFormat('en-GB', { timeZone, day: 'numeric', hour: 'numeric', minute: 'numeric' }).format(at);
  return clock('Europe/Berlin') !== clock();
}
/** A German time (HH:MM) in a text with {time}; where it is another time, it says that it is German. */
export const germanTime = (key, hhmm, at) => `${t(key, { time: { date: hhmm, f: 'time' } })}${awayFromGermany(at) ? ` ${t('common.german_time')}` : ''}`;

/* ---------- numbers that people type ---------- */
const SPACE = /[\s\u00a0\u202f]/g;
/** "1,2,3" cut into groups by one and the same separator: the digits alone, or null. */
function ungrouped(text, groups) {
  if (/^\d*$/.test(text)) return text;
  const g = /\D/.exec(text)[0], rest = text.split(g);
  if (!groups.includes(g) || !/^[1-9]\d{0,2}$/.test(rest[0]) || !/^\d{3}$/.test(rest.at(-1))) return null;
  const middle = rest.slice(1, -1);
  return middle.every((x) => /^\d{3}$/.test(x)) || (forms().lakh && rest[0].length < 3 && middle.every((x) => /^\d\d$/.test(x))) ? rest.join('') : null;
}
/**
 * The number somebody typed, read as their region writes: 1.500 is 1500 in Germany and 1.5 in the USA. null if it is none or
 * contradicts itself (1.5.0, 1,50.3). The other separator counts as a decimal point only where nothing else is possible (1.5 in
 * Germany); "1,500" in Switzerland is not. Not for statements and broker pages: there the document counts.
 */
export function readNumber(typed) {
  if (typeof typed === 'number') return Number.isFinite(typed) ? typed : null;
  const [, minus, text] = /^([+-]?)(.*)$/s.exec(String(typed ?? '').trim().replace(/^[\u2212\u2013]/, '-').replace(SPACE, ' ').replaceAll("'", '\u2019'));
  if (!/^[\d., \u2019]*$/.test(text) || !/\d/.test(text)) return null;
  const r = forms(), points = [...new Set([r.decimal, r.money_decimal || r.decimal])];
  const groups = [' ', '\u2019', r.group, r.money_group].filter((g) => g && !points.includes(g));
  const read = (point, by) => {
    const [whole, part = '', ...more] = text.split(point), n = ungrouped(whole, by);
    return more.length || n === null || !/^\d*$/.test(part) || !(n + part) ? null : `${n || 0}.${part || 0}`;
  };
  let found = points.map((p) => read(p, groups)).find((x) => x !== null);
  const marks = text.match(/[.,]/g) || [];
  if (found === undefined && marks.length === 1 && !points.includes(marks[0])) {
    const open = !groups.includes(marks[0]) && /^[1-9]\d{0,2}[.,]\d{3}$/.test(text);      // a thousand or a comma: this region does not say
    if (!open) found = read(marks[0], [' ', '\u2019']);
  }
  const n = Number(found ?? NaN);
  return Number.isFinite(n) && n < 1e15 ? (minus === '-' && n ? -n : n) : null;
}
/** A number for a field: without groups, so that it reads the same everywhere and back. */
export const typedNumber = (v) => (v == null || v === '' || !Number.isFinite(Number(v)) ? ''
  : Number(v).toLocaleString('en-US', { useGrouping: false, maximumFractionDigits: 20 }).replace('.', forms().decimal));
/** What a field says below while typing: nothing if the number stands there as it is read, else how it is read; null if it is none. */
export function readAs(typed) {
  const text = String(typed ?? '').trim();
  if (!text || /^[+-]$/.test(text)) return '';
  const n = readNumber(text);
  if (n === null) return null;
  return new RegExp(`^-?\\d+(?:\\${forms().decimal}\\d*)?$`).test(text) ? '' : typedNumber(n);
}

/* ---------- texts ---------- */
const plural = (n) => format('PluralRules', lang, {}).select(Number(n));
const signed = (v, s) => (v > 0 ? `+${s}` : s);

function value(v) {
  if (v == null) return '';
  if (typeof v !== 'object') return String(v);
  if ('k' in v) return t(v.k, v.v);
  if ('c' in v) return v.n == null ? '–' : money(v.n, String(v.c), v.d ?? 2, !!v.s);
  if ('eur' in v) return v.eur == null ? '–' : money(v.eur, 'EUR', v.d ?? 2, !!v.s);
  if ('pct' in v) return v.pct == null ? '–' : v.s ? signed(v.pct, percent(v.pct, v.d ?? 2)) : percent(v.pct, v.d ?? 2);
  if ('date' in v) return date(v.date, v.f);
  if ('term' in v) return term(...v.term);
  if ('n' in v) return v.n == null ? '–' : v.s ? signed(v.n, number(v.n, v.d ?? 0)) : number(v.n, v.d ?? 0);
  return '';
}
const find = (key) => LOCALES[lang][key] ?? LOCALES[FALLBACK][key];
const raw = (key) => (WINDOWS ? find(`${key}.windows`) : undefined) ?? find(key);
export const has = (key) => raw(key) !== undefined;

export function t(key, vars) {
  let text = raw(key);
  if (text === undefined) { console.error('missing text', key); return ''; }
  if (typeof text === 'object') {
    const n = vars?.n;
    text = text[plural(typeof n === 'object' && n ? n.n : n)] ?? text.other;
  }
  text = text.replaceAll('{app}', APP);
  if (!vars) return text;
  text = text.replace(/\{(\w+)\}/g, (all, name) => (name in vars ? value(vars[name]) : all));
  return lang === 'de' && forms().am ? text.replace(/\b([ap]\.?m\.?) Uhr\b/gi, '$1') : text;      // i18n-ok: "2:05 PM", not "2:05 PM Uhr"
}

export const msg = (key, vars) => (vars ? { k: key, v: vars } : { k: key });
/** Text of something that is a msg() or already a finished text (older data, broker messages). */
export const tx = (x) => (x == null ? '' : typeof x === 'object' ? value(x) : String(x));

/** A German name that is an identifier in the data (country, sector …): translated for display, unknown ones as they are. */
export function term(kind, name) {
  const key = `${kind}.${name}`;
  return has(key) ? t(key) : String(name ?? '');
}

/** A preset name that is stored with the user's things: translated as long as nobody renamed it. */
export const preset = (key, stored) => (Object.values(LOCALES).some((l) => l[key] === stored) ? t(key) : stored);

/** A German name from the server (a title of the AI dashboard) as people read it: the text of <area>.* that reads the same
    in German. Anything else, e.g. a name the user typed, stays. */
export function known(area, text) {
  if (lang === 'de') return text;
  const key = Object.keys(LOCALES.de).find((k) => k.startsWith(`${area}.`) && LOCALES.de[k] === text);
  return key ? t(key) : text;
}

/** Alerts carry their texts as data ({title: msg, …}) next to the finished German or English ones; old ones only have those. */
export function localized(row, fields = ['title', 'message', 'evidence']) {
  const i18n = row?.data?.i18n;
  if (!i18n) return row;
  return { ...row, ...Object.fromEntries(fields.filter((f) => i18n[f] && has(i18n[f].k)).map((f) => [f, tx(i18n[f])])) };
}
