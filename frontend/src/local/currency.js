// The currency amounts are shown in, on the phone (port of backend/currency.py - keep both in sync).
// settings.currency_config = JSON {updated_at, currency}; synced with the PC, the newer choice wins.
import { getSettings, setSetting } from './db';
import { EURO, SWITCH, known } from '../currency.js';

export const KEY = 'currency_config';

/** The stored form, for the sync with the PC. */
export async function raw() {
  try {
    const data = JSON.parse((await getSettings())[KEY] || '{}');
    return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
  } catch { return {}; }
}

/** An unknown currency (from a newer version on the other device) counts as euro, but stays stored. */
export async function view() {
  const s = await raw();
  return { currency: known(s.currency) ? s.currency : EURO, updated_at: typeof s.updated_at === 'string' ? s.updated_at : '', ready: SWITCH.ready };
}

/** What the views are to convert to. */
export const current = async () => (SWITCH.ready ? (await view()).currency : EURO);

export async function save(code) {
  if (code !== EURO && !known(code)) throw new Error('currency');
  await setSetting(KEY, JSON.stringify({ updated_at: new Date().toISOString(), currency: code }));
  return view();
}
