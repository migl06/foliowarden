// What the user says about their tax, on the phone (port of backend/tax_settings.py - keep both in sync).
// settings.tax_config = JSON {updated_at, country, church, rate, allowance, kinds}; synced with the PC, the newer choice wins.
import { getPositions, getSettings, getTransactions, setSettings } from './db';
import { ready } from './taxLoad';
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
const newest = (country) => PROFILES[country].at(-1);

function clean(raw) {
  const r = object(raw), country = own(PROFILES, r.country) ? r.country : 'de';
  const known = new Set(PROFILES[country].flatMap((p) => Object.keys(p.kinds)));
  return { country, church: own(newest(country).rate.church, r.church) ? r.church : null, rate: amount(r.rate, 100), allowance: amount(r.allowance),
    kinds: Object.fromEntries(Object.entries(object(r.kinds)).filter(([i, k]) => i && known.has(k))) };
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

export async function load() {
  await ready();
  const cfg = clean(await stored());
  if (cfg.allowance == null) cfg.allowance = amount((await getSettings())[OLD_ALLOWANCE]);
  return cfg;
}

/** {isin: name}: one name per paper, or a sale could be read as another kind than its dividend. */
export async function names() {
  const all = [...(await getTransactions(null, null)).reverse(), ...await getPositions()];
  return Object.fromEntries(all.filter((x) => x.isin).map((x) => [x.isin, x.name]));
}

export async function view() {
  const cfg = await load(), p = profile(cfg.country, new Date().getFullYear());
  const held = new Set((await getPositions()).map((x) => x.isin));
  const papers = Object.entries(await names()).map(([isin, name]) => { const [kind, by] = kindIn(p, cfg, isin, name); return { isin, name, kind, by }; });
  papers.sort((a, b) => (a.by !== 'unclear') - (b.by !== 'unclear') || !held.has(a.isin) - !held.has(b.isin) || String(a.name).localeCompare(String(b.name)));
  return { country: cfg.country, countries: Object.keys(PROFILES).sort(), questions: p.questions, church: cfg.church, rate: cfg.rate,
    states: Object.entries(newest(cfg.country).rate.church || {}).map(([id, v]) => ({ id, name: v.name, percent: v.value })),
    allowance: allowance(p, cfg), legal_allowance: p.allowance ? Object.fromEntries(Object.entries(p.allowance).map(([k, v]) => [k, v.value])) : null,
    kinds: Object.entries(p.kinds).map(([id, v]) => ({ id, free: v.gains_free?.value ?? 0, after_years: v.free_after_years?.value ?? null })), papers, sources: Object.values(p.sources), checked_until: p.checked_until,
    unknown_country: await unknownCountry(), profile: origin(p) };
}

/** Where the rules come from: {year, version, checked by a person, downloaded}. */
export function origin(p) {
  const { version, checked, downloaded } = ENTRIES[`${p.country}/${p.from_year}.json`];
  return { year: p.from_year, version, checked, downloaded };
}

/** `changes` has only what is new; a kind of null goes back to the suggestion. Throws for an answer that does not exist. */
export async function save(changes) {
  const cfg = await load(), kinds = object(changes.kinds);
  for (const k of ['country', 'church', 'rate', 'allowance']) if (k in changes) cfg[k] = changes[k];
  cfg.kinds = Object.fromEntries(Object.entries({ ...cfg.kinds, ...kinds }).filter(([, k]) => k != null));
  const ok = clean(cfg);
  if (ok.country !== cfg.country || ['church', 'rate', 'allowance'].some((k) => changes[k] != null && ok[k] == null)
    || Object.entries(kinds).some(([i, k]) => k != null && !(i in ok.kinds))) throw new Error('tax_setting');
  await setSettings({ [KEY]: JSON.stringify({ updated_at: new Date().toISOString(), ...ok }), ...(ok.allowance == null ? {} : { [OLD_ALLOWANCE]: String(ok.allowance) }) });
}
