// What the user says about their tax, on the phone (port of backend/tax_settings.py - keep both in sync).
// settings.tax_config = JSON {updated_at, country, church, rate, allowance, allowances, kinds}; synced with the PC, the newer choice wins.
// `allowance` is in euro; `allowances` {currency: amount} has those for rules in another one, so none is ever read in the wrong one.
import { getPositions, getSettings, getTransactions, setSettings } from './db';
import { EURO, known as listed } from '../currency.js';
import { currencyOf as inCurrency, ready } from './taxLoad';
import { ENTRIES, PROFILES } from './taxProfiles';
import { allowance, kindIn, profile } from './taxRules';

const KEY = 'tax_config', OLD_ALLOWANCE = 'sparerpauschbetrag';

/** A number from 0 to `highest`, or null. */
const amount = (v, highest = 1e9) => {
  const n = v == null || v === '' || typeof v === 'object' ? NaN : Number(v);
  return Number.isFinite(n) ? Math.min(Math.max(n, 0), highest) : null;
};
const object = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const own = (map, k) => typeof k === 'string' && Object.hasOwn(map || {}, k);
const newest = (country) => PROFILES[country]?.at(-1);
const KINDS = ['stock', 'equity_fund', 'mixed_fund', 'real_estate_fund', 'foreign_real_estate_fund', 'other', 'private_sale'];

/** The currency the tax of this country is calculated in, whatever is shown elsewhere. */
export const currencyOf = (country) => (country ? inCurrency(profile(country, new Date().getFullYear())) : EURO);

function clean(raw) {
  const r = object(raw), country = own(PROFILES, r.country) ? r.country : null;
  const known = new Set(country ? PROFILES[country].flatMap((p) => Object.keys(p.kinds)) : KINDS); // tax off: what was said stays
  const others = Object.fromEntries(Object.entries(object(r.allowances)).map(([c, v]) => [c, amount(v)]).filter(([c, v]) => listed(c) && v != null));
  return { country, church: own(newest(country)?.rate.church, r.church) ? r.church : null, rate: amount(r.rate, 100), allowance: amount(r.allowance),
    kinds: Object.fromEntries(Object.entries(object(r.kinds)).filter(([i, k]) => i && known.has(k))),
    ...(Object.keys(others).length ? { allowances: others } : {}) };
}

async function stored() {
  try { return object(JSON.parse((await getSettings())[KEY] || '{}')); } catch { return {}; }
}

/** The chosen country if its rules are not on this device (they were loaded on the other one), else null. */
export async function unknownCountry() {
  await ready();
  const { country } = await stored();
  return typeof country === 'string' && /^[a-z]{2}$/.test(country) && !own(PROFILES, country) ? country : null;
}

async function answers() {
  await ready();
  let raw = await stored();
  // answered before there was a choice of country: then it was Germany
  if (!Object.keys(raw).length && (await getSettings())[OLD_ALLOWANCE]) raw = { country: 'de' };
  const cfg = clean(raw);
  if (cfg.allowance == null) cfg.allowance = amount((await getSettings())[OLD_ALLOWANCE]);
  return cfg;
}

/** The answers as taxRules.js wants them: `allowance` is the one in the currency of the rules. */
export async function load() {
  const { allowances = {}, ...cfg } = await answers(), ccy = currencyOf(cfg.country);
  return ccy === EURO ? cfg : { ...cfg, allowance: allowances[ccy] ?? null };
}

/** {isin: name}: one name per paper, or a sale could be read as another kind than its dividend. */
export async function names() {
  const all = [...(await getTransactions(null, null)).reverse(), ...await getPositions()];
  return Object.fromEntries(all.filter((x) => x.isin).map((x) => [x.isin, x.name]));
}

export async function view() {
  const cfg = await load();
  const every = { countries: Object.keys(PROFILES).sort(), names: ownNames(), unknown_country: await unknownCountry(),
    chosen: Object.keys(await stored()).length > 0 || cfg.country != null };
  if (!cfg.country) return { ...every, country: null, questions: [], church: null, rate: null, states: [], allowance: 0, legal_allowance: null, kinds: [], papers: [], sources: [], checked_until: null, profile: null };
  const p = profile(cfg.country, new Date().getFullYear()), ccy = inCurrency(p);
  if (ccy !== EURO) every.currency = ccy;
  if (ENTRIES[`${p.country}/${p.from_year}.json`].currency_said === false) every.currency_unsaid = true;
  const held = new Set((await getPositions()).map((x) => x.isin));
  const papers = Object.entries(await names()).map(([isin, name]) => { const [kind, by] = kindIn(p, cfg, isin, name); return { isin, name, kind, by }; });
  papers.sort((a, b) => (a.by !== 'unclear') - (b.by !== 'unclear') || !held.has(a.isin) - !held.has(b.isin) || String(a.name).localeCompare(String(b.name)));
  return { ...every, country: cfg.country, questions: p.questions, church: cfg.church, rate: cfg.rate,
    states: Object.entries(newest(cfg.country).rate.church || {}).map(([id, v]) => ({ id, name: v.name, percent: v.value })),
    allowance: allowance(p, cfg), legal_allowance: p.allowance ? Object.fromEntries(Object.entries(p.allowance).map(([k, v]) => [k, v.value])) : null,
    kinds: Object.entries(p.kinds).map(([id, v]) => ({ id, free: v.gains_free?.value ?? 0, after_years: v.free_after_years?.value ?? null })), papers, sources: Object.values(p.sources), checked_until: p.checked_until,
    profile: origin(p) };
}

const ownNames = () => Object.fromEntries(Object.values(ENTRIES).filter((e) => e.own).map((e) => [e.country, e.own]));

/** Where the rules come from: {year, version, checked by a person, downloaded}. */
export function origin(p) {
  const { version, checked, downloaded } = ENTRIES[`${p.country}/${p.from_year}.json`];
  return { year: p.from_year, version, checked, downloaded };
}

/** `changes` has only what is new; a kind of null goes back to the suggestion. Throws for an answer that does not exist. */
export async function save(changes) {
  await ready();
  const cfg = await answers(), kinds = object(changes.kinds);
  for (const k of ['country', 'church', 'rate']) if (k in changes) cfg[k] = changes[k];
  const ccy = own(PROFILES, cfg.country) ? currencyOf(cfg.country) : EURO;
  if ('allowance' in changes) {
    if (ccy === EURO) cfg.allowance = changes.allowance; else cfg.allowances = { ...cfg.allowances, [ccy]: changes.allowance };
  }
  cfg.kinds = Object.fromEntries(Object.entries({ ...cfg.kinds, ...kinds }).filter(([, k]) => k != null));
  const ok = clean(cfg), said = { ...ok, allowance: ccy === EURO ? ok.allowance : ok.allowances?.[ccy] ?? null };
  if (ok.country !== cfg.country || ['church', 'rate', 'allowance'].some((k) => changes[k] != null && said[k] == null)
    || Object.entries(kinds).some(([i, k]) => k != null && !(i in ok.kinds))) throw new Error('tax_setting');
  await setSettings({ [KEY]: JSON.stringify({ updated_at: new Date().toISOString(), ...ok }), ...(ok.allowance == null ? {} : { [OLD_ALLOWANCE]: String(ok.allowance) }) });
}
