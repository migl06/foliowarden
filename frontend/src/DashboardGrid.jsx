// The one grid of a dashboard: normal and AI cards side by side, also in groups. While editing they are dragged by their
// headers; AI cards can also be pulled to any width and height.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, GripVertical, MessageSquarePlus, Pencil, Plus, Settings2, Trash2, Ungroup } from 'lucide-react';
import { CardBody } from './KiCards';
import { WIDGETS } from './widgets';
import { Reveal } from './anim';
import { COLS } from './cardLayout';
import { known, preset, t } from './i18n';

const SETTLE_MS = 200;
// An AI card's width counts in quarters of a wide window (1 to 4, any value in between), its height in pixels.
// Both are free; close to an edge or the size of another card they snap, so that cards still line up.
const W_MIN = 0.7, H_MIN = 120, H_MAX = 800, ROW = 4, GAP = 12, SNAP = 10, KEY_STEP = 20;
const clampH = (h) => Math.min(H_MAX, Math.max(H_MIN, Math.round(h / ROW) * ROW));
const colsPer = () => (window.matchMedia('(min-width: 80rem)').matches ? COLS / 4 : COLS / 2); // two quarters fill a narrower window
const snap = (v, marks) => marks.reduce((best, m) => (Math.abs(m - v) <= SNAP && Math.abs(m - v) < Math.abs(best - v) ? m : best), v);

/** What a drag needs to know about the grid and the other cards, measured once when it starts. */
function measureGrid(card, width) {
  const grid = card.parentElement, per = colsPer();
  const unit = grid.clientWidth / COLS, box = card.getBoundingClientRect(), area = grid.getBoundingClientRect();
  const others = [...grid.children].filter((c) => c !== card).map((c) => c.getBoundingClientRect());
  const px = (w) => Math.min(COLS, Math.round(w * per)) * unit - GAP;
  return {
    px, full: COLS * unit - GAP, toRight: area.right - GAP - box.left,
    widthOf: (w) => (Math.abs(w - px(width)) < unit / 2 ? width : Math.round((Math.round((w + GAP) / unit) / per) * 1000) / 1000),
    widths: others.flatMap((o) => [o.width, o.right - box.left]),
    heights: others.flatMap((o) => [o.height, o.bottom - box.top]),
  };
}

// the system's resize arrows look dated on many desktops
const CURSOR = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="#020617" stroke-width="5"/><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="white" stroke-width="2"/></svg>')}") 12 12, nwse-resize`; // i18n-ok

/** Corner at the bottom right. While it is dragged an empty frame follows the pointer; on release it glides to the nearest step. */
function ResizeCorner({ width, height, frame, onFrame, onDone }) {
  const drag = useRef(null);
  const down = (e) => {
    if (e.button !== 0 || frame || window.innerWidth < 768) return;
    const card = e.currentTarget.closest('section');
    const g = measureGrid(card, width);
    const from = card.offsetWidth, tall = card.offsetHeight;
    // a card at the right edge has little room to pull into: there a short pull goes further and the frame grows to the left
    const room = Math.max(10, (window.innerWidth - e.clientX) * 0.8);
    drag.current = { ...g, x: e.clientX, y: e.pageY, from, tall, squeeze: Math.max(1, (g.full - from) / room) };
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
    show(from, tall);
  };
  const show = (w, h, settle = false) => {
    const g = drag.current;
    const toW = Math.abs(w - g.from) < SNAP ? g.from : Math.min(g.full, snap(w, g.widths));
    const kept = Math.abs(h - g.tall) < SNAP; // a pull sideways leaves the height alone
    const toH = kept ? g.tall : clampH(snap(h, g.heights));
    g.next = { width: g.widthOf(toW), height: kept ? height : toH };
    const at = (v) => ({ w: v, left: Math.min(0, g.toRight - v) });
    onFrame({ ...at(settle ? g.px(g.next.width) : w), h: settle ? toH : h, target: { ...at(g.px(g.next.width)), h: toH }, settle });
  };
  const move = (e) => {
    const g = drag.current;
    if (!g) return;
    if (e.clientY > window.innerHeight - 24) window.scrollBy(0, 16);
    const dx = e.clientX - g.x;
    show(Math.min(g.full, Math.max(g.px(W_MIN), g.from + (dx > 0 ? dx * g.squeeze : dx))), Math.min(H_MAX, Math.max(H_MIN, g.tall + e.pageY - g.y)));
  };
  const end = (keep) => () => {
    const g = drag.current;
    if (!g) return;
    if (!keep) show(g.from, g.tall);
    const next = keep ? g.next : { width, height };
    show(g.px(next.width), next.height || g.tall, true);
    drag.current = null;
    setTimeout(() => onDone(next), SETTLE_MS);
  };
  const key = (e) => {
    const by = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key];
    if (!by) return;
    e.preventDefault();
    const card = e.currentTarget.closest('section');
    const g = measureGrid(card, width);
    const [dw, dh] = by;
    if (dw) onDone({ width: Math.min(4, Math.max(W_MIN, g.widthOf(card.offsetWidth + dw * KEY_STEP))), height });
    else onDone({ width, height: clampH(card.offsetHeight + dh * KEY_STEP) });
  };
  return (
    <button type="button" title={t('kidash.resize')} aria-label={t('kidash.resize_keys')} onPointerDown={down} onPointerMove={move} onPointerUp={end(true)} onPointerCancel={end(false)} onKeyDown={key}
      onDoubleClick={() => onDone({ width, height: 0 })}
      style={{ cursor: CURSOR, ...(frame && { right: 'auto', bottom: 'auto', left: frame.left + frame.w - 33, top: frame.h - 33, transition: frame.settle ? `left ${SETTLE_MS}ms ease-out, top ${SETTLE_MS}ms ease-out` : 'none' }) }}
      className={`absolute z-10 bottom-0 right-0 w-8 h-8 flex items-end justify-end p-1.5 touch-none outline-none ${frame ? 'text-white' : 'text-white/25 group-hover:text-white/70 hover:!text-white focus-visible:text-white transition-colors'}`}>
      <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M12.5 2v2.5a8 8 0 0 1-8 8H2" /></svg>
    </button>
  );
}

