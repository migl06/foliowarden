// Newer tax profiles on the phone, loaded only on request (port: backend/tax_profiles.py, keep both in sync). A file counts only if its
// SHA-256 is the one in the index and every field in it is known and in its range; otherwise the profile in use stays.
import * as db from './db';
import { httpGet } from './net';
import { sha256 } from './checksum.js';
import { EURO, known } from '../currency.js';
import { ENTRIES, PROFILES, setLoaded } from './taxProfiles';

export const ADDRESS = 'https://raw.githubusercontent.com/migl06/foliowarden/main/tax-profiles/';
const KEY = 'tax_profiles'; // [{ entry, text }]
// FORMAT: of the index, and of a profile in euro. One with `currency` has the other: an app that would take its amounts for euros refuses it
const FORMAT = 1, FORMAT_CURRENCY = 2, MAX_BYTES = 1e5, MAX_FILES = 300;

const KINDS = ['stock', 'equity_fund', 'mixed_fund', 'real_estate_fund', 'foreign_real_estate_fund', 'other', 'private_sale'];
const POTS = ['other', 'stock', 'gains'];
const QUESTIONS = ['allowance', 'church', 'rate'];
const MISSING = ['advance_lump_sum', 'foreign_tax', 'old_funds', 'lower_rate', 'tariff_option', 'fund_income', 'large_holdings', 'old_holdings',
  'business', 'wealth_tax', 'one_time_interest', 'personal_minimum', 'wash_sales', 'fund_switches', 'regional_rules',
  'several_brokers', 'tax_free_accounts', 'high_income', 'tax_year'];
const NAME = /^[a-z]{2}\/[12][0-9]{3}\.json$/;
const URL_OK = /^https:\/\/[a-z0-9-]+(\.[a-z0-9-]+)+(\/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?$/;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\p{Cs}]/u;

/** `reason`: too_big, damaged, unknown, newer_app, checksum, older or changed (tax.refused_... in the texts). */
export class Refused extends Error {
  constructor(reason) { super(reason); this.reason = reason; }
}

/* ---------------------------------------------------------------- is it a profile? */

const need = (ok, why = 'damaged') => { if (!ok) throw new Refused(why); };
const isObject = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);
const has = (x, k) => Object.hasOwn(x, k);
function fields(x, required, optional = []) {
  need(isObject(x));
  need(Object.keys(x).every((k) => required.includes(k) || optional.includes(k)), 'unknown');
  need(required.every((k) => has(x, k)));
}
const number = (v, highest, lowest = 0) => typeof v === 'number' && Number.isFinite(v) && lowest <= v && v <= highest;
const whole = (v, highest, lowest = 0) => Number.isInteger(v) && number(v, highest, lowest);
const percent = (v) => number(v, 100);
const day = (v) => typeof v === 'string' && /^(19|[2-9][0-9])[0-9]{2}-[0-9]{2}-[0-9]{2}$/.test(v) && !Number.isNaN(Date.parse(`${v}T00:00:00Z`))
  && new Date(`${v}T00:00:00Z`).toISOString().slice(0, 10) === v;
const text = (v, longest) => typeof v === 'string' && v.length > 0 && [...v].length <= longest && !CONTROL.test(v);
const bool = (v) => typeof v === 'boolean';
const oneOf = (known) => (v) => { need(typeof v === 'string'); need(known.includes(v), 'unknown'); return true; };
function list(v, known) {
  need(Array.isArray(v) && v.every((k) => typeof k === 'string') && new Set(v).size === v.length);
  need(v.every((k) => known.includes(k)), 'unknown');
}
function parse(body) {
  try { return JSON.parse(body); } catch { throw new Refused('damaged'); }
}

