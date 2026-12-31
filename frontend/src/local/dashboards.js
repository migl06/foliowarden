// The dashboards of each depot on the phone (port of backend/dashboards.py - keep both in sync).
// settings.dashboards = JSON {version, updated_at, depots}. It usually comes from the PC. Without it, the phone's copy of the
// old settings is read the same way the PC does it, and nothing is written before the user changes something.
import { getSettings, setSetting } from './db';
import * as C from './comparisons';
import { DEPOTS, TYPES, standard } from '../dashboards.js';
import COMPARISONS from '../comparisons.json' with { type: 'json' };

const CLASSIC = COMPARISONS.classic_layout;
const MAX_DASHBOARDS = 30, MAX_CARDS = 100, MAX_KI = 24, MAX_GROUPS = 50;
const MAX_HEIGHT = 2000; // pixels a card can be given
const COLORS = ['sky', 'violet', 'emerald', 'amber', 'rose', 'teal'];
const SEEN = ['compare', 'order2', 'depot_compare', 'depot_cmp_top', 'glance'];   // one-time changes of the old layout

const text = (value, limit) => String(value ?? '').trim().slice(0, limit);
const isDict = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
const list = (x) => (Array.isArray(x) ? x : []);
const dicts = (x) => list(x).filter(isDict);
const known = (type) => typeof type === 'string' && Object.hasOwn(TYPES, type);
const random = () => Math.random().toString(36).slice(2, 10);

const scalar = (v) => (typeof v === 'string' ? v.slice(0, 200) : typeof v === 'boolean' || Number.isFinite(v) ? v : null);
function cleanOpts(raw) {
  const out = {};
  for (const [key, value] of Object.entries(isDict(raw) ? raw : {}).slice(0, 20)) {
    const got = Array.isArray(value) ? value.slice(0, 50).map(scalar).filter((v) => v !== null) : scalar(value);
    if (got !== null) out[key.slice(0, 40)] = got;
  }
  return out;
}
const spanOf = (value, type) => (Number.isFinite(value) ? Math.min(Math.max(Math.trunc(value), 1), 4) : TYPES[type]);

function cleanCard(raw) {
  const group = typeof raw.group === 'string' && raw.group ? { group: raw.group } : {};
  if (raw.type === 'ki') {
    if (!isDict(raw.ki)) return null;
    const { span, height } = raw;
    return { ...group, id: raw.id, type: 'ki', span: Number.isFinite(span) ? Math.min(Math.max(span, 0.7), 4) : 2,
      height: Number.isFinite(height) ? Math.trunc(height) : 0, ki: raw.ki };
  }
  if (!known(raw.type)) return null;
  const height = Number.isFinite(raw.height) ? Math.trunc(Math.min(Math.max(raw.height, 0), MAX_HEIGHT)) : 0; // 0: as tall as its content
  return { ...group, id: raw.id, type: raw.type, span: spanOf(raw.span, raw.type), opts: cleanOpts(raw.opts), ...(height ? { height } : {}) };
}

function unique(wanted, taken) {
  let id = text(wanted, 60);
  while (!id || taken.has(id)) id = random();
  taken.add(id);
  return id;
}

export function clean(dashboards) {
  const ids = new Set();
  return dicts(dashboards).slice(0, MAX_DASHBOARDS).map((board) => {
    const groups = new Map();
    for (const g of dicts(board.groups).slice(0, MAX_GROUPS)) {
      const id = text(g.id, 60);
      if (id && !groups.has(id)) groups.set(id, { id, title: text(g.title, 80), ...(COLORS.includes(g.color) ? { color: g.color } : {}) });
    }
    const cards = [], cardIds = new Set(), count = { ki: 0, other: 0 };
    for (const raw of dicts(board.cards)) {
      const kind = raw.type === 'ki' ? 'ki' : 'other';
      if (count[kind] >= (kind === 'ki' ? MAX_KI : MAX_CARDS)) continue;
      const card = cleanCard(raw);
      if (!card) continue;
      count[kind] += 1;
      card.id = unique(card.id, cardIds);
      if (!groups.has(card.group)) delete card.group;
      cards.push(card);
    }
    return { id: unique(board.id, ids), name: text(board.name, 80) || 'Dashboard' /* i18n-ok: preset */, cards,
      ...(groups.size ? { groups: [...groups.values()] } : {}) };
  });
}

/* ---------- reading the old settings ---------- */

const make = (type, span, opts = {}) => ({ id: `${type}-${random()}`, type, span: span || TYPES[type], opts });
const find = (widgets, type) => widgets.find((w) => w.type === type);
const index = (widgets, type) => widgets.findIndex((w) => w.type === type);

