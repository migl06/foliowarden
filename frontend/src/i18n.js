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
import CURRENCIES from './currencies.json' with { type: 'json' };

// Only on a computer do the two differ, never on the phone. The server says in the page which one it runs on; without it (the dev
// server) the browser tells, which runs on the same computer.
const SERVER = globalThis.document?.querySelector?.('meta[name="app-system"]')?.content;
export const WINDOWS = SERVER ? SERVER === 'windows' : typeof navigator !== 'undefined' && /\bWindows NT\b/.test(navigator.userAgent);

export const APP = appName.name;   // the visible name; texts say {app}

export const FALLBACK = 'en';
const CACHE = 'depot.language';   // what this browser showed last, so that the first picture is right (storage.js leaves it here)
const store = typeof localStorage === 'undefined' ? null : localStorage;

let lang = FALLBACK;
let choice = 'auto';              // 'auto' or a language
const listeners = new Set();
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const getLang = () => lang;
export const getChoice = () => choice;
export const languages = () => Object.entries(LOCALES).map(([code, l]) => [code, l._meta.name]);

/** 'de-AT' -> 'de'; anything unknown -> English. */
export function offered(tag) {
  const code = String(tag || '').toLowerCase().split(/[-_]/)[0];
  return Object.hasOwn(LOCALES, code) ? code : FALLBACK;
}
const system = () => offered(typeof navigator === 'undefined' ? '' : navigator.language);
export const resolve = (c) => (Object.hasOwn(LOCALES, c) ? c : system());

export function setChoice(c) {
  choice = Object.hasOwn(LOCALES, c) ? c : 'auto';
  const next = resolve(choice);
  try { store?.setItem(CACHE, next); } catch { /* private mode */ }
  if (typeof document !== 'undefined') document.documentElement.lang = next;
  if (next === lang) return;
  lang = next;
  listeners.forEach((fn) => fn());
}

const post = (body) => fetch('/api/language', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

/** Before the first render. Waits only if this browser has not shown the app yet; a different choice arrives a moment later. */
export async function startLanguage() {
  let known = null;
  try { known = store?.getItem(CACHE); } catch { /* private mode */ }
  lang = known ? offered(known) : system();
  if (typeof document !== 'undefined') document.documentElement.lang = lang;
  const ask = (async () => {
    const res = await fetch('/api/language', { signal: AbortSignal.timeout(3000) });
    if (!res.ok) return;
    const s = await res.json();
    setChoice(s.choice);
    // notifications and texts made without a window use the language the interface found
    if (s.seen !== lang) await post({ seen: lang });
  })().catch(() => { /* no server: the language of the system */ });
  if (!known) await ask;
}

/** Takes effect at once; the caller reloads what the server had already put into words. */
export async function setLanguage(c) {
  const res = await post({ choice: c, seen: resolve(c) });
  if (!res.ok) throw new Error(t('common.failed'));
  setChoice(c);
}

/* ---------- numbers and dates ---------- */
const formats = new Map();
function format(kind, opts) {
  const key = `${lang}|${kind}|${JSON.stringify(opts)}`;
  let f = formats.get(key);
  if (!f) formats.set(key, f = new Intl[kind](locale(), opts));
  return f;
}
export const locale = () => LOCALES[lang]._meta.locale;
export const fmtNumber = (v, opts) => format('NumberFormat', opts).format(v);
export const fmtDate = (v, opts) => format('DateTimeFormat', opts).format(v);
// Spanish would leave out the separator in four-digit numbers, the backend does not
const digits = (d) => ({ minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always' });
export const number = (v, d = 2) => fmtNumber(v, digits(d));
export const euro = (v, d = 2) => fmtNumber(v, { style: 'currency', currency: 'EUR', ...digits(d) });
/** How amounts of a currency are written, also for the widgets: its pattern and its places. */
export function moneyFormat(ccy) {
  const patterns = LOCALES[lang]._meta.money;
  return { pattern: patterns[ccy] ?? patterns.other.replace('{c}', ccy), digits: CURRENCIES.currencies[ccy]?.digits ?? 2 };
}
/** A finished number without a sign, in the currency. The sign stands before it: -CHF 5.00 */
export const inCurrency = (text, ccy, sign = '') => sign + moneyFormat(ccy).pattern.replace(' ', '\u00a0').replace('{n}', text);
/** The sign alone, for headings and switches: € or what the language writes for the currency. */
export const currencySign = (ccy = 'EUR') => (ccy === 'EUR' ? '€' : moneyFormat(ccy).pattern.replace('{n}', '').trim());
/** An amount that is in `ccy` already (local/fx.js). d counts as for euro: a currency without cents shows two digits less. */
export function money(v, ccy, d = 2, sign = false) {
  if (ccy === 'EUR') return sign ? signed(v, euro(v, d)) : euro(v, d);
  const text = number(Math.abs(v), Math.max(0, d - 2 + moneyFormat(ccy).digits));
  return inCurrency(text, ccy, !/[1-9]/.test(text) ? '' : v < 0 ? '-' : sign ? '+' : '');
}
/** "12,3 %" in German, "12.3%" in English; also for a number that is text already. */
export const percent = (v, d = 2) => LOCALES[lang]._meta.percent.replace('{n}', typeof v === 'string' ? v : number(v, d));
/** Gives every percent figure in a finished German text two places, for the patterns that translate such texts
    (they expect a dot, German shows a comma). */
export const twoPlaces = (text) => text.replace(/(\d+(?:[.,]\d+)?)(?= %)/g, (n) => {
  const out = Number(n.replace(',', '.')).toFixed(2);
  return lang === 'de' ? out.replace('.', ',') : out;
});
export const DATES = {
  date: { day: '2-digit', month: '2-digit', year: 'numeric' },
  short: { day: '2-digit', month: '2-digit' },
  time: { hour: '2-digit', minute: '2-digit' },
  full: { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' },
  moment: { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' },
};
/** A day (2026-11-05 or 05.11.2026) stays that day in every time zone. */
export function toDate(v) {
  if (v instanceof Date || typeof v === 'number') return new Date(v);
  const s = String(v ?? '');
  const de = /^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:,? (\d{2}):(\d{2}))?/.exec(s);
  if (de) return new Date(+de[3], +de[2] - 1, +de[1], +(de[4] || 0), +(de[5] || 0));
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  return iso ? new Date(+iso[1], +iso[2] - 1, +iso[3]) : new Date(s);
}
export function date(v, f = 'date') {
  const d = toDate(v);
  // Spanish writes "5/11" even when two digits are asked for, the backend writes "05/11"
  return Number.isNaN(d.getTime()) ? String(v ?? '') : fmtDate(d, DATES[f] || DATES.date).replace(/(?<!\d)\d(?=\/)/g, '0$&');
}

/* ---------- texts ---------- */
const plural = (n) => format('PluralRules', {}).select(Number(n));
const signed = (v, s) => (v > 0 ? `+${s}` : s);

function value(v) {
  if (v == null) return '';
  if (typeof v !== 'object') return String(v);
  if ('k' in v) return t(v.k, v.v);
  if ('c' in v) return v.n == null ? '–' : money(v.n, String(v.c), v.d ?? 2, !!v.s);
  if ('eur' in v) return v.eur == null ? '–' : v.s ? signed(v.eur, euro(v.eur, v.d ?? 2)) : euro(v.eur, v.d ?? 2);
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
  return vars ? text.replace(/\{(\w+)\}/g, (all, name) => (name in vars ? value(vars[name]) : all)) : text;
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