/** The profile, or Refused. Only what taxRules.js can calculate passes; an unknown field is refused, never ignored. */
export function valid(p, country, year) {
  need(isObject(p) && whole(p.format, 1e6, 1));
  need(p.format === FORMAT || (p.format === FORMAT_CURRENCY && has(p, 'currency')), 'newer_app');
  fields(p, ['format', 'country', 'from_year', 'checked_until', 'questions', 'rate', 'pots', 'dividends', 'kinds', 'sale_order', 'missing', 'sources',
    ...(p.format === FORMAT_CURRENCY ? ['currency'] : [])], ['allowance', 'loss_years', 'fees_count', 'bank_pots']);
  if (has(p, 'currency')) {
    need(typeof p.currency === 'string');
    need(p.currency === EURO || known(p.currency), 'unknown'); // only what fx.js has rates for
  }
  need(p.country === country && whole(p.from_year, 2100, 1990) && p.from_year === year);
  need(whole(p.checked_until, year + 60, year));

  need(isObject(p.sources) && Object.keys(p.sources).length > 0 && Object.keys(p.sources).length <= 50);
  for (const [key, s] of Object.entries(p.sources)) {
    need(/^[a-z0-9-]{1,40}$/.test(key));
    fields(s, ['title', 'url', 'read']);
    need(text(s.title, 200) && typeof s.url === 'string' && s.url.length <= 500 && URL_OK.test(s.url) && day(s.read));
  }
  const sourced = (x) => typeof x.source === 'string' && has(p.sources, x.source);
  const value = (x, ok, ...more) => {
    fields(x, ['value', 'source', ...more]);
    need(sourced(x) && ok(x.value));
    return x.value;
  };

  const { rate } = p;
  need(isObject(rate));
  const ask = isObject(rate.income) && has(rate.income, 'ask');
  if (has(rate, 'scale')) {
    fields(rate, ['scale']);
    need(isObject(rate.scale) && Object.keys(rate.scale).length <= 20 && has(rate.scale, '0'));
    for (const [start, step] of Object.entries(rate.scale)) {
      need(/^(0|[1-9][0-9]{0,11})$/.test(start));
      value(step, percent);
    }
  } else {
    fields(rate, ['income'], ['surcharge', 'church', 'church_lowers_income_tax']);
    if (ask) {
      fields(rate.income, ['ask', 'source']);
      need(rate.income.ask === true && sourced(rate.income));
    } else value(rate.income, percent);
    if (has(rate, 'surcharge')) value(rate.surcharge, percent);
    need(has(rate, 'church') === has(rate, 'church_lowers_income_tax'));
    if (has(rate, 'church')) {
      value(rate.church_lowers_income_tax, bool);
      need(isObject(rate.church) && Object.keys(rate.church).length > 0 && Object.keys(rate.church).length <= 60);
      for (const [state, x] of Object.entries(rate.church)) {
        need(/^[A-Z]{2,3}$/.test(state));
        value(x, percent, 'name');
        need(text(x.name, 60));
      }
    }
  }

  if (has(p, 'allowance')) {
    fields(p.allowance, ['single', 'joint']);
    for (const x of Object.values(p.allowance)) value(x, (v) => number(v, has(p, 'currency') ? 1e9 : 1e6)); // a yen or a won is small
  }
  if (has(p, 'loss_years')) value(p.loss_years, (v) => whole(v, 50));
  for (const key of ['fees_count', 'bank_pots']) if (has(p, key)) value(p[key], bool);

  need(isObject(p.pots) && has(p.pots, 'other'));
  need(Object.keys(p.pots).every((k) => POTS.includes(k)), 'unknown');
  const pots = Object.keys(p.pots);
  for (const pot of Object.values(p.pots)) {
    fields(pot, ['losses_against'], ['others_percent']);
    const against = value(pot.losses_against, oneOf(['same', 'all']));
    if (has(pot, 'others_percent')) {
      value(pot.others_percent, percent);
      need(against === 'all');
    }
  }
  fields(p.dividends, ['pot']);
  value(p.dividends.pot, oneOf(pots));

  need(isObject(p.kinds) && has(p.kinds, 'other'));
  need(Object.keys(p.kinds).every((k) => KINDS.includes(k)), 'unknown');
  for (const [name, kind] of Object.entries(p.kinds)) {
    need(isObject(kind) && has(kind, 'pot'));
    if (isObject(kind.pot) && kind.pot.value === null) {
      need(name !== 'other');
      fields(kind, ['pot', 'free_after_years', 'dividends_free']);
      value(kind.pot, () => true);
      value(kind.free_after_years, (v) => whole(v, 50));
    } else {
      fields(kind, ['pot', 'gains_free', 'dividends_free'], ['free_if_bought_before']);
      value(kind.pot, oneOf(pots));
      value(kind.gains_free, percent);
      if (has(kind, 'free_if_bought_before')) value(kind.free_if_bought_before, day);
    }
    value(kind.dividends_free, percent);
  }

  const order = value(p.sale_order, oneOf(['fifo', 'average']));
  need(order === 'average' || (p.fees_count?.value ?? true), 'unknown'); // taxRules.js leaves fees out only with the average
  list(p.missing, MISSING);
  list(p.questions, QUESTIONS);
  const asked = [has(p, 'allowance') && 'allowance', has(rate, 'church') && 'church', ask && 'rate'].filter(Boolean);
  need(asked.length === p.questions.length && asked.every((q) => p.questions.includes(q)));
  return p;
}