function upgrade(views, seen) {
  const anywhere = (type) => views.some((v) => find(v.widgets, type));
  if (!seen.includes('compare') && !anywhere('compare')) {
    const w = views[0].widgets;
    w.splice(index(w, 'value_chart') + 1, 0, make('compare'));
  }
  if (!seen.includes('order2')) {
    const w = views[0].widgets;
    const cmp = find(w, 'compare') || make('compare');
    const positions = find(w, 'position_compare') || make('position_compare');
    const rest = w.filter((x) => x !== cmp && x !== positions);
    const at = Math.max(0, index(rest, 'value_chart') + 1, ...rest.map((x, i) => (['allocation', 'movers'].includes(x.type) ? i + 1 : 0)));
    views[0].widgets = [...rest.slice(0, at), cmp, positions, ...rest.slice(at)];
  }
  if (!seen.includes('depot_compare') && !anywhere('depot_compare')) {
    const w = views[0].widgets;
    w.splice(Math.max(0, index(w, 'compare')), 0, make('depot_compare'));
  }
  if (!seen.includes('depot_cmp_top')) {
    for (const { widgets: w } of views) {
      const depot = index(w, 'depot_compare'), cmp = index(w, 'compare');
      if (depot !== -1 && cmp !== -1 && depot > cmp) {
        const [card] = w.splice(depot, 1);
        w.splice(index(w, 'compare'), 0, card);
      }
    }
  }
  if (!seen.includes('glance')) {
    const glance = CLASSIC.views[0].widgets.map((w) => [w.type, w.span]);
    const old = views[0].widgets;
    const part = new Set([...glance.map(([type]) => type), 'compare']);
    const elsewhere = new Set(views.slice(1).flatMap((v) => v.widgets.map((w) => w.type)));
    views[0].widgets = [
      ...glance.filter(([type]) => !elsewhere.has(type) || find(old, type)).map(([type, span]) => ({ ...(find(old, type) || make(type)), span })),
      ...old.filter((w) => !part.has(w.type)),
    ];
  }
}

export function fromLayout(config) {
  if (!isDict(config) || config.version !== CLASSIC.version) return null;
  const views = dicts(config.views).filter((v) => v.id).map((v) => ({ id: text(v.id, 60), name: text(v.name, 80),
    widgets: dicts(v.widgets).filter((w) => known(w.type)).map((w) => ({ ...w, span: spanOf(w.span, w.type), opts: cleanOpts(w.opts) })) }));
  if (!views.length) return null;
  upgrade(views, list(config.seen).filter((s) => SEEN.includes(s)));
  const taken = new Set();
  for (const v of views) v.id = unique(v.id, taken);
  const [first, ...rest] = views;
  const card = ({ id, type, span, opts }) => ({ id, type, span, opts });
  return { id: first.id, name: first.name,
    cards: [...first.widgets.map(card), ...rest.flatMap((v) => v.widgets.map((w) => ({ ...card(w), group: v.id })))],
    ...(rest.length ? { groups: rest.map((v) => ({ id: v.id, title: v.name })) } : {}) };
}

function fromKi(stored) {
  return dicts(stored?.dashboards).filter((b) => b.id && dicts(b.cards).length).map((b) => ({ id: b.id, name: b.name, groups: b.groups,
    cards: dicts(b.cards).map(({ id, group, width, height, type: _type, ...ki }) => ({ id, group, type: 'ki', span: width || 2, height: height || 0, ki })) }));
}

/* ---------- reading and saving ---------- */

const parse = (raw) => { try { return JSON.parse(raw || 'null'); } catch { return null; } };

async function load() {
  const settings = await getSettings();
  const classic = (await C.config()).classic;
  const raw = settings.dashboards;
  let store = parse(raw);
  if (raw == null) {
    const home = fromLayout(parse(settings.ui_config)) || standard('real', classic);
    store = { version: 1, updated_at: '', depots: { real: clean([home, ...fromKi(parse(settings.ki_dashboards))]) } };
  }
  if (!isDict(store) || !isDict(store.depots)) store = null;
  const depot = (name) => {
    const boards = clean(store?.depots[name]);
    return boards.length ? boards : [standard(name, name !== 'real' || classic)];
  };
  return { raw, store, depot };
}

export async function view() {
  const { depot } = await load();
  return { depots: Object.fromEntries(DEPOTS.map((name) => [name, depot(name)])) };
}

export async function save(name, dashboards) {
  const refused = () => Object.assign(new Error(name), { status: 400 });   // content that can never be saved
  if (!DEPOTS.includes(name)) throw refused();
  const { raw, store } = await load();
  const boards = clean(dashboards);
  if (!boards.length) throw refused();
  // what can't be read is put aside before something takes its place
  if (raw != null && (!store || (name in store.depots && !clean(store.depots[name]).length))) await setSetting('dashboards_broken', raw);
  const next = store || { version: 1, depots: {} };
  next.depots[name] = boards;
  next.updated_at = new Date().toISOString();
  await setSetting('dashboards', JSON.stringify(next));
  return boards;
}
