// The user's marks of the depots on the phone (port of backend/depot_marks.py - keep both in sync).
// settings.depot_marks = JSON {updated_at, marks}. Display only; synced with the PC, the newer choice wins.
import { getSettings, setSetting } from './db';
import { DEPOTS, KINDS } from '../depots.js';

const KEY = 'depot_marks';
const clean = (marks) => Object.fromEntries(Object.entries(marks || {}).filter(([d, k]) => DEPOTS.some((x) => x.id === d) && KINDS.includes(k)));

async function stored() {
  try { return JSON.parse((await getSettings())[KEY] || '{}') || {}; } catch { return {}; }
}

export async function view() {
  const s = await stored();
  return { updated_at: s.updated_at || '', marks: clean(s.marks) };
}
/** The stored form, for the sync with the PC. */
export const raw = stored;

export async function save(marks) {
  await setSetting(KEY, JSON.stringify({ updated_at: new Date().toISOString(), marks: clean(marks) }));
  return view();
}