/** The index as [entry], or Refused: a damaged index is not repaired. */
export function entries(index) {
  need(isObject(index) && whole(index.format, 1e6, 1));
  need(index.format === FORMAT, 'newer_app');
  fields(index, ['format', 'profiles']);
  need(Array.isArray(index.profiles) && index.profiles.length <= MAX_FILES);
  const names = new Set();
  for (const e of index.profiles) {
    fields(e, ['country', 'year', 'file', 'version', 'sha256', 'checked']);
    need(typeof e.file === 'string' && NAME.test(e.file) && e.file === `${e.country}/${e.year}.json`);
    need(whole(e.year, 2100, 1990) && whole(e.version, 1e6, 1) && bool(e.checked));
    need(typeof e.sha256 === 'string' && /^[0-9a-f]{64}$/.test(e.sha256) && !names.has(e.file));
    names.add(e.file);
  }
  return [...index.profiles].sort((a, b) => (a.file < b.file ? -1 : 1));
}

/** The profile in a loaded file, or Refused. */
export async function opened(entry, body) {
  need(new TextEncoder().encode(body).length <= MAX_BYTES, 'too_big');
  need(await sha256(body) === entry.sha256, 'checksum');
  return valid(parse(body), entry.country, entry.year);
}

/* ---------------------------------------------------------------- the profiles in use */

const kept = async () => { const list = await db.kvGet(KEY, []); return Array.isArray(list) ? list : []; };
let taken = null; // what is in use, as it was stored

/** The user's own rules as they came from the PC, checked like every profile. */
function ownRules(stored) {
  let all;
  try { all = JSON.parse(stored); } catch { return []; }
  return (Array.isArray(all) ? all : []).flatMap((e) => {
    try {
      const year = e.profile.from_year;
      return [[{ country: e.code, year, file: `${e.code}/${year}.json`, version: 1, checked: false, downloaded: false, own: String(e.name), currency_said: has(e, 'currency') }, valid(e.profile, e.code, year)]];
    } catch { return []; }
  });
}

/** Before every calculation: puts the loaded profiles in place, checked again. A damaged one is left out. */
export async function ready() {
  const list = await kept(), mine = String((await db.getSettings()).tax_own || '[]'), now = JSON.stringify(list) + mine;
  if (now === taken) return;
  const good = [];
  for (const x of list) {
    try {
      const [entry] = entries({ format: FORMAT, profiles: [x.entry] });
      good.push([{ ...entry, downloaded: true }, await opened(entry, String(x.text))]);
    } catch { /* the bundled one counts */ }
  }
  setLoaded([...good, ...ownRules(mine)]);
  taken = now;
}

