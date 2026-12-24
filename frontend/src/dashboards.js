// The dashboards of each depot (format: docs/daten.md), shared by the app and the phone (frontend/src/local/dashboards.js).
// The dashboard tab shows the first one of a depot: its loose cards as the first section, every group as a further one.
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

/** One stored dashboard -> the sections the dashboard tab draws. `known` are the cards this app can draw. */
export function asViews(dashboard, known) {
  const groups = dashboard.groups || [];
  const cards = dashboard.cards.filter((c) => known[c.type]).map((c) => ({ ...c,
    opts: { ...known[c.type].defaults, ...c.opts, ...(c.type === 'value_chart' ? { mode: MODES[c.opts?.mode] || c.opts?.mode || 'value' } : {}) } }));
  const section = (id, name, list) => ({ id, name, widgets: list.map(({ group: _group, ...w }) => w) });
  return { active: dashboard.id, views: [
    section(dashboard.id, dashboard.name, cards.filter((c) => !groups.some((g) => g.id === c.group))),
    ...groups.map((g) => section(g.id, g.title, cards.filter((c) => c.group === g.id))),
  ] };
}

/** The way back. What the tab can't draw (AI cards) stays from `previous`. */
export function fromViews(config, previous, known) {
  const [first, ...rest] = config.views;
  const card = ({ id, type, span, opts }) => ({ id, type, span, opts });
  const ids = new Set(rest.map((v) => v.id));
  const colors = new Map((previous?.groups || []).map((g) => [g.id, g.color]));
  return { id: first.id, name: first.name,
    cards: [
      ...first.widgets.map(card),
      ...rest.flatMap((v) => v.widgets.map((w) => ({ ...card(w), group: v.id }))),
      ...(previous?.cards || []).filter((c) => !known[c.type]).map(({ group, ...c }) => (ids.has(group) ? { ...c, group } : c)),
    ],
    ...(rest.length ? { groups: rest.map((v) => ({ id: v.id, title: v.name, ...(colors.get(v.id) ? { color: colors.get(v.id) } : {}) })) } : {}) };
}
