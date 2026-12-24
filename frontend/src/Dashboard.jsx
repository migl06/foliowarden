// The dashboard tab: the depot's dashboards as tabs, and the cards of the open one. Every change applies to that one only.
import { useRef, useState } from 'react';
import { SlidersHorizontal, Check, Group, Plus, RotateCcw, Sparkles, Undo2, X } from 'lucide-react';
import { WIDGETS, newWidget } from './widgets';
import { holdStill } from './anim';
import { useNarrow } from './Fold';
import { useMedia } from './grid';
import { COLS, inOrder, moveCard, moveGroup, segments, ungroup, widths } from './cardLayout';
import { copyBoard, kiCard, kiFlat, mergeAsked, newId, shownCards } from './dashboards.js';
import { CardGroup, COLOR_NAMES, GROUP_COLORS, KiCard, WidgetCard, useDrag } from './DashboardGrid';
import DashboardTabs, { boardName } from './DashboardTabs';
import { kiRequest, useKiValues } from './KiCards';
import KiWish from './KiWish';
import { put, useData } from './cache';
import { confirmDialog } from './dialog';
import { PhoneHome } from './Phone';
import { t } from './i18n';

const MAX_BOARDS = 30, MAX_KI = 24, MAX_GROUPS = 24;

const colored = (added, have) => added.map((g, i) => ({ ...g, color: COLOR_NAMES[(have.length + i) % COLOR_NAMES.length] }));

