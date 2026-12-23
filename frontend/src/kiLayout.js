// Order of the cards on an AI dashboard. The order of the list is the order on screen, the cards of a group stand
// next to each other in it, and a group appears where its first card is (empty groups come last).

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

/** Dissolves a group, its cards stay where they are. */
export const ungroup = (cards, id) => cards.map((c) => (c.group === id ? withGroup(c, null) : c));
