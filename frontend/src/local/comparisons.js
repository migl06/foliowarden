// What the depot is compared with, on the phone (port of backend/comparisons.py - keep both in sync).
// settings.comparisons_config = JSON {updated_at, classic, items}
import { getSettings, setSetting, getTransactions, kvGet } from './db';
import DATA from '../comparisons.json' with { type: 'json' };

const KEY = 'comparisons_config', MAX_ITEMS = 40;
const GROUPS = ['stocks', 'safe', 'real', 'own'];
const ID = /^[A-Za-z0-9_.^=-]{1,40}$/, SYMBOL = /^[A-Za-z0-9.^=-]{1,24}$/, COLOR = /^#[0-9a-fA-F]{6}$/;
export const CATALOG = Object.fromEntries(DATA.catalog.map((i) => [i.id, i]));

function source(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const { type, symbol, ccy, rate, series, geo } = raw;
  if (type === 'price') return SYMBOL.test(symbol || '') ? { type, symbol, ...(/^[A-Za-z]{3}$/.test(ccy || '') ? { ccy } : {}) } : null;
  if (type === 'rate') return typeof rate === 'number' && rate >= -5 && rate <= 50 ? { type, rate } : null;
  if (type === 'ecb_deposit') return { type };
  if (type === 'ecb_yield') return ['SR_1Y', 'SR_10Y'].includes(series) ? { type, series } : null;
  if (type === 'hicp' || type === 'hpi') return /^[A-Z]{2}$/.test(geo || '') ? { type, geo } : null;
  return null;
}

export function clean(items) {
  const seen = new Set();
  const out = [];
  for (const raw of Array.isArray(items) ? items : []) {
    const id = String(raw?.id || ''), src = source(raw?.source), name = String(raw?.name || '').trim().slice(0, 60);
    if (!ID.test(id) || seen.has(id) || !src || !name || ['real', 'sim_ki', 'sim_regel'].includes(id)) continue;
    seen.add(id);
    const line = source(raw.line);
    out.push({ id, name, group: GROUPS.includes(raw.group) ? raw.group : 'own', color: COLOR.test(raw.color || '') ? raw.color : '#94a3b8',
      hint: String(raw.hint || '').slice(0, 160), source: src, chart: raw.chart === true, hidden: raw.hidden === true, ...(line ? { line } : {}) });
  }
  return out.slice(0, MAX_ITEMS);
}

const presets = (classic) => clean(classic ? DATA.catalog : DATA.standard.map((id) => ({ ...CATALOG[id], chart: true })));

async function stored() {
  try { return JSON.parse((await getSettings())[KEY] || '{}') || {}; } catch { return {}; }
}

/** { book: it has a run }, from what was copied from the PC. */
export async function books() {
  const snap = await kvGet('sim_snapshot', null);
  return Object.fromEntries(['ki', 'regel', 'live'].map((b) => [b, !!snap?.books?.[b]?.account?.sim?.run]));
}

const write = (items, classic, updatedAt) => setSetting(KEY, JSON.stringify({ updated_at: updatedAt, classic, items }));

/** First start with this list: whoever had bookings or a simulation before keeps everything they saw, all others start small. */
export async function migrate() {
  if ((await stored()).items) return false;
  const classic = (await getTransactions(null, 1)).length > 0 || Object.values(await books()).some(Boolean);
  let version;
  try { version = JSON.parse((await getSettings()).ui_config || '{}').version; } catch { /* unreadable: like none */ }
  if (classic && version !== DATA.classic_layout.version) await setSetting('ui_config', JSON.stringify(DATA.classic_layout));
  await write(presets(classic), classic, '');
  return true;
}

export async function config() {
  await migrate();
  const s = await stored();
  return { updated_at: s.updated_at || '', classic: s.classic === true, items: clean(s.items) };
}
export const view = async () => ({ ...(await config()), books: await books() });
/** The stored form, for the sync with the PC. A phone that hasn't decided yet has nothing to say. */
export const raw = stored;

export async function save(items) {
  await write(clean(items), (await config()).classic, new Date().toISOString());
  return view();
}