/** `boards` are the depot's dashboards, onChange(list => list) replaces them, `standard` is what the depot starts with. */
export default function Dashboard({ ctx, boards, boardId, onBoard, onChange, standard, refreshSec, onPc }) {
  const board = boards.find((b) => b.id === boardId) || boards[0];
  const { cards } = board;
  const groups = board.groups || [];
  const [editing, setEditing] = useState(false);
  const [wishing, setWishing] = useState(false); // the field for AI cards is open
  const [picker, setPicker] = useState(null);    // {group} the card is added to
  const [naming, setNaming] = useState(null);    // group whose name is being typed
  const [target, setTarget] = useState(null);    // AI card the next wish is about
  const [fresh, setFresh] = useState([]);        // AI cards just made
  const [undo, setUndo] = useState([]);          // earlier states of the depot's dashboards, newest last
  const earlier = useRef({});                    // wishes made per dashboard
  const latest = useRef(boards);
  latest.current = boards;
  const narrow = useNarrow();
  const wide = useMedia('(min-width: 1280px)'), medium = useMedia('(min-width: 768px)');
  const per = wide ? COLS / 4 : medium ? COLS / 2 : 0;
  const sim = ctx.account === 'sim';
  const bell = !!ctx.advisor?.data?.bell; // no notifications in the app: the card of the hints is gone
  const values = useKiValues(boards, board, onPc, refreshSec);
  const kit = useData(onPc ? '/api/ki/blocks' : '').data;

  const change = (next, remember = true) => {
    const before = latest.current;
    if (remember) setUndo((u) => [...u.slice(-29), before]);
    onChange(next);
  };
  const patch = (fn, id = board.id, remember = true) => change((list) => list.map((b) => (b.id === id ? { ...b, ...fn(b) } : b)), remember);
  const setCards = (fn, remember) => patch((b) => ({ cards: fn(b.cards) }), board.id, remember);
  const update = (id, part, remember) => setCards((list) => list.map((c) => (c.id === id ? { ...c, ...part } : c)), remember);
  const remove = (id) => { if (id === target) setTarget(null); setCards((list) => list.filter((c) => c.id !== id)); };
  const back = () => {
    const before = undo[undo.length - 1];
    setUndo((u) => u.slice(0, -1));
    setTarget(null); setFresh([]);
    change(() => before, false);
  };

  // ---- the dashboards themselves
  const choose = (id) => {
    holdStill(); // the other one is there at once
    setTarget(null); setFresh([]); setPicker(null); setNaming(null);
    onBoard(id);
  };
  const addBoard = (kind) => {
    if (boards.length >= MAX_BOARDS) return;
    const name = t('dash.board_n', { x: boards.length + 1 });
    const made = kind === 'copy' ? copyBoard(board, t('dash.copy_name', { view: boardName(board) }))
      : { ...(kind === 'standard' ? standard() : { cards: [] }), id: newId('b'), name };
    change((list) => [...list, made]);
    choose(made.id);
  };
  const duplicate = (b) => {
    if (boards.length >= MAX_BOARDS) return;
    const made = copyBoard(b, t('dash.copy_name', { view: boardName(b) }));
    change((list) => list.toSpliced(list.findIndex((x) => x.id === b.id) + 1, 0, made));
    choose(made.id);
  };
  const shift = (b, by) => change((list) => {
    const at = list.findIndex((x) => x.id === b.id);
    const next = list.toSpliced(at, 1);
    next.splice(at + by, 0, list[at]);
    return next;
  });
  const removeBoard = async (b) => {
    if (boards.length < 2 || !(await confirmDialog(t('kidash.delete_board', { name: boardName(b) }), { confirmLabel: t('common.delete'), danger: true }))) return;
    const at = boards.findIndex((x) => x.id === b.id);
    const rest = boards.filter((x) => x.id !== b.id);
    change((list) => (list.length > 1 ? list.filter((x) => x.id !== b.id) : list));
    choose(rest[Math.max(0, at - 1)].id);
  };
  const reset = async () => {
    if (!(await confirmDialog(t('dash.reset_ask'), { confirmLabel: t('common.reset'), danger: true }))) return;
    patch(() => ({ cards: standard().cards, groups: undefined }));
    setEditing(false);
  };

  // ---- cards and groups
  const [drag, grab] = useDrag((kind, id, to) => {
    const next = (kind === 'card' ? moveCard : moveGroup)(cards, id, to);
    if (next !== cards && next.some((c, i) => c.id !== cards[i].id || c.group !== cards[i].group)) setCards(() => next);
  });
  const addGroup = () => {
    const id = `g${Date.now().toString(36)}`;
    patch((b) => ({ groups: [...(b.groups || []), ...colored([{ id, title: t('kidash.new_group') }], b.groups || [])] }));
    setNaming(id);
    requestAnimationFrame(() => document.getElementById(`group-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
  };
  const setGroup = (id, part) => patch((b) => ({ groups: (b.groups || []).map((g) => (g.id === id ? { ...g, ...part } : g)) }));
  const addWidget = (type) => {
    setCards((list) => [...list, { ...newWidget(type), ...(picker.group ? { group: picker.group } : {}) }]);
    setPicker(null);
  };

  // ---- AI cards
  const kiCards = cards.filter((c) => c.type === 'ki').map(kiFlat);
  const addReady = (list) => {
    const added = list.slice(0, Math.max(0, MAX_KI - kiCards.length)).map((c, i) => kiCard({ ...c, id: `k${Date.now().toString(36)}${i}` }));
    if (!added.length) return false;
    setCards((old) => [...old, ...added]);
    setFresh(added.map((c) => c.id)); setWishing(true);
    return true;
  };
  const asked = (res) => {
    patch((b) => {
      const all = [...(b.groups || []), ...colored(res.groups, b.groups || [])];
      const next = inOrder(mergeAsked(b.cards, res.cards), all);
      // the answer already has the new values: nothing has to load for them
      const request = kiRequest(next), known = { ...values, ...res.data };
      if (request && next.every((c) => c.type !== 'ki' || known[c.id])) put(request[0], known);
      return { cards: next, ...(all.length ? { groups: all } : {}) };
    });
    setFresh(res.changed); setWishing(true);
  };
  const intoGroup = ({ group, found }) => patch((b) => {
    const have = b.groups || [];
    const all = have.some((g) => g.id === group.id) ? have : [...have, ...colored([group], have)];
    const ids = new Set(found.map((c) => c.id));
    return { groups: all, cards: inOrder(b.cards.map((c) => (ids.has(c.id) ? { ...c, group: group.id } : c)), all) };
  });

  // ---- what is drawn
  const shown = shownCards(cards, { known: WIDGETS, editing, sim, bell, ki: onPc });
  const empty = !cards.length && !groups.length;
  const compact = narrow && !editing; // the phone starts without tools
  const side = (key, id) => (drag?.to?.[key] === id && drag.to.after != null ? (drag.to.after ? 'after' : 'before') : null);

  const grid = (list) => {
    // outside of editing no row keeps a hole, whatever cards and widths are chosen
    const columns = widths(list.map((c) => c.span), per, !editing);
    return (
      <div className={`grid gap-y-3 -mr-3 ${editing ? 'items-start' : ''}`} style={{ gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))` }}>
        {list.map((c, i) => {
          const common = {
            card: c, column: columns[i], editing, first: i === 0, last: i === list.length - 1, delay: (i % 2) * 90,
            drag: drag?.kind === 'card' && drag.id === c.id ? drag : null, side: side('card', c.id), onGrab: grab('card', c.id),
            onMove: (by) => setCards((all) => moveCard(all, c.id, { card: list[i + by].id, after: by > 0 })),
            onRemove: () => remove(c.id),
          };
          return c.type === 'ki' ? (
            <KiCard key={c.id} {...common} d={values[c.id]} fresh={fresh.includes(c.id)} marked={c.id === target}
              onMark={() => { setTarget(c.id === target ? null : c.id); setWishing(true); }}
              onSize={({ width, height }) => update(c.id, { span: width, height })} />
          ) : (
            <WidgetCard key={c.id} {...common} ctx={ctx} onUpdate={(part) => update(c.id, part, editing)} />
          );
        })}
      </div>
    );
  };

  const tabs = (
    <DashboardTabs boards={boards} board={board} manage={!compact} onChoose={choose} onNew={addBoard} onDuplicate={duplicate}
      onRename={(b, name) => patch(() => ({ name }), b.id)} onShift={shift} onDelete={removeBoard} />
  );

  if (compact && board === boards[0]) {
    return (
      <div className="space-y-4">
        {boards.length > 1 && tabs}
        <PhoneHome ctx={ctx} widgets={shown.filter((c) => c.type !== 'ki')} onOpts={(id, opts) => update(id, { opts }, false)} />
        <button onClick={() => setEditing(true)} className="w-full flex items-center justify-center gap-2 py-3 rounded-xl text-sm border border-slate-800 text-slate-300"><SlidersHorizontal size={15} />{t('dash.customize_cards')}</button>
      </div>
    );
  }

  const tool = 'flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-sm border';
  const plain = `${tool} border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800`;
  const sections = segments(shown, groups).filter((s) => editing || s.cards.length);

  return (
    <div className="space-y-4">
      {(!compact || boards.length > 1) && (
        <div className="flex flex-wrap items-start gap-2">
          {tabs}
          {!compact && (
            <div className="ml-auto flex items-center gap-2">
              {undo.length > 0 && <button onClick={back} title={t('kidash.undo')} aria-label={t('kidash.undo')} className={plain}><Undo2 size={15} className="my-0.5" /></button>}
              {onPc && !empty && (
                <button aria-expanded={wishing} onClick={() => { setWishing((w) => !w); setTarget(null); }} className={`${plain} ${wishing ? '!text-sky-300 !border-sky-500/40' : ''}`}><Sparkles size={15} />{t('dash.ai')}</button>
              )}
              <button onClick={() => { setEditing((e) => !e); setNaming(null); }}
                className={editing ? `${tool} bg-emerald-500/15 border-emerald-500/40 text-emerald-300` : plain}>
                {editing ? <><Check size={15} />{t('common.done')}</> : <><SlidersHorizontal size={15} />{t('dash.customize')}</>}
              </button>
            </div>
          )}
        </div>
      )}

      {editing && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/50 px-4 py-2.5 text-sm">
          <span className="text-xs text-slate-500 basis-full lg:basis-auto lg:flex-1">{t('dash.customize_hint')}</span>
          <button onClick={() => setPicker({ group: null })} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium"><Plus size={14} />{t('dash.widget')}</button>
          <button disabled={groups.length >= MAX_GROUPS} onClick={addGroup} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 text-slate-300 disabled:opacity-30"><Group size={15} />{t('kidash.new_group')}</button>
          <button onClick={reset} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-200"><RotateCcw size={14} />{t('dash.default')}</button>
        </div>
      )}

      {sim && ctx.simPanel}

      {empty && !editing && (
        <div className="flex flex-col items-center gap-3 text-center text-sm text-slate-500 py-10 border border-dashed border-slate-800 rounded-2xl">
          {t('dash.empty')}
          <button onClick={() => setPicker({ group: null })} className="flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-700 text-slate-300 hover:bg-slate-800"><Plus size={15} />{t('dash.add_widget')}</button>
        </div>
      )}
      {onPc && (wishing || empty) && (
        <KiWish key={`wish-${board.id}`} cards={kiCards} groups={groups} empty={empty} kit={kit} picked={cards.find((c) => c.id === target)}
          onUnpick={() => setTarget(null)} onAdd={addReady} onDone={asked} onGroup={intoGroup}
          earlier={{ get: () => earlier.current[board.id] || [], add: (wish) => { earlier.current[board.id] = [...(earlier.current[board.id] || []), wish].slice(-4); } }} />
      )}

      {!onPc && cards.some((c) => c.type === 'ki') && <p className="text-xs text-slate-500">{t('dash.ki_pc_only')}</p>}

      {sections.length > 0 && (
        <div key={board.id} className="space-y-3">
          {sections.map(({ group, cards: list }, i) => (group ? (
            <CardGroup key={group.id} group={group} editing={editing} naming={naming === group.id} count={list.length}
              color={GROUP_COLORS[group.color] ? group.color : COLOR_NAMES[groups.indexOf(group) % COLOR_NAMES.length]}
              drag={drag?.kind === 'group' && drag.id === group.id ? drag : null} into={drag?.kind === 'card' && drag.to?.group === group.id}
              side={drag?.kind === 'group' ? side('group', group.id) : null} onGrab={grab('group', group.id)}
              onColor={(color) => setGroup(group.id, { color })} onNaming={() => setNaming(group.id)}
              onRename={(title) => { setNaming(null); if (title && title !== group.title) setGroup(group.id, { title }); }}
              onAdd={() => setPicker({ group: group.id })}
              onDissolve={() => patch((b) => ({ groups: (b.groups || []).filter((g) => g.id !== group.id), cards: ungroup(b.cards, group.id) }))}>
              {list.length ? grid(list) : <p className="rounded-xl border border-dashed border-slate-700 py-8 text-center text-sm text-slate-500">{t('kidash.drag_here')}</p>}
            </CardGroup>
          ) : <div key={`run${i}`}>{grid(list)}</div>))}
          {drag?.kind === 'card' && cards.find((c) => c.id === drag.id)?.group && (
            <div data-drop="out" className={`fixed bottom-6 left-1/2 -translate-x-1/2 z-[36] rounded-xl border border-dashed px-6 py-3 text-sm shadow-2xl ${drag.to && !drag.to.card && !drag.to.group ? 'border-sky-400 bg-sky-950 text-sky-100' : 'border-slate-600 bg-slate-900 text-slate-300'}`}>{t('kidash.drop_out')}</div>
          )}
        </div>
      )}

      {compact && (
        <button onClick={() => setEditing(true)} className="w-full flex items-center justify-center gap-2 py-3 rounded-xl text-sm border border-slate-800 text-slate-300"><SlidersHorizontal size={15} />{t('dash.customize_cards')}</button>
      )}

      {picker && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-end sm:items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]" onClick={() => setPicker(null)}>
          <div className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl bg-slate-900 border border-slate-700 p-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center mb-4"><h3 className="font-semibold">{t('dash.add_to', { pickerView: boardName(board) })}</h3><button className="ml-auto p-1 hover:bg-slate-800 rounded-lg" title={t('common.close')} onClick={() => setPicker(null)}><X size={18} /></button></div>
            <div className="grid sm:grid-cols-2 gap-3">
              {Object.entries(WIDGETS).filter(([type]) => bell || type !== 'signals').map(([type, d]) => (
                <button key={type} onClick={() => addWidget(type)}
                  className="text-left p-4 rounded-xl border border-slate-800 hover:border-sky-500/50 hover:bg-slate-800/50 transition">
                  <div className="font-medium text-sm">{d.title}</div>
                  <div className="text-xs text-slate-500 mt-1">{d.desc}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
