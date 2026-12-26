// The dashboards of each depot (format: docs/daten.md), shared by the app and the phone (frontend/src/local/dashboards.js).
import DATA from './dashboards.json' with { type: 'json' };
import COMPARISONS from './comparisons.json' with { type: 'json' };

export const DEPOTS = ['real', 'sim', 'regel', 'live'];
export const TYPES = DATA.types;

const board = (rows) => ({ id: 'overview', name: 'Überblick' /* i18n-ok: stored, shown through preset() */,
  cards: rows.map(([type, span, opts]) => ({ id: `${type}-std`, type, span, opts: { ...opts } })) });

/** The dashboard a depot starts with. A new user's own depot starts small. */
export function standard(depot, classic = true) {
  if (depot === 'real') {
    if (!classic) return board(DATA.start);
    const view = COMPARISONS.classic_layout.views[0];
    return { id: view.id, name: view.name, cards: view.widgets.map((w) => ({ ...w, opts: { ...w.opts } })) };
  }
  const rows = DATA.standard[depot];
  return board(typeof rows === 'string' ? DATA.standard[rows] : rows);
}

const MODES = { profit: 'gain', percent: 'twr' };   // names of older versions

/** A stored card as the app draws it: every option of its type has a value. `known` are the cards this app can draw. */
export function prepared(card, known) {
  if (card.type === 'ki') return card;
  const mode = card.type === 'value_chart' ? { mode: MODES[card.opts?.mode] || card.opts?.mode || 'value' } : {};
  return { ...card, opts: { ...known[card.type].defaults, ...card.opts, ...mode } };
}

/** The cards to draw. While editing all of them; otherwise a card already shown further up (same type and settings) is
    skipped, as are the full signal list (it is behind the bell) and in a Sim depot what only the real one has.
    AI cards need `ki` (the PC). */
export function shownCards(cards, { known, editing, sim, bell, ki }) {
  const seen = new Set();
  return cards.filter((c) => (c.type === 'ki' ? ki : known[c.type])).map((c) => prepared(c, known)).filter((c) => {
    if (editing || c.type === 'ki') return true;
    if (c.type === 'signals' && (!bell || (c.opts.filter || 'all') === 'all')) return false;
    if (sim && known[c.type].realOnly) return false;
    const key = `${c.type}:${JSON.stringify(c.opts)}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** An AI card as the server names it (definition, width and height in one) -> as it is stored. */
export function kiCard({ id, type: _type, width, height, group, span: _span, ki: _ki, ...spec }) {
  return { ...(group ? { group } : {}), id, type: 'ki', span: width || 2, height: height || 0, ki: spec };
}

/** The depot an AI card reads, if it is not the one of the dashboard it sits on: its figures then need a sign.
    Watchlists and market hours belong to no
    depot, a comparison of several depots names them itself. */
export function foreignDepot({ source, fields = [], tables = [] }, depot) {
  if (source === 'sql') source = !tables.length ? '' : tables.every((x) => x.startsWith('sim_')) ? 'sim_' : 'real'; // a query names what it read
  if (!source || source === 'watchlist' || source === 'markets' || fields.some((f) => f === 'ki_twr' || f === 'regel_twr')) return null;
  const read = source.startsWith('sim_') ? 'ki' : 'real';
  return read === (depot === 'sim' ? 'ki' : depot) ? null : read;
}

const random = () => Math.random().toString(36).slice(2, 9);
export const newId = (prefix) => `${prefix}-${random()}`;

/** A copy with ids of its own. */
export const copyBoard = (board, name) => ({ ...board, id: newId('b'), name,
  cards: board.cards.map((c) => ({ ...c, id: newId(c.type === 'ki' ? 'k' : c.type) })) });