/** What lies under the pointer, seen from the card or group being dragged: where would a drop put it? */
function dropTarget(kind, node, x, y) {
  const own = kind === 'card' && node.parentElement.closest('[data-drop="group"]'); // the group the card comes from
  for (const el of document.elementsFromPoint(x, y)) {
    let hit = el.closest('[data-drop]');
    if (!hit || node.contains(hit)) continue;
    if (kind === 'group') hit = hit.closest('[data-drop="group"]') || hit; // a group goes around other groups, never into them
    const { drop, id } = hit.dataset, box = hit.getBoundingClientRect();
    const full = box.width > hit.parentElement.clientWidth * 0.9; // nothing beside it: above or below
    if (drop === 'card') return { card: id, after: full ? y > box.top + box.height / 2 : x > box.left + box.width / 2 };
    if (drop === 'group') return kind === 'group' ? { group: id, after: y > box.top + box.height / 2 } : { group: id };
    if (kind === 'card') return {}; // the field for "out of the group"
  }
  if (!own) return null;
  // free space outside its group: out of it, above or below depending on where it is let go
  const box = own.getBoundingClientRect();
  return y >= box.top && y <= box.bottom ? null : { beside: own.dataset.id, after: y > box.bottom };
}

/** Dragging cards and groups by their headers. Pointer events, so that it also works with a finger. */
export function useDrag(onDrop) {
  const [drag, setDrag] = useState(null); // {kind, id, dx, dy, to}
  const stop = useRef(null);
  useEffect(() => () => stop.current?.(), []);
  const handle = (kind, id) => (e) => {
    if (e.button !== 0 || stop.current || e.target.closest('button, input')) return;
    const node = e.currentTarget.closest('[data-drop]'), x = e.pageX, y = e.pageY;
    let now = null;
    const move = (ev) => {
      if (!now && Math.hypot(ev.pageX - x, ev.pageY - y) < 6) return; // a click is not a drag
      if (ev.clientY > window.innerHeight - 40) window.scrollBy(0, 16);
      else if (ev.clientY < 90) window.scrollBy(0, -16);
      now = { kind, id, dx: ev.clientX + window.scrollX - x, dy: ev.clientY + window.scrollY - y, to: dropTarget(kind, node, ev.clientX, ev.clientY) };
      setDrag(now);
    };
    const end = (keep) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', cancel);
      window.removeEventListener('keydown', esc);
      stop.current = null;
      setDrag(null);
      if (keep && now?.to) onDrop(kind, id, now.to);
    };
    const up = () => end(true), cancel = () => end(false), esc = (ev) => ev.key === 'Escape' && end(false);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    window.addEventListener('keydown', esc);
    stop.current = () => end(false);
    e.preventDefault(); // no text selection while pulling
  };
  return [drag, handle];
}

