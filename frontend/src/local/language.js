// The phone's own language setting. Deliberately not among the settings: those come from the PC with every sync, the language is per device.
import { kvGet, kvSet, getTransactions } from './db';
import { books } from './comparisons';
import { setChoice, languages } from '../i18n';

const KEY = 'language';
const known = (c) => languages().some(([code]) => code === c);

/** First start with languages: who used the app before keeps German, everyone else follows the system (as backend/i18n.py migrate). */
export async function settings() {
  let s = await kvGet(KEY, null);
  if (!s) {
    const before = (await getTransactions(null, 1)).length > 0 || Object.values(await books()).some(Boolean);
    s = { choice: before ? 'de' : 'auto' };
    await kvSet(KEY, s);
  }
  return { choice: known(s.choice) ? s.choice : 'auto', seen: s.seen || '' };
}

export async function save({ choice, seen } = {}) {
  const s = await settings();
  await kvSet(KEY, { choice: choice === 'auto' || known(choice) ? choice : s.choice, seen: seen || s.seen });
  return settings();
}

/** Background run: no interface that would have set it. */
export const start = async () => setChoice((await settings()).choice);
