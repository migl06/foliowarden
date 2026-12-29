// The dashboard tab: the depot's dashboards as tabs, and the cards of the open one. Every change applies to that one only.
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Plus, Undo2 } from 'lucide-react';
import { WIDGETS, newWidget } from './widgets';
import { holdStill } from './anim';
import { Fold, useNarrow } from './Fold';
import { useMedia } from './grid';
import { COLS, inOrder, segments, stepCard, stepGroup, ungroup, widths } from './cardLayout';
import { copyBoard, kiCard, newId, shownCards } from './dashboards.js';
import { CardGroup, COLOR_NAMES, GROUP_COLORS, KiCard, WidgetCard, cardTitle, groupName } from './DashboardGrid';
import CardPicker from './CardPicker';
import EditBar, { ProposalBar } from './EditBar';
import { accepted, preview } from './proposal.js';
import { useWishes } from './wishes';
import PhoneEdit from './PhoneEdit';
import * as history from './editHistory';
import { useFlip, useSortDrag } from './sortDrag';
import DashboardTabs, { boardName } from './DashboardTabs';
import { kiRequest, useKiValues } from './KiCards';
import KiWish, { KiStart } from './KiWish';
import { kiPanel, useAiOn, useKiPanel } from './kiPanel';
import { EditMark } from './KiMark';
import { put, useData } from './cache';
import { confirmDialog } from './dialog';
import { PhoneStart } from './Phone';
import { phoneStart } from './phoneStart.js';
import { Short } from './short';
import { t } from './i18n';