const dragStyle = (drag) => drag && { transform: `translate(${drag.dx}px, ${drag.dy}px)`, transition: 'none' }; // i18n-ok

const SPAN_LABELS = { 1: 'size.narrow', 2: 'size.medium', 3: 'size.wide', 4: 'size.full' };
const btn = 'p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800 disabled:opacity-30';
const marker = (side) => side && <div className={`absolute inset-y-0 w-1 rounded-full bg-sky-400 ${side === 'after' ? '-right-2' : '-left-2'}`} />;
const lifted = 'z-40 !bg-slate-900 shadow-2xl shadow-black/60 !border-sky-500/70 opacity-90';

function OptionsEditor({ def, opts, onChange }) {
  if (!def.options.length) return <p className="text-xs text-slate-500">{t('dash.no_options')}</p>;
  return (
    <div className="grid sm:grid-cols-2 gap-3">
      {def.options.map((o) => (
        <label key={o.key} className="text-xs text-slate-400 flex flex-col gap-1">
          {o.label}
          {o.type === 'select' && (
            <select value={opts[o.key]} onChange={(e) => onChange({ ...opts, [o.key]: e.target.value })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100">
              {o.options.map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}
            </select>
          )}
          {o.type === 'number' && (
            <input type="number" value={opts[o.key]} onChange={(e) => onChange({ ...opts, [o.key]: e.target.value })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100" />
          )}
          {o.type === 'toggle' && (
            <button type="button" onClick={() => onChange({ ...opts, [o.key]: !opts[o.key] })}
              className={`rounded-lg px-2 py-1.5 text-sm border text-left ${opts[o.key] ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'bg-slate-800 border-slate-700 text-slate-400'}`}>
              {opts[o.key] ? t('common.on') : t('common.off')}
            </button>
          )}
        </label>
      ))}
    </div>
  );
}

function Arrows({ first, last, onMove }) {
  return (
    <>
      <button className={btn} title={t('dash.forward')} disabled={first} onClick={() => onMove(-1)}><ChevronLeft size={15} /></button>
      <button className={btn} title={t('dash.back')} disabled={last} onClick={() => onMove(1)}><ChevronRight size={15} /></button>
    </>
  );
}

export function WidgetCard({ card, column, ctx, editing, first, last, delay, drag, side, onGrab, onUpdate, onMove, onRemove }) {
  const def = WIDGETS[card.type];
  const [showOpts, setShowOpts] = useState(false);
  const Comp = def.Comp;
  return (
    <Reveal as="section" delay={delay} data-ki={`widget:${card.type}`} data-drop="card" data-id={card.id}
      style={{ gridColumn: `span ${column}`, ...dragStyle(drag) }}
      className={`relative @container min-w-0 mr-3 rounded-2xl border bg-slate-900/60 backdrop-blur p-4 ${drag ? lifted : editing ? 'border-sky-500/40 border-dashed' : 'border-slate-800'}`}>
      {marker(side)}
      <header onPointerDown={editing ? onGrab : undefined} title={editing ? t('kidash.drag') : undefined}
        className={`flex items-center gap-2 mb-3 ${editing ? `touch-none select-none ${drag ? 'cursor-grabbing' : 'cursor-grab'}` : ''}`}>
        {editing && <GripVertical size={16} className="shrink-0 text-slate-600" />}
        <h3 className="min-w-0 text-[13px] font-semibold uppercase tracking-wider text-slate-400">{(ctx.book === 'live' && def.liveTitle) || (ctx.account === 'sim' && def.simTitle) || def.title}</h3>
        {editing && (
          <div className="ml-auto flex shrink-0 items-center">
            <Arrows first={first} last={last} onMove={onMove} />
            <button title={t('common.settings')} onClick={() => setShowOpts((v) => !v)} className={`${btn} ${showOpts ? 'text-sky-300' : ''}`}><Settings2 size={15} /></button>
            <button title={t('common.remove')} onClick={onRemove} className={`${btn} hover:text-rose-300`}><Trash2 size={14} /></button>
          </div>
        )}
      </header>
      {editing && showOpts && (
        <div className="mb-4 p-3 rounded-xl bg-slate-950/60 border border-slate-800 space-y-3">
          <div>
            <div className="text-xs text-slate-400 mb-1.5">{t('dash.width')}</div>
            <div className="flex flex-wrap gap-1.5">
              {[1, 2, 3, 4].map((s) => (
                <button key={s} onClick={() => onUpdate({ span: s })}
                  className={`px-3 py-1 rounded-lg text-xs border ${card.span === s ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>{t(SPAN_LABELS[s])}</button>
              ))}
            </div>
          </div>
          <OptionsEditor def={def} opts={card.opts} onChange={(opts) => onUpdate({ opts })} />
        </div>
      )}
      {card.type === 'signals' && !ctx.advisor?.data?.bell
        ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_notify')}</p>
        : ctx.account === 'sim' && def.realOnly
        ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_broker')}</p>
        : <Comp ctx={ctx} opts={card.opts} onOpts={(opts) => onUpdate({ opts })} />}
    </Reveal>
  );
}

export function KiCard({ card, column, d, editing, fresh, marked, first, last, delay, drag, side, onGrab, onMark, onMove, onSize, onRemove }) {
  const [frame, setFrame] = useState(null); // the empty frame while the corner is being dragged
  const spec = useMemo(() => ({ ...card.ki, height: card.height }), [card.ki, card.height]);
  const body = useMemo(() => <CardBody card={spec} d={d} />, [spec, d]); // not drawn again for every pixel
  const title = known('kid', card.ki.title);
  const fixed = !!card.height;
  // a set height is the least one: in its row the card is as tall as its neighbours, its content never makes it taller
  return (
    <Reveal as="section" delay={delay} data-drop="card" data-id={card.id}
      style={{ gridColumn: `span ${column}`, minHeight: card.height || undefined, ...dragStyle(drag) }}
      className={`group relative flex flex-col min-w-0 mr-3 rounded-2xl border bg-slate-900/60 ${drag ? lifted : ''} ${frame ? 'z-30 !border-transparent !bg-transparent select-none' : marked ? 'border-sky-500/70' : fresh ? 'border-emerald-500/50' : editing ? 'border-sky-500/40 border-dashed' : 'border-slate-800'}`}>
      {marker(side)}
      <div className={`@container flex flex-col p-4 ${fixed ? 'absolute inset-0' : 'flex-1'}`}>
        <header onPointerDown={editing ? onGrab : undefined} title={editing ? t('kidash.drag') : undefined}
          className={`flex items-start gap-2 mb-3 ${editing ? `touch-none select-none ${drag ? 'cursor-grabbing' : 'cursor-grab'}` : ''} ${frame ? 'invisible' : ''}`}>
          {editing && <GripVertical size={16} className="shrink-0 mt-0.5 text-slate-600" />}
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
            <p className="text-[11px] leading-snug text-slate-500 mt-0.5">{d?.note || ''}</p>
          </div>
          <div className={`flex shrink-0 -mr-1.5 -mt-1 ${editing ? '' : 'opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity'}`}>
            <button className={`${btn} ${marked ? 'text-sky-300' : ''}`} title={t('kidash.edit_words')} onClick={onMark}><MessageSquarePlus size={15} /></button>
            {editing && <>
              <Arrows first={first} last={last} onMove={onMove} />
              <button className={`${btn} hover:text-rose-300`} title={t('common.delete')} onClick={onRemove}><Trash2 size={14} /></button>
            </>}
          </div>
        </header>
        <div className={`${fixed ? 'flex-1 min-h-0 overflow-auto' : ''} ${frame ? 'invisible' : ''}`}>{body}</div>
      </div>
      {frame && <>
        <div className="absolute -top-px rounded-2xl border border-slate-600 bg-slate-800/40" style={{ left: frame.target.left - 1, width: frame.target.w, height: frame.target.h }} />
        <div className="absolute -top-px rounded-2xl border border-white/80 bg-slate-900 shadow-2xl shadow-black/60 p-4 overflow-hidden"
          style={{ left: frame.left - 1, width: frame.w, height: frame.h, transition: frame.settle ? `left ${SETTLE_MS}ms ease-out, width ${SETTLE_MS}ms ease-out, height ${SETTLE_MS}ms ease-out` : 'none' }}>
          <div className="text-sm font-semibold text-slate-200 truncate">{title}</div>
          <span className="absolute bottom-2.5 right-10 px-2 py-0.5 rounded-md bg-white text-slate-950 text-xs font-medium tabular-nums">{Math.round(frame.target.w)} × {Math.round(frame.target.h)}</span>
        </div>
      </>}
      {editing && <ResizeCorner width={card.span} height={card.height || 0} frame={frame} onFrame={setFrame}
        onDone={(size) => { setFrame(null); if (size.width !== card.span || size.height !== (card.height || 0)) onSize(size); }} />}
    </Reveal>
  );
}

// written out in full, Tailwind only builds classes it finds as text
export const GROUP_COLORS = {
  sky: { frame: 'border-sky-400/30 from-sky-500/15', title: 'text-sky-100', dot: 'bg-sky-400', badge: 'bg-sky-400/15 text-sky-200' },
  violet: { frame: 'border-violet-400/30 from-violet-500/15', title: 'text-violet-100', dot: 'bg-violet-400', badge: 'bg-violet-400/15 text-violet-200' },
  emerald: { frame: 'border-emerald-400/30 from-emerald-500/15', title: 'text-emerald-100', dot: 'bg-emerald-400', badge: 'bg-emerald-400/15 text-emerald-200' },
  amber: { frame: 'border-amber-400/30 from-amber-500/15', title: 'text-amber-100', dot: 'bg-amber-400', badge: 'bg-amber-400/15 text-amber-200' },
  rose: { frame: 'border-rose-400/30 from-rose-500/15', title: 'text-rose-100', dot: 'bg-rose-400', badge: 'bg-rose-400/15 text-rose-200' },
  teal: { frame: 'border-teal-400/30 from-teal-500/15', title: 'text-teal-100', dot: 'bg-teal-400', badge: 'bg-teal-400/15 text-teal-200' },
};
export const COLOR_NAMES = Object.keys(GROUP_COLORS);

export const groupName = (g) => known('kid', preset(`view.${g.id}`, g.title)); // former sections keep their preset names

/** Cards that belong together: a tinted frame over the full width with its own grid. */
export function CardGroup({ group, color, count, editing, drag, into, side, naming, onGrab, onNaming, onRename, onColor, onDissolve, onAdd, children }) {
  const tint = GROUP_COLORS[color];
  return (
    <section id={`group-${group.id}`} data-drop="group" data-id={group.id} style={dragStyle(drag)}
      className={`relative rounded-3xl border bg-gradient-to-b to-slate-900/20 p-3 transition-colors scroll-mt-20 ${tint.frame} ${drag ? 'z-40 !bg-slate-900 shadow-2xl shadow-black/60 opacity-90' : into ? 'ring-2 ring-white/40' : ''}`}>
      {side && <div className={`absolute inset-x-0 h-1 rounded-full bg-sky-400 ${side === 'after' ? '-bottom-2' : '-top-2'}`} />}
      <header onPointerDown={editing ? onGrab : undefined} title={editing ? t('kidash.drag_group') : undefined}
        className={`flex flex-wrap items-center gap-2.5 px-2 pt-0.5 pb-3 ${editing ? `touch-none select-none ${drag ? 'cursor-grabbing' : 'cursor-grab'}` : ''}`}>
        <span className={`w-2.5 h-2.5 shrink-0 rounded-full ${tint.dot}`} />
        {naming ? (
          <input autoFocus defaultValue={groupName(group)} maxLength={40} aria-label={t('kidash.group_name')} onFocus={(e) => e.target.select()}
            onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = groupName(group); e.target.blur(); } }}
            onBlur={(e) => onRename(e.target.value.trim())} className="px-2 py-0.5 rounded-lg text-sm font-semibold bg-slate-800 border border-sky-500/50 outline-none w-56" />
        ) : <h3 className={`text-[15px] font-semibold tracking-tight ${tint.title}`} onDoubleClick={editing ? onNaming : undefined}>{groupName(group)}</h3>}
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium tabular-nums ${tint.badge}`}>{count}</span>
        {editing && (
          <div className="ml-auto flex flex-wrap items-center">
            {COLOR_NAMES.map((n) => (
              <button key={n} title={t('kidash.group_color')} aria-label={t('kidash.color', { n })} aria-pressed={n === color} onClick={() => onColor(n)} className="p-1">
                <span className={`block w-3 h-3 rounded-full ${GROUP_COLORS[n].dot} ${n === color ? 'ring-2 ring-white/80' : 'opacity-60 hover:opacity-100'}`} />
              </button>
            ))}
            <span className="w-px h-4 mx-1.5 bg-slate-700" />
            <button className={btn} title={t('dash.add_widget')} onClick={onAdd}><Plus size={15} /></button>
            <button className={btn} title={t('kidash.group_rename')} onClick={onNaming}><Pencil size={14} /></button>
            <button className={btn} title={t('kidash.group_dissolve')} onClick={onDissolve}><Ungroup size={15} /></button>
          </div>
        )}
      </header>
      {children}
    </section>
  );
}
