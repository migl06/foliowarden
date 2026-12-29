// The values of the AI cards as the PC calculated them at the last sync (counterpart of backend/ki_phone.py). The phone only shows
// them. Stored like everything else through db.js, so encrypted; not part of a backup.
import { kvGet, kvSet } from './db';

const KEY = 'ki_values';   // { hash, saved_at, late, cards: [{ card, saved_at, value }] }
const FRAME = new Set(['id', 'type', 'width', 'height', 'group', 'span', 'ki']);   // place and size, not part of the definition

const isDict = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
const sorted = (x) => (Array.isArray(x) ? x.map(sorted) : isDict(x) ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, sorted(x[k])])) : x);
/** The same card has the same text, wherever it sits and in whatever order its settings are. */
const signature = (card) => JSON.stringify(sorted(Object.fromEntries(Object.entries(isDict(card) ? card : {}).filter(([k]) => !FRAME.has(k)))));

const drawable = (v) => isDict(v) && (typeof v.error === 'string' || (Array.isArray(v.columns) && Array.isArray(v.rows)));
const stored = async () => {
  const s = await kvGet(KEY, null).catch(() => null);
  return isDict(s) && Array.isArray(s.cards) ? s : { cards: [] };
};

/** What the PC has to know to send only what is new. */
export async function request() {
  const { hash = null, saved_at = null, late = false } = await stored();
  return { hash, saved_at, late };
}

/** Takes over the PC's answer; true if a card may show something new. An older PC sends none. */
export async function receive(part) {
  if (!isDict(part)) return false;
  const { hash, saved_at, late } = part;
  const old = await stored();
  let cards;
  if (Array.isArray(part.cards)) {
    const before = new Map(old.cards.map((c) => [signature(c.card), c]));
    cards = part.cards.map((c) => {
      const next = { card: c?.card, saved_at: c?.saved_at, value: drawable(c?.value) ? c.value : null };
      const last = before.get(signature(next.card));
      return next.value?.late && last?.value && !last.value.error ? last : next;   // not ready in time: the older value stays, with its time
    });
  } else if (Array.isArray(part.times) && hash === old.hash && part.times.length === old.cards.length) {
    cards = old.cards.map((c, i) => (part.times[i] ? { ...c, saved_at: part.times[i] } : c));
  } else return false;
  await kvSet(KEY, { hash, saved_at, late: !!late, cards });
  return true;
}

/** POST /api/ki/data on the phone: { id: value with saved_at }, `missing` for a card the PC has sent nothing for. */
export async function data(cards) {
  const known = new Map((await stored()).cards.map((c) => [signature(c.card), c]));
  return Object.fromEntries((Array.isArray(cards) ? cards : []).filter(isDict).map((card) => {
    const got = known.get(signature(card));
    return [card.id, got?.value ? { ...got.value, saved_at: got.saved_at } : { missing: true }];
  }));
}