/* ---------------------------------------------------------------- loading newer ones */

/** The currency of a profile's amounts, which is also the one its tax is calculated in. */
export const currencyOf = (p) => p.currency ?? EURO;

/** {path: value} of everything that counts, to show what is new. */
function flat(p) {
  const out = {};
  const walk = (x, path) => {
    if (!isObject(x)) return;
    if (has(x, 'value') || has(x, 'ask')) out[path] = has(x, 'value') ? x.value : 'ask';
    else for (const [k, v] of Object.entries(x)) walk(v, path ? `${path}.${k}` : k);
  };
  const { sources, ...rest } = p;
  walk(rest, '');
  out.currency = currencyOf(p);
  out.checked_until = p.checked_until;
  out.missing = p.missing;
  for (const [key, s] of Object.entries(sources)) out[`sources.${key}`] = `${s.title} (${s.url})`;
  return out;
}

/** [{path, old, new}]; what is not there on one side has no `old` or `new`. A state of the church tax comes with its name. */
export function changes(old, next) {
  const before = old ? flat(old) : {}, after = flat(next), out = [];
  for (const path of [...Object.keys(after), ...Object.keys(before).filter((k) => !has(after, k))]) {
    if (has(before, path) && has(after, path) && JSON.stringify(before[path]) === JSON.stringify(after[path])) continue;
    const change = { path };
    if (has(before, path)) change.old = before[path];
    if (has(after, path)) change.new = after[path];
    if (path.startsWith('rate.church.')) change.name = (has(after, path) ? next : old).rate.church[path.split('.').at(-1)].name;
    out.push(change);
  }
  return out;
}

/** Whether the entry is to be loaded; Refused if it would be a step back or a silent change. */
function newer(entry) {
  const have = ENTRIES[entry.file];
  if (!have) return true;
  need(entry.version >= have.version, 'older');
  need(entry.version > have.version || entry.sha256 === have.sha256, 'changed');
  return entry.version > have.version;
}

async function get(name) {
  const r = await httpGet(ADDRESS + name, { timeoutMs: 15000 });
  if (r.status !== 200) throw new Error('unreachable');
  need(r.body.length <= MAX_BYTES, 'too_big');
  return r.body;
}

let shown = new Map(); // SHA-256 -> { entry, text } of what the last check showed

/** Looks for newer profiles; see check() in backend/tax_profiles.py. Refused if the index cannot be used, any other error: no answer. */
export async function check() {
  await ready();
  const found = [], refused = [], next = new Map();
  for (const entry of entries(parse(await get('index.json')))) {
    const { country, year, version, checked } = entry;
    try {
      if (!newer(entry)) continue;
      const body = await get(entry.file);
      const profile = await opened(entry, body);
      const before = (PROFILES[country] || []).filter((p) => p.from_year <= year).at(-1); // what counts for that year until now
      next.set(entry.sha256, { entry, text: body });
      found.push({ country, year, version, checked, sha256: entry.sha256, currency: currencyOf(profile), changes: changes(before, profile) });
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      refused.push({ country, year, reason: e.reason });
    }
  }
  shown = next;
  return { found, refused };
}

/** Takes over what check() showed, by checksum. All or nothing; Refused if it was not shown or is no longer newer. */
export async function apply(sums) {
  await ready();
  need(Array.isArray(sums) && sums.length > 0 && sums.every((s) => shown.has(s)));
  const chosen = sums.map((s) => shown.get(s));
  for (const { entry } of chosen) need(newer(entry), 'older');
  const files = new Set(chosen.map((x) => x.entry.file));
  await db.kvUpdate(KEY, [], (list) => [...(Array.isArray(list) ? list : []).filter((x) => !files.has(x?.entry?.file)), ...chosen]);
  shown = new Map();
  await ready();
}
