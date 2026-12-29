// Order and widths of the cards on a dashboard. The order of the list is the order on screen, the cards of a group stand
// next to each other in it, and a group appears where its first card is (empty groups come last).
export const COLS = 120; // columns of the grid: a quarter of a wide window is 30

/** Widens cards so that every row of a grid with `cols` columns is full: a card that would leave a hole grows into it. */
export function fillRows(spans, cols) {
  const out = spans.map((s) => Math.min(s, cols));
  let used = 0;
  out.forEach((s, i) => {
    if (used + s > cols) { out[i - 1] += cols - used; used = 0; }
    used = (used + s) % cols;
  });
  if (used) out[out.length - 1] += cols - used;
  return out;
}

/** Columns of each card of one grid. `per`: columns of a span of 1 (0: one card per row). With `fill` no row keeps a
    hole: rows are as tall as their tallest card, and a card that would leave room grows into it. */
export function widths(spans, per, fill) {
  const units = spans.map((s) => (per ? Math.min(COLS, Math.round(s * per)) : COLS));
  return fill ? fillRows(units, COLS) : units;
}

/** What is drawn from top to bottom: groups, and the runs of loose cards between them. */
export function segments(cards, groups) {
  const out = [], seen = new Set();
  const byId = new Map(groups.map((g) => [g.id, g]));
  for (const c of cards) {
    const group = byId.get(c.group);
    if (!group) {
      if (out.at(-1)?.group === null) out.at(-1).cards.push(c);
      else out.push({ group: null, cards: [c] });
    } else if (!seen.has(group.id)) {
      seen.add(group.id);
      out.push({ group, cards: cards.filter((x) => x.group === group.id) });
    }
  }
  return [...out, ...groups.filter((g) => !seen.has(g.id)).map((group) => ({ group, cards: [] }))];
}

const withGroup = ({ group: _old, ...card }, group) => (group ? { ...card, group } : card);

/** Moves a card next to another one (it takes over that card's group), into a group, or out of every group. */
export function moveCard(cards, id, to) {
  const card = cards.find((c) => c.id === id);
  if (!card || (to.card && to.card === id)) return cards;
  const rest = cards.filter((c) => c.id !== id);
  if (to.card) {
    const at = rest.findIndex((c) => c.id === to.card);
    if (at < 0) return cards;
    return rest.toSpliced(at + (to.after ? 1 : 0), 0, withGroup(card, rest[at].group));
  }
  if (to.group) {
    if (card.group === to.group) return cards;
    const last = rest.findLastIndex((c) => c.group === to.group);
    return rest.toSpliced(last < 0 ? rest.length : last + 1, 0, withGroup(card, to.group));
  }
  if (to.beside) { // out of the group, right above or below it
    const hit = (c) => c.group === to.beside;
    const at = to.after ? rest.findLastIndex(hit) + 1 : rest.findIndex(hit);
    // if it was the only card, it stays where it is and the empty group moves to the end
    return rest.toSpliced(rest.some(hit) ? at : cards.indexOf(card), 0, withGroup(card, null));
  }
  return [...rest, withGroup(card, null)];
}

/** Moves a whole group before or after a loose card or another group. */
export function moveGroup(cards, id, to) {
  const block = cards.filter((c) => c.group === id);
  if (!block.length || to.group === id) return cards;
  const rest = cards.filter((c) => c.group !== id);
  const hit = (c) => (to.group ? c.group === to.group : c.id === to.card);
  const at = to.after ? rest.findLastIndex(hit) + 1 : rest.findIndex(hit);
  if (at < 0 || (to.after && at === 0)) return cards;
  return rest.toSpliced(at, 0, ...block);
}

/** The cards of every group next to each other. */
export const inOrder = (cards, groups) => segments(cards, groups).flatMap((s) => s.cards);

/** Dissolves a group, its cards stay where they are. */
export const ungroup = (cards, id) => cards.map((c) => (c.group === id ? withGroup(c, null) : c));

/** The order shown while something is dragged over a card or group; `cards` come inOrder. Between neighbors the way of
    travel counts, not the half under the pointer, so that nothing jumps back and forth. */
export function dragOrder(cards, kind, id, to) {
  if (!to.card) return kind === 'group' ? moveGroup(cards, id, to) : moveCard(cards, id, to);
  const from = cards.findIndex((c) => (kind === 'group' ? c.group === id : c.id === id));
  const at = cards.findIndex((c) => c.id === to.card);
  if (from < 0 || at < 0 || from === at) return cards;
  if (kind === 'group') return moveGroup(cards, id, { card: to.card, after: from < at });
  return moveCard(cards, id, { card: to.card, after: cards[from].group === cards[at].group ? from < at : to.after });
}

/** One place forward (by -1) or back (1) with the keyboard, also into and out of groups. */
export function stepCard(cards, groups, id, by) {
  const list = inOrder(cards, groups), parts = segments(list, groups);
  const s = parts.findIndex((p) => p.cards.some((c) => c.id === id));
  if (s < 0) return cards;
  const { group, cards: own } = parts[s];
  const next = own[own.findIndex((c) => c.id === id) + by];
  if (next) return moveCard(list, id, { card: next.id, after: by > 0 });
  if (group) return moveCard(list, id, { beside: group.id, after: by > 0 });
  const other = parts[s + by];
  if (!other?.group) return cards;
  const edge = other.cards.at(by > 0 ? 0 : -1);
  return moveCard(list, id, edge ? { card: edge.id, after: by < 0 } : { group: other.group.id });
}

/** A whole group past the card or group before or after it. */
export function stepGroup(cards, groups, id, by) {
  const list = inOrder(cards, groups), parts = segments(list, groups);
  const s = parts.findIndex((p) => p.group?.id === id);
  const other = parts[s]?.cards.length ? parts[s + by] : null; // an empty group stays last
  const edge = other?.cards.at(by > 0 ? 0 : -1);
  if (!edge) return cards;
  return moveGroup(list, id, other.group ? { group: other.group.id, after: by > 0 } : { card: edge.id, after: by > 0 });
}

// The corner of a card: widths are whole quarters of a wide window (halves of a narrower one), heights come in steps.
export const STEP_H = 40, MIN_H = 120, MAX_H = 1200;

/** The span for a card pulled to `px` pixels. `unit`: pixels of one column, `per`: columns of a span of 1. A span that
    looks the same as the current one leaves it as it is. */
export function snapSpan(px, unit, per, current) {
  const cols = (s) => Math.min(COLS, Math.round(s * per));
  const off = (s) => Math.abs(cols(s) * unit - px);
  const best = [1, 2, 3, 4].reduce((a, b) => (off(b) < off(a) && cols(b) !== cols(a) ? b : a));
  return cols(best) === cols(current) ? current : best;
}

/** The height for a card pulled to `px` pixels; 0: as tall as its content, which needs `natural` pixels. */
export function snapHeight(px, natural = 0) {
  const to = Math.min(MAX_H, Math.max(MIN_H, Math.round(px / STEP_H) * STEP_H));
  return to <= natural ? 0 : to;
}
