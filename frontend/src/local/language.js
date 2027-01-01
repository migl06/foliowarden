// The phone's own language and region. Deliberately not among the settings: those come from the PC with every sync, these two are per device.
import { kvGet, kvSet, getTransactions } from './db';
import { books } from './comparisons';
import { setChoice, languages, regions } from '../i18n';

const KEY = 'language';
const known = (c) => languages().some(([code]) => code === c);

/** A country the app has the forms of, or ''. Without a region the language writes as it did before there was a choice. */
const place = (c, also) => (c === also || regions().includes(c) ? c || '' : '');

/** First start with languages: who used the app before keeps German, everyone else follows the system (as backend/i18n.py migrate). */
export async function settings() {
  let s = await kvGet(KEY, null);
  if (!s) {
    const before = (await getTransactions(null, 1)).length > 0 || Object.values(await books()).some(Boolean);
    s = { choice: before ? 'de' : 'auto', region: before ? '' : 'auto' };
    await kvSet(KEY, s);
  }
  return { choice: known(s.choice) ? s.choice : 'auto', seen: s.seen || '', region: place(s.region, 'auto'), region_seen: place(s.region_seen) };
}

export async function save({ choice, seen, region, region_seen } = {}) {
  const s = await settings();
  await kvSet(KEY, { choice: choice === 'auto' || known(choice) ? choice : s.choice, seen: seen || s.seen,
    region: region === undefined ? s.region : region === '' ? '' : place(region, 'auto') || s.region, region_seen: region_seen === undefined ? s.region_seen : place(region_seen) });
  return settings();
}

/** Background run: no interface that would have set it. */
export const start = async () => { const s = await settings(); setChoice(s.choice, s.region); };