const PHONE_ROWS = 5; // of a long list, before "show all"
const MAX_BOARDS = 30, MAX_KI = 24, MAX_GROUPS = 24;
const scrolling = () => (window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

const colored = (added, have) => added.map((g, i) => ({ ...g, color: COLOR_NAMES[(have.length + i) % COLOR_NAMES.length] }));

/** `boards` are the depot's dashboards, onChange(list => list) replaces them, `standard` is what the depot starts with.
    onEditing(true) holds the saving back until onEditing(false): when editing ends or the dashboard is left.
    onPreview(true) says that the bar of a proposal is on screen. */
export default function Dashboard({ ctx, depot, boards, boardId, onBoard, onChange, standard, refreshSec, onPc, onEditing, onPreview, onAiSettings }) {
  const board = boards.find((b) => b.id === boardId) || boards[0];
  const { cards } = board;
  const store = useWishes();
  const key = `${depot}:${board.id}`;
  const wish = store.get(key);
  const proposal = onPc ? wish.proposal : null;
  const groups = proposal?.groups || board.groups || [];
  const [editing, setEditing] = useState(false);
  const [focus, setFocus] = useState(0);
  const [picker, setPicker] = useState(null);    // {group} the card is added to
  const [naming, setNaming] = useState(null);    // group whose name is being typed
  const [target, setTarget] = useState(null);    // AI card the next wish is about
  const [fresh, setFresh] = useState([]);        // AI cards just made
  const [past, setPast] = useState(history.noHistory); // earlier states of the depot's dashboards
  const [said, setSaid] = useState('');          // for screen readers: where a card went
  const [arrived, setArrived] = useState(null);  // card just added from the picker
  const root = useRef(null);
  const snapshot = useFlip(root);
  const latest = useRef(boards);
  latest.current = boards;
  const narrow = useNarrow();
  const wide = useMedia('(min-width: 1280px)'), medium = useMedia('(min-width: 768px)');
  const per = wide ? COLS / 4 : medium ? COLS / 2 : 0;
  const sim = ctx.account === 'sim';
  const bell = !!ctx.advisor?.data?.bell; // no notifications in the app: the card of the hints is gone
  const values = useKiValues(boards, board, refreshSec);
  const kit = useData(onPc ? '/api/ki/blocks' : '').data;
  const panel = useKiPanel();
  const aiOn = useAiOn();
  const canWish = onPc && !narrow && aiOn;
  const name = boardName(board);
  const news = wish.busy || !!wish.answer;

  // the KI window offers to change the dashboard only while one is open
  useEffect(() => {
    if (!canWish) return undefined;
    kiPanel.set({ board: { key, name }, news });
    return () => kiPanel.set({ board: null, news: false });
  }, [canWish, key, name, news]);

  // the draft is stored when editing ends, and also when the dashboard is left while editing
  useEffect(() => {
    if (!editing) return undefined;
    onEditing?.(true);
    return () => onEditing?.(false);
  }, [editing]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!arrived) return;
    const node = root.current?.querySelector(`[data-id="${CSS.escape(arrived)}"]`);
    node?.scrollIntoView({ behavior: scrolling(), block: 'nearest' });
    node?.querySelector('[data-grip]')?.focus({ preventScroll: true });
    setArrived(null);
  }, [arrived]);

  useEffect(() => {
    onPreview?.(!!proposal);
    return () => onPreview?.(false);
  }, [!!proposal]); // eslint-disable-line react-hooks/exhaustive-deps

  // a preview is not edited: this is for coming back to its dashboard while editing another one
  useEffect(() => {
    if (editing && (proposal || wish.busy)) finish();
  }, [editing, !!proposal, wish.busy]); // eslint-disable-line react-hooks/exhaustive-deps

  const change = (next, remember = true) => {
    const before = latest.current;
    if (remember) setPast((h) => history.remember(h, before));
    onChange(next);
  };
  const patch = (fn, id = board.id, remember = true) => change((list) => list.map((b) => (b.id === id ? { ...b, ...fn(b) } : b)), remember);
  const setCards = (fn, remember) => patch((b) => ({ cards: fn(b.cards) }), board.id, remember);
  const update = (id, part, remember) => setCards((list) => list.map((c) => (c.id === id ? { ...c, ...part } : c)), remember);
  const remove = (id) => {
    if (id === target) setTarget(null);
    snapshot();
    const nodes = [...root.current.querySelectorAll('[data-id] [data-remove]')];
    const at = nodes.findIndex((n) => n.closest('[data-id]').dataset.id === id);
    const next = (nodes[at + 1] || nodes[at - 1])?.closest('[data-id]').dataset.id;
    setCards((list) => list.filter((c) => c.id !== id));
    if (next) setTimeout(() => root.current?.querySelector(`[data-id="${CSS.escape(next)}"] [data-remove]`)?.focus({ preventScroll: true }));
  };

  // ---- editing
  const closeTools = () => { setNaming(null); setPicker(null); setTarget(null); setFresh([]); };
  const focusPencil = () => setTimeout(() => document.querySelector('[data-edit]')?.focus({ preventScroll: true }));
  const start = () => {
    closeTools();
    setPast((h) => history.begin(h, latest.current));
    setEditing(true);
  };
  const finish = () => {
    closeTools();
    setPast((h) => history.done(h, latest.current));
    setEditing(false);
    focusPencil();
  };
  const cancel = () => {
    const [before, rest] = history.cancel(past);
    closeTools();
    snapshot();
    if (!history.same(before, latest.current)) change(() => before, false);
    setPast(rest);
    setEditing(false);
    focusPencil();
  };
  const back = () => {
    const [before, rest] = history.undo(past);
    if (!before) return;
    setPast(rest);
    setTarget(null); setFresh([]);
    snapshot();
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
    if (kind === 'wish' && canWish) { kiPanel.open('edit'); setFocus((n) => n + 1); }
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
    store.clear(`${depot}:${b.id}`);
    change((list) => (list.length > 1 ? list.filter((x) => x.id !== b.id) : list));
    choose(rest[Math.max(0, at - 1)].id);
  };
  const reset = async () => {
    if (!(await confirmDialog(t('dash.reset_ask'), { confirmLabel: t('common.reset'), danger: true }))) return;
    snapshot();
    patch(() => ({ cards: standard().cards, groups: undefined }));
  };

  // ---- cards and groups
  const [drag, grab] = useSortDrag(inOrder(cards, groups), (next) => {
    const now = inOrder(cards, groups);
    if (next.some((c, i) => c.id !== now[i].id || c.group !== now[i].group)) setCards(() => next);
  }, snapshot);
  const step = (id, by) => {
    const next = stepCard(cards, groups, id, by);
    if (next === cards) return;
    snapshot();
    setCards(() => next);
    const order = inOrder(next, groups);
    const card = next.find((c) => c.id === id);
    setSaid(t('dash.moved', { name: cardTitle(card, ctx), x: order.indexOf(card) + 1, n: order.length }));
  };
  const moveGroupBy = (id, by) => {
    const next = stepGroup(cards, groups, id, by);
    if (next === cards) return;
    snapshot();
    setCards(() => next);
  };
  const addGroup = () => {
    const id = `g${Date.now().toString(36)}`;
    patch((b) => ({ groups: [...(b.groups || []), ...colored([{ id, title: t('kidash.new_group') }], b.groups || [])] }));
    setNaming(id);
    requestAnimationFrame(() => document.getElementById(`group-${id}`)?.scrollIntoView({ behavior: scrolling(), block: 'nearest' }));
  };
  const setGroup = (id, part) => patch((b) => ({ groups: (b.groups || []).map((g) => (g.id === id ? { ...g, ...part } : g)) }));
  const rename = (group, title) => { setNaming(null); if (title && title !== groupName(group)) setGroup(group.id, { title }); };
  const dissolve = (id) => {
    snapshot();
    patch((b) => ({ groups: (b.groups || []).filter((g) => g.id !== id), cards: ungroup(b.cards, id) }));
  };
  const inGroup = (card) => (picker?.group ? { ...card, group: picker.group } : card);
  const added = (list) => {
    snapshot();
    setCards((old) => inOrder([...old, ...list], groups));
    setFresh(list.map((c) => c.id));
    setArrived(list[0].id);
    setPicker(null);
  };
  const addWidget = (type) => added([inGroup(newWidget(type))]);

  // ---- AI cards
  const kiCount = cards.filter((c) => c.type === 'ki').length;
  const ready = (list) => list.slice(0, Math.max(0, MAX_KI - kiCount)).map((c, i) => kiCard({ ...c, id: `k${Date.now().toString(36)}${i}` }));
  const addReady = (list) => { // from the field for AI cards
    const made = ready(list);
    if (!made.length) return false;
    setCards((old) => [...old, ...made]);
    setFresh(made.map((c) => c.id));
    return true;
  };
  const addBlocks = (list) => { // from the picker
    const made = ready(list);
    if (!made.length) return false;
    added(made.map(inGroup));
    return true;
  };

  // ---- wishes: the answer is shown first and only stored when the user applies it
  const ask = (words) => {
    if (editing) finish();
    setFresh([]);
    return store.ask(key, words, { board, depot, cardId: target });
  };
  const openWish = () => {
    if (editing) finish();
    kiPanel.open('edit');
    setFocus((n) => n + 1);
  };
  const accept = () => {
    const { base, cards: proposed, added: more, data } = proposal;
    patch((b) => {
      const all = [...(b.groups || []), ...colored(more, b.groups || [])];
      const next = inOrder(accepted(base, proposed, b.cards), all);
      // the answer already has the new values: nothing has to load for them
      const request = kiRequest(next), known = { ...values, ...data };
      if (request && next.every((c) => c.type !== 'ki' || known[c.id])) put(request[0], known);
      return { cards: next, ...(all.length ? { groups: all } : {}) };
    });
    store.clear(key);
  };
  const discard = () => store.clear(key);

  // ---- what is drawn
  const view = proposal && preview(proposal.base, proposal.cards, groups);
  const list = view?.cards || drag?.cards || cards; // while dragging: the order it would have on release
  const shown = shownCards(list, { known: WIDGETS, editing: editing || !!view, sim, bell });
  const empty = !cards.length && !(board.groups || []).length;
  const compact = narrow && !editing; // the phone starts without tools
  const top = compact && !view ? phoneStart(shown, board === boards[0]) : null;
  const waiting = new Set(onPc ? store.pending().filter((k) => k.startsWith(`${depot}:`)).map((k) => k.slice(depot.length + 1)) : []);
  const simple = narrow && editing;

  const grid = (row) => {
    // outside of editing no row keeps a hole, whatever cards and widths are chosen
    const columns = widths(row.map((c) => c.span), per, !editing);
    return (
      <div className="grid gap-y-3 -mr-3" style={{ gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))` }}>
        {row.map((c, i) => {
          const common = {
            card: c, column: columns[i], editing, preview: !!view, mark: view?.marks[c.id], delay: (i % 2) * 90, fresh: fresh.includes(c.id),
            slot: drag?.kind === 'card' && drag.id === c.id, onGrab: grab('card', c.id),
            onMove: (by) => step(c.id, by), onRemove: () => remove(c.id),
          };
          return c.type === 'ki' ? (
            <KiCard key={c.id} {...common} phone={!!top} depot={depot} d={proposal?.data[c.id] || values[c.id]} marked={c.id === target}
              onMark={canWish ? () => { setTarget(c.id); openWish(); } : undefined}
              onSize={({ span, height }) => { snapshot(); update(c.id, { span, height }); }} />
          ) : (
            <WidgetCard key={c.id} {...common} ctx={ctx} phone={!!top} onAskAi={canWish ? openWish : undefined} onUpdate={(part) => update(c.id, part, editing)}
              onSize={({ span, height }) => { snapshot(); update(c.id, { span, height: height || undefined }); }} />
          );
        })}
      </div>
    );
  };

  const tabs = (
    <DashboardTabs boards={boards} board={board} manage={!compact} onChoose={choose} onNew={addBoard} onDuplicate={duplicate}
      onRename={(b, name) => patch(() => ({ name }), b.id)} onShift={shift} onDelete={removeBoard}
      editing={editing} onEdit={editing ? finish : start} previewing={!!proposal || wish.busy}
      onWish={canWish ? () => { setTarget(null); openWish(); } : undefined} waiting={waiting} />
  );
  const picking = picker && (
    <CardPicker title={t('dash.add_to', { pickerView: picker.group ? groupName(groups.find((g) => g.id === picker.group) || {}) : boardName(board) })}
      kit={onPc ? kit : null} bell={bell} sim={sim} have={new Set(cards.map((c) => c.type))}
      onWidget={addWidget} onBlocks={addBlocks} onClose={() => setPicker(null)} />
  );

  const tool = 'flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-sm border border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800';
  const sections = segments(top ? top.rest : shown, groups).filter((s) => editing || s.cards.length);

  return (
    <div ref={root} data-ki-live={wish.busy || panel.editing || undefined} className="space-y-4">
      <div className="flex flex-wrap items-start gap-2">
        {tabs}
        {!compact && !editing && !proposal && past.steps.length > 0 && (
          <button onClick={back} title={t('kidash.undo')} aria-label={t('kidash.undo')} className={`ml-auto ${tool}`}><Undo2 size={15} className="my-0.5" /></button>
        )}
      </div>

      {top && <PhoneStart key={board.id} ctx={ctx} {...top} onOpts={(id, opts) => update(id, { opts }, false)} />}
      {sim && !simple && !top && ctx.simPanel}

      {empty && !view && (
        <div className="flex flex-col items-center gap-3 text-center text-sm text-slate-500 py-10 border border-dashed border-slate-800 rounded-2xl">
          {t('dash.empty')}
          <button onClick={() => setPicker({ group: null })} className="flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-700 text-slate-300 hover:bg-slate-800"><Plus size={15} />{t('dash.add_widget')}</button>
        </div>
      )}
      {canWish && !editing && empty && !proposal && (
        <KiStart busy={wish.busy} kit={kit} onAsk={(words) => { openWish(); ask(words); }} onAdd={addReady} />
      )}
      {canWish && panel.slot && createPortal(
        <KiWish key={`wish-${key}`} wish={wish} empty={empty} kit={kit} picked={cards.find((c) => c.id === target)} focus={focus}
          onAsk={ask} onCancel={() => store.cancel(key)} onDismiss={() => store.dismiss(key)} onUnpick={() => setTarget(null)} onAdd={addReady} onSettings={() => { kiPanel.close(); onAiSettings(); }} />, panel.slot)}

      {wish.busy && !simple && (
        <div role="status" className="ki-building rounded-2xl border border-orange-400/50 p-4">
          <p className="flex items-center gap-2 text-sm text-orange-100"><EditMark size={20} />{t('kidash.working')}</p>
          {[55, 90, 75].map((w) => <i key={w} style={{ width: `${w}%` }} />)}
        </div>
      )}

      {simple && <PhoneEdit sections={sections} ctx={ctx} fresh={fresh} naming={naming} onUpdate={(id, part) => update(id, part)} onRemove={remove}
        canStep={(id, by) => stepCard(cards, groups, id, by) !== cards} onStep={step} canStepGroup={(id, by) => stepGroup(cards, groups, id, by) !== cards} onStepGroup={moveGroupBy}
        onNaming={setNaming} onRename={rename} onAdd={(group) => setPicker({ group })} onDissolve={dissolve} />}

      {!simple && sections.length > 0 && (
        <Short.Provider value={top ? PHONE_ROWS : 0}>
        <div key={board.id} className="space-y-3">
          {sections.map(({ group, cards: row }, i) => (group ? (
            <CardGroup key={group.id} group={group} editing={editing} naming={naming === group.id} count={row.length}
              color={GROUP_COLORS[group.color] ? group.color : COLOR_NAMES[groups.indexOf(group) % COLOR_NAMES.length]}
              slot={drag?.kind === 'group' && drag.id === group.id} onGrab={grab('group', group.id)} onMove={(by) => moveGroupBy(group.id, by)}
              onColor={(color) => setGroup(group.id, { color })} onNaming={() => setNaming(group.id)}
              onRename={(title) => rename(group, title)}
              onAdd={() => setPicker({ group: group.id })} onDissolve={() => dissolve(group.id)}>
              {row.length ? grid(row) : <p className="rounded-xl border border-dashed border-slate-700 py-8 text-center text-sm text-slate-500">{t('kidash.drag_here')}</p>}
            </CardGroup>
          ) : <div key={`run${i}`}>{grid(row)}</div>))}
          {drag?.kind === 'card' && cards.find((c) => c.id === drag.id)?.group && (
            <div data-drop="out" className="fixed bottom-24 left-1/2 -translate-x-1/2 z-[36] rounded-xl border border-dashed border-slate-600 bg-slate-900 px-6 py-3 text-sm text-slate-300 shadow-2xl whitespace-nowrap">{t('kidash.drop_out')}</div>
          )}
        </div>
        </Short.Provider>
      )}
      {top && sim && ctx.simPanel && <Fold title={t('phone.about')}>{ctx.simPanel}</Fold>}

      <p role="status" className="sr-only">{said}</p>
      {editing && (
        <EditBar canUndo={past.steps.length > 0} onUndo={back} onAdd={() => setPicker({ group: null })} groupsFull={groups.length >= MAX_GROUPS}
          onGroup={addGroup} onReset={reset} onCancel={cancel} onDone={finish} />
      )}
      {proposal && <ProposalBar busy={wish.busy} onAccept={accept} onDiscard={discard} onMore={openWish} />}
      {picking}
    </div>
  );
}
