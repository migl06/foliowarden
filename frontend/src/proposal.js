// A wish for a dashboard ends in a proposal: the cards as they would be. It is only shown until the user applies it.
import { inOrder } from './cardLayout.js';

const stable = (v) => JSON.stringify(v, (_, x) => (x && typeof x === 'object' && !Array.isArray(x)
  ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : 1))) : x));
const byId = (cards) => new Map(cards.map((c) => [c.id, c]));

/** The ids of the longest run of `a` that has the same order in `b`: these cards did not move. */
function unmoved(a, b) {
  const len = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) {
    len[i][j] = a[i] === b[j] ? len[i + 1][j + 1] + 1 : Math.max(len[i + 1][j], len[i][j + 1]);
  }
  const out = new Set();
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) { out.add(a[i]); i++; j++; } else if (len[i + 1][j] >= len[i][j + 1]) i++; else j++;
  }
  return out;
}

/** What the preview draws: the proposed cards, the ones to be removed where they were, and a mark per card. */
export function preview(before, after, groups) {
  const old = byId(before), now = byId(after);
  const proposed = inOrder(after, groups);
  const was = inOrder(before, groups).filter((c) => now.has(c.id)).map((c) => c.id);
  const stayed = unmoved(was, proposed.filter((c) => old.has(c.id)).map((c) => c.id));
  const marks = {};
  for (const c of proposed) {
    const b = old.get(c.id);
    if (!b) marks[c.id] = 'new';
    else if (stable(b) !== stable(c)) marks[c.id] = 'changed';
    else if (!stayed.has(c.id)) marks[c.id] = 'moved';
  }
  const cards = [...proposed];
  let at = 0;
  for (const c of inOrder(before, groups)) {
    const i = cards.findIndex((x) => x.id === c.id);
    if (i >= 0) { at = i + 1; continue; }
    marks[c.id] = 'removed';
    cards.splice(at++, 0, c);
  }
  return { cards, marks };
}

/** The board's cards once the proposal is applied. `base` is what the wish started from; what was set on an untouched
    card since then stays. */
export function accepted(base, proposed, current) {
  const old = byId(base), now = byId(current), next = byId(proposed);
  const cards = proposed.flatMap((c) => {
    const b = old.get(c.id);
    if (!b || stable(b) !== stable(c)) return [c];
    return now.has(c.id) ? [now.get(c.id)] : [];
  });
  return [...cards, ...current.filter((c) => !old.has(c.id) && !next.has(c.id))];
}

const EMPTY = { busy: false, proposal: null, answer: null, earlier: [] };

/** The wishes of all dashboards, by "depot:dashboard". Kept outside the screen, so a change of tab or depot neither loses a
    proposal nor lets an answer go nowhere. `send(body, signal)` asks the server, `stop(request)` ends it there. */
export function proposalStore(send, stop) {
  const entries = new Map(), listeners = new Set(), running = new Map();
  let version = 0, count = 0;
  const get = (key) => entries.get(key) || EMPTY;
  const set = (key, part) => {
    entries.set(key, { ...get(key), ...part });
    version++;
    listeners.forEach((f) => f());
  };
  const abort = (key) => {
    const run = running.get(key);
    if (!run) return;
    running.delete(key);
    run.control.abort();
    stop(run.request);
  };
  return {
    get,
    subscribe: (f) => { listeners.add(f); return () => listeners.delete(f); },
    version: () => version,
    pending: () => [...entries].filter(([, e]) => e.busy || e.proposal).map(([key]) => key),
    /** `board` = {cards, groups} as shown now; a further wish builds on the proposal. */
    async ask(key, wish, { board, depot, cardId }) {
      const e = get(key);
      if (e.busy || !wish.trim()) return false;
      const from = e.proposal || { base: board.cards, cards: board.cards, groups: board.groups || [], added: [], data: {} };
      const run = { control: new AbortController(), request: `w${Date.now().toString(36)}${count++}` };
      running.set(key, run);
      set(key, { busy: true, answer: null });
      let res;
      try {
        res = await send({ text: wish, depot, cards: from.cards, groups: from.groups, card_id: cardId || null,
          earlier: e.earlier, request: run.request }, run.control.signal);
      } catch (error) {
        res = { status: 'error', message: error.message };
      }
      if (running.get(key) !== run) return false; // cancelled: a late answer changes nothing
      running.delete(key);
      const changed = res.status === 'done' || res.status === 'partly';
      set(key, {
        busy: false, answer: res, earlier: res.status === 'error' ? e.earlier : [...e.earlier, wish].slice(-4),
        ...(changed && { proposal: { base: from.base, cards: res.cards, added: [...from.added, ...res.groups],
          groups: [...from.groups, ...res.groups], data: { ...from.data, ...res.data } } }),
      });
      return changed;
    },
    cancel(key) {
      abort(key);
      if (get(key).busy) set(key, { busy: false });
    },
    /** Proposal and answer go; the wishes made so far stay known. */
    clear(key) {
      abort(key);
      if (entries.has(key)) set(key, { busy: false, proposal: null, answer: null });
    },
    dismiss: (key) => set(key, { answer: null }),
  };
}
