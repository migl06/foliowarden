import { load as fetchNow, peek, put, useData } from './cache';
import { Placeholder } from './Placeholder';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  Sparkles, Send, Loader2, Trash2, ChevronLeft, ChevronRight, Pencil, Undo2, Plus, X, CircleCheck, CircleAlert, CircleHelp, MessageSquarePlus, LayoutGrid, Group, Ungroup,
} from 'lucide-react';
import { LineChart, BarChart, Donut, HBars } from './charts';
import { PALETTE, compactEur, eur, monthLabel, num, pct, shortDate, tone, toDeDate } from './utils';
import { confirmDialog } from './dialog';
import { moveCard, moveGroup, segments, ungroup } from './kiLayout';

const EXAMPLES = [
  'Gewinne nach Branche als Balken, daneben die Verteilung',
  'Mein Depot gegen DAX und MSCI World dieses Jahr',
  'Käufe und Verkäufe pro Monat',
  'Welche Quartalszahlen stehen an?',
];
const STATUS = {
  done: { Icon: CircleCheck, cls: 'border-emerald-500/30 bg-emerald-500/[0.06]', icon: 'text-emerald-400' },
  partly: { Icon: CircleAlert, cls: 'border-amber-500/30 bg-amber-500/[0.06]', icon: 'text-amber-300' },
  impossible: { Icon: CircleAlert, cls: 'border-amber-500/30 bg-amber-500/[0.06]', icon: 'text-amber-300' },
  question: { Icon: CircleHelp, cls: 'border-sky-500/30 bg-sky-500/[0.06]', icon: 'text-sky-300' },
  error: { Icon: CircleAlert, cls: 'border-rose-500/30 bg-rose-500/[0.06]', icon: 'text-rose-300' },
};

const post = async (url, body) => {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Der Server hat nicht geantwortet.');
  return d;
};

const SIGNED = /^(profit|profit_pct|day_change|day_pct|gain|twr|ki_twr|regel_twr|dax|msci|sp500|realized|since_added_pct)$/;
const plainPct = (v, d = 1) => (v == null ? '–' : `${num(v, d)} %`);
/** Formats a value by the type the server names. */
const fmt = (v, type, signed) => {
  if (v == null || v === '') return '–';
  if (type === 'eur') return signed && v > 0 ? `+${eur(v)}` : eur(v);
  if (type === 'pct') return signed ? pct(v) : plainPct(v);
  if (type === 'int') return num(v, 0);
  if (type === 'num') return num(v, Number.isInteger(v) ? 0 : 2);
  if (type === 'date') return toDeDate(String(v).slice(0, 10));
  if (type === 'month') return monthLabel(v);
  return String(v);
};

/** Gives its child the height that is left in a card of fixed height; otherwise the usual one. */
function Fill({ on, usual, children }) {
  const ref = useRef(null);
  const [h, setH] = useState(usual);
  useLayoutEffect(() => {
    if (!on) return undefined;
    const o = new ResizeObserver(() => setH(ref.current.clientHeight));
    o.observe(ref.current);
    return () => o.disconnect();
  }, [on]);
  if (!on) return children(usual);
  return <div ref={ref} className="relative flex-1 min-h-[100px]"><div className="absolute inset-x-0 top-0">{children(Math.max(100, h))}</div></div>;
}

function CardBody({ card, d }) {
  const fixed = !!card.height;
  const scroll = fixed ? '' : 'max-h-[28rem]'; // a card of fixed height scrolls as a whole
  if (!d) return <div className="py-10 flex justify-center"><Loader2 size={18} className="animate-spin text-slate-600" /></div>;
  if (d.error) return <p className="text-sm text-amber-200/90 py-4">{d.error}</p>;
  if (!d.rows.length) return <p className="text-sm text-slate-500 py-4">Dazu gibt es gerade keine Daten.</p>;
  const kind = d.kind || card.kind;
  const [first, second] = d.columns;
  if (kind === 'number') {
    const field = card.aggregate === 'count' ? '' : card.fields[0];
    const signed = SIGNED.test(field);
    const v = d.rows[0].value;
    return <div className={`text-3xl font-semibold tabular-nums ${signed ? tone(v) : 'text-slate-100'}`}>{fmt(v, first.type, signed)}</div>;
  }
  if (kind === 'line') {
    const percent = second.type === 'pct';
    const axis = (x) => (first.type === 'month' || String(x).length === 7 ? monthLabel(x) : shortDate(x));
    if (d.rows.length < 2) return <p className="text-sm text-slate-500 py-4">Für eine Linie gibt es noch zu wenige Tage.</p>;
    const lines = d.columns.slice(1);
    return (
      <div className={fixed ? 'h-full flex flex-col' : ''}>
        {lines.length > 1 && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 mb-2 text-xs text-slate-400">
            {lines.map((c, i) => {
              const last = d.rows[d.rows.length - 1][c.key];
              return <span key={c.key} className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />{c.label}<span className={`tabular-nums ${SIGNED.test(c.key) ? tone(last) : 'text-slate-200'}`}>{fmt(last, c.type, SIGNED.test(c.key))}</span></span>;
            })}
          </div>
        )}
        <Fill on={fixed} usual={260}>{(height) => <LineChart data={d.rows.map((r) => ({ ...r, date: r[first.key] }))} series={lines.map((c, i) => ({ key: c.key, label: c.label, color: PALETTE[i % PALETTE.length], area: lines.length === 1 }))}
          height={height} zeroLine={lines.every((c) => SIGNED.test(c.key))} xFormat={axis} yFormat={percent ? (v) => plainPct(v, 0) : second.type === 'eur' ? compactEur : (v) => num(v, 0)}
          tipFormat={(v) => fmt(v, second.type, SIGNED.test(second.key))} />}</Fill>
      </div>
    );
  }
  if (kind === 'table') {
    return (
      <div className={`overflow-x-auto ${fixed ? '' : 'overflow-y-auto'} ${scroll} -mx-1`}>
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-slate-900"><tr className="text-xs text-slate-500">
            {d.columns.map((c, i) => <th key={c.key} className={`font-medium py-1.5 px-1 whitespace-nowrap ${i && !['text', 'date', 'month'].includes(c.type) ? 'text-right' : 'text-left'}`}>{c.label}</th>)}
          </tr></thead>
          <tbody className="divide-y divide-slate-800/70">
            {d.rows.map((r, k) => (
              <tr key={k}>{d.columns.map((c, i) => {
                const signed = SIGNED.test(c.key), text = ['text', 'date', 'month'].includes(c.type);
                return <td key={c.key} className={`py-1.5 px-1 ${i && !text ? 'text-right tabular-nums whitespace-nowrap' : ''} ${signed ? tone(r[c.key]) : i ? 'text-slate-300' : 'text-slate-200'}`}>{fmt(r[c.key], c.type, signed)}</td>;
              })}</tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  const signed = SIGNED.test(second.key);
  const rows = d.rows.map((r) => ({ label: fmt(r[first.key], first.type), value: r[second.key] ?? 0 }));
  const show = (v) => fmt(v, second.type, signed);
  if (kind === 'donut' && second.type === 'eur') return <Donut slices={rows} centerTop="Summe" centerBottom={eur(rows.reduce((s, r) => s + r.value, 0), 0)} />;
  if (kind === 'column') return <Fill on={fixed} usual={220}>{(height) => <BarChart data={rows} height={height} colorByTone={signed} format={second.type === 'eur' ? compactEur : show} tipFormat={show} />}</Fill>;
  return <div className={`${scroll} overflow-y-auto pr-1`}><HBars rows={rows} format={show} colorByTone={signed} /></div>;
}

const SETTLE_MS = 200;
// A card's width counts in quarters of a wide window (1 to 4, any value in between), its height in pixels.
// Both are free; close to an edge or the size of another card they snap, so that cards still line up.
const COLS = 120, W_MIN = 0.7, H_MIN = 120, H_MAX = 800, ROW = 4, GAP = 12, SNAP = 10, KEY_STEP = 20;
const clampH = (h) => Math.min(H_MAX, Math.max(H_MIN, Math.round(h / ROW) * ROW));
const colsPer = () => (window.matchMedia('(min-width: 80rem)').matches ? COLS / 4 : COLS / 2); // two quarters fill a narrower window
const spanOf = (w, per) => `span ${Math.min(COLS, Math.round(w * per))}`;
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
const CURSOR = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="#020617" stroke-width="5"/><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="white" stroke-width="2"/></svg>')}") 12 12, nwse-resize`;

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
    <button type="button" title="Ziehen für Breite und Höhe, Doppelklick: Höhe automatisch" aria-label="Größe ändern, Pfeiltasten" onPointerDown={down} onPointerMove={move} onPointerUp={end(true)} onPointerCancel={end(false)} onKeyDown={key}
      onDoubleClick={() => onDone({ width, height: 0 })}
      style={{ cursor: CURSOR, ...(frame && { right: 'auto', bottom: 'auto', left: frame.left + frame.w - 33, top: frame.h - 33, transition: frame.settle ? `left ${SETTLE_MS}ms ease-out, top ${SETTLE_MS}ms ease-out` : 'none' }) }}
      className={`absolute z-10 bottom-0 right-0 w-8 h-8 flex items-end justify-end p-1.5 touch-none outline-none ${frame ? 'text-white' : 'text-white/25 group-hover:text-white/70 hover:!text-white focus-visible:text-white transition-colors'}`}>
      <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M12.5 2v2.5a8 8 0 0 1-8 8H2" /></svg>
    </button>
  );
}

/** How many of the grid's fine rows a card covers, so that cards of any height stack without holes. */
function useRows() {
  const ref = useRef(null);
  const [rows, setRows] = useState(60);
  useLayoutEffect(() => {
    const measure = () => setRows(Math.ceil((ref.current.offsetHeight + GAP) / ROW));
    measure();
    const o = new ResizeObserver(measure);
    o.observe(ref.current);
    return () => o.disconnect();
  }, []);
  return [ref, rows];
}

/** What lies under the pointer, seen from the card or group being dragged: where would a drop put it? */
function dropTarget(kind, node, x, y) {
  const own = kind === 'card' && node.parentElement.closest('[data-drop="group"]'); // the group the card comes from
  for (const el of document.elementsFromPoint(x, y)) {
    let t = el.closest('[data-drop]');
    if (!t || node.contains(t)) continue;
    if (kind === 'group') t = t.closest('[data-drop="group"]') || t; // a group goes around other groups, never into them
    const { drop, id } = t.dataset, box = t.getBoundingClientRect();
    if (drop === 'card') return { card: id, after: x > box.left + box.width / 2 };
    if (drop === 'group') return kind === 'group' ? { group: id, after: y > box.top + box.height / 2 } : { group: id };
    if (kind === 'card') return {}; // the field for "out of the group"
  }
  if (!own) return null;
  // free space outside its group: out of it, above or below depending on where it is let go
  const box = own.getBoundingClientRect();
  return y >= box.top && y <= box.bottom ? null : { beside: own.dataset.id, after: y > box.bottom };
}

/** Dragging cards and groups by their headers. Pointer events, so that it also works with a finger. */
function useDrag(onDrop) {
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

const dragStyle = (drag) => drag && { transform: `translate(${drag.dx}px, ${drag.dy}px)`, transition: 'none' };

function KiCard({ card, d, fresh, marked, first, last, drag, side, onGrab, onMark, onMove, onSize, onRemove }) {
  const [ref, rows] = useRows();
  const [frame, setFrame] = useState(null); // the empty frame while the corner is being dragged
  const body = useMemo(() => <CardBody card={card} d={d} />, [card, d]); // not drawn again for every pixel
  const btn = 'p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800 disabled:opacity-30';
  return (
    <section ref={ref} data-drop="card" data-id={card.id} style={{ gridRowEnd: `span ${rows}`, height: card.height || undefined, '--md': spanOf(card.width, COLS / 2), '--xl': spanOf(card.width, COLS / 4), ...dragStyle(drag) }}
      className={`group relative @container flex flex-col self-start min-w-0 mr-3 [grid-column:span_120] md:[grid-column:var(--md)] xl:[grid-column:var(--xl)] rounded-2xl border bg-slate-900/60 p-4 transition-colors ${drag ? 'z-40 !bg-slate-900 shadow-2xl shadow-black/60 !border-sky-500/70 opacity-90' : ''} ${frame ? 'z-30 !border-transparent !bg-transparent select-none' : marked ? 'border-sky-500/70' : fresh ? 'border-emerald-500/50' : 'border-slate-800'}`}>
      {side && <div className={`absolute inset-y-0 w-1 rounded-full bg-sky-400 ${side === 'after' ? '-right-2' : '-left-2'}`} />}
      <header onPointerDown={onGrab} title="Ziehen zum Verschieben" className={`flex items-start gap-2 mb-3 touch-none select-none ${drag ? 'cursor-grabbing' : 'cursor-grab'} ${frame ? 'invisible' : ''}`}>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-slate-200">{card.title}</h3>
          <p className="text-[11px] leading-snug text-slate-500 mt-0.5">{d?.note || ''}</p>
        </div>
        <div className="flex shrink-0 -mr-1.5 -mt-1 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity">
          <button className={`${btn} ${marked ? 'text-sky-300' : ''}`} title="Mit Worten ändern" onClick={onMark}><MessageSquarePlus size={15} /></button>
          <button className={btn} title="Nach vorn" disabled={first} onClick={() => onMove(-1)}><ChevronLeft size={15} /></button>
          <button className={btn} title="Nach hinten" disabled={last} onClick={() => onMove(1)}><ChevronRight size={15} /></button>
          <button className={`${btn} hover:text-rose-300`} title="Löschen" onClick={onRemove}><Trash2 size={14} /></button>
        </div>
      </header>
      <div className={`${card.height ? 'flex-1 min-h-0 overflow-auto' : ''} ${frame ? 'invisible' : ''}`}>{body}</div>
      {frame && <>
        <div className="absolute -top-px rounded-2xl border border-slate-600 bg-slate-800/40" style={{ left: frame.target.left - 1, width: frame.target.w, height: frame.target.h }} />
        <div className="absolute -top-px rounded-2xl border border-white/80 bg-slate-900 shadow-2xl shadow-black/60 p-4 overflow-hidden"
          style={{ left: frame.left - 1, width: frame.w, height: frame.h, transition: frame.settle ? `left ${SETTLE_MS}ms ease-out, width ${SETTLE_MS}ms ease-out, height ${SETTLE_MS}ms ease-out` : 'none' }}>
          <div className="text-sm font-semibold text-slate-200 truncate">{card.title}</div>
          <span className="absolute bottom-2.5 right-10 px-2 py-0.5 rounded-md bg-white text-slate-950 text-xs font-medium tabular-nums">{Math.round(frame.target.w)} × {Math.round(frame.target.h)}</span>
        </div>
      </>}
      <ResizeCorner width={card.width} height={card.height || 0} frame={frame} onFrame={setFrame}
        onDone={(size) => { setFrame(null); if (size.width !== card.width || size.height !== (card.height || 0)) onSize(size); }} />
    </section>
  );
}

// written out in full, Tailwind only builds classes it finds as text
const GROUP_COLORS = {
  sky: { frame: 'border-sky-400/30 from-sky-500/15', title: 'text-sky-100', dot: 'bg-sky-400', badge: 'bg-sky-400/15 text-sky-200' },
  violet: { frame: 'border-violet-400/30 from-violet-500/15', title: 'text-violet-100', dot: 'bg-violet-400', badge: 'bg-violet-400/15 text-violet-200' },
  emerald: { frame: 'border-emerald-400/30 from-emerald-500/15', title: 'text-emerald-100', dot: 'bg-emerald-400', badge: 'bg-emerald-400/15 text-emerald-200' },
  amber: { frame: 'border-amber-400/30 from-amber-500/15', title: 'text-amber-100', dot: 'bg-amber-400', badge: 'bg-amber-400/15 text-amber-200' },
  rose: { frame: 'border-rose-400/30 from-rose-500/15', title: 'text-rose-100', dot: 'bg-rose-400', badge: 'bg-rose-400/15 text-rose-200' },
  teal: { frame: 'border-teal-400/30 from-teal-500/15', title: 'text-teal-100', dot: 'bg-teal-400', badge: 'bg-teal-400/15 text-teal-200' },
};
const COLOR_NAMES = Object.keys(GROUP_COLORS);

/** Cards that belong together: a tinted frame over the full width with its own grid. */
function CardGroup({ group, color, count, drag, into, side, naming, onGrab, onNaming, onRename, onColor, onDissolve, children }) {
  const tint = GROUP_COLORS[color];
  const btn = 'p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800';
  return (
    <section data-drop="group" data-id={group.id} style={dragStyle(drag)}
      className={`group/frame relative rounded-3xl border bg-gradient-to-b to-slate-900/20 p-3 transition-colors ${tint.frame} ${drag ? 'z-40 !bg-slate-900 shadow-2xl shadow-black/60 opacity-90' : into ? 'ring-2 ring-white/40' : ''}`}>
      {side && <div className={`absolute inset-x-0 h-1 rounded-full bg-sky-400 ${side === 'after' ? '-bottom-2' : '-top-2'}`} />}
      <header onPointerDown={onGrab} title="Ziehen verschiebt die ganze Gruppe" className={`flex items-center gap-2.5 px-2 pt-0.5 pb-3 touch-none select-none ${drag ? 'cursor-grabbing' : 'cursor-grab'}`}>
        <span className={`w-2.5 h-2.5 shrink-0 rounded-full ${tint.dot}`} />
        {naming ? (
          <input autoFocus defaultValue={group.title} maxLength={40} aria-label="Name der Gruppe" onFocus={(e) => e.target.select()}
            onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = group.title; e.target.blur(); } }}
            onBlur={(e) => onRename(e.target.value.trim())} className="px-2 py-0.5 rounded-lg text-sm font-semibold bg-slate-800 border border-sky-500/50 outline-none w-56" />
        ) : <h3 className={`text-[15px] font-semibold tracking-tight ${tint.title}`} onDoubleClick={onNaming}>{group.title}</h3>}
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium tabular-nums ${tint.badge}`}>{count}</span>
        <div className="ml-auto flex items-center opacity-0 group-hover/frame:opacity-100 focus-within:opacity-100 transition-opacity">
          {COLOR_NAMES.map((n) => (
            <button key={n} title="Farbe der Gruppe" aria-label={`Farbe ${n}`} aria-pressed={n === color} onClick={() => onColor(n)} className="p-1">
              <span className={`block w-3 h-3 rounded-full ${GROUP_COLORS[n].dot} ${n === color ? 'ring-2 ring-white/80' : 'opacity-60 hover:opacity-100'}`} />
            </button>
          ))}
          <span className="w-px h-4 mx-1.5 bg-slate-700" />
          <button className={btn} title="Gruppe umbenennen" onClick={onNaming}><Pencil size={14} /></button>
          <button className={btn} title="Gruppe auflösen (die Karten bleiben)" onClick={onDissolve}><Ungroup size={15} /></button>
        </div>
      </header>
      {children}
    </section>
  );
}

/** Ready-made cards and whole templates: added at once, without the AI. */
function Blocks({ kit, onAdd }) {
  const groups = [...new Set(kit.blocks.map((b) => b.group))];
  const by = Object.fromEntries(kit.blocks.map((b) => [b.id, b]));
  const chip = 'px-3 py-1.5 rounded-lg border border-slate-800 bg-slate-900/60 text-sm text-slate-300 hover:border-sky-500/50 hover:text-sky-200';
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="w-24 text-xs text-slate-500">Vorlagen</span>
        {kit.templates.map((t) => <button key={t.name} className={`${chip} font-medium !text-sky-200 !border-sky-500/30`} onClick={() => onAdd(t.blocks.map((id) => by[id].card))}>{t.name}</button>)}
      </div>
      {groups.map((g) => (
        <div key={g} className="flex items-start gap-2"><span className="w-24 shrink-0 pt-2 text-xs text-slate-500">{g}</span>
          <div className="flex flex-wrap gap-2">{kit.blocks.filter((b) => b.group === g).map((b) => <button key={b.id} className={chip} onClick={() => onAdd([b.card])}>{b.title}</button>)}</div>
        </div>
      ))}
    </div>
  );
}

const NO_KIT = { blocks: [], templates: [] };
const activeBoard = () => { try { return localStorage.getItem('depot.kiBoard'); } catch { return null; } };

/** [key, loader] of the values of these cards. Only what they depend on is in the key: moving or widening reloads nothing. */
function dataRequest(cards) {
  if (!cards.length) return null;
  const wanted = JSON.stringify(cards.map((c) => ({ ...c, width: 1, group: undefined })).sort((a, b) => (a.id < b.id ? -1 : 1)));
  return [`/api/ki/data#${wanted}`, () => post('/api/ki/data', { cards: JSON.parse(wanted) })];
}

/** The request of the dashboard that opens first, once the dashboards are there. */
export function kiDataRequest() {
  const boards = peek('/api/ki/dashboards')?.dashboards;
  return dataRequest((boards?.find((b) => b.id === activeBoard()) || boards?.[0])?.cards || []);
}

/** Dashboard the user builds by saying what they want to see. Claude only chooses the cards; every value comes from the depot data. */
export default function KiDashboard({ refreshSec }) {
  const stored = useData('/api/ki/dashboards');
  const [boards, setBoards] = useState(() => stored.data?.dashboards || null);
  const [active, setActive] = useState(activeBoard);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState(null); // {status, message, cannot, asked}
  const [fresh, setFresh] = useState([]);
  const [suggest, setSuggest] = useState([]); // the AI's questions: put these cards into that group?
  const [target, setTarget] = useState(null); // card the next wish is about
  const [renaming, setRenaming] = useState(false);
  const [undo, setUndo] = useState([]); // earlier states of all dashboards, newest last
  const kit = stored.data ? { blocks: stored.data.blocks, templates: stored.data.templates } : NO_KIT; // ready-made cards
  const [showKit, setShowKit] = useState(false);
  const earlier = useRef({});
  const input = useRef(null);

  useEffect(() => { if (stored.data) setBoards(stored.data.dashboards); }, [stored.data]);
  useEffect(() => {
    if (stored.error && !stored.data) { setBoards([]); setAnswer({ status: 'error', message: 'Die gespeicherten Dashboards konnten nicht geladen werden. Läuft das Backend?' }); }
  }, [stored.error, stored.data]);
  const board = boards?.find((b) => b.id === active) || boards?.[0];
  const cards = useMemo(() => board?.cards || [], [board]);
  const picked = cards.find((c) => c.id === target);
  const groups = useMemo(() => board?.groups || [], [board]);
  const [naming, setNaming] = useState(null); // group whose name is being typed

  // values are calculated by the server from the current depot data, without the AI
  const request = dataRequest(cards);
  const { data, error } = useData(request?.[0], request?.[1]);
  const key = request?.[0];
  // what a card showed stays until its new value is there
  const last = useRef({});
  const values = data ? (last.current = { ...last.current, ...data })
    : error ? Object.fromEntries(cards.map((c) => [c.id, last.current[c.id] || { error: error.message }])) : last.current;
  useEffect(() => {
    if (!key) return undefined;
    const t = setInterval(() => document.visibilityState === 'visible' && fetchNow(key).catch(() => {}), Math.max(refreshSec || 0, 60) * 1000);
    return () => clearInterval(t);
  }, [key, refreshSec]);

  const store = (next, remember = true) => {
    if (remember) setUndo((u) => [...u.slice(-29), boards]);
    setBoards(next);
    put('/api/ki/dashboards', { ...peek('/api/ki/dashboards'), dashboards: next });
    post('/api/ki/dashboards', { dashboards: next }).catch((e) => setAnswer({ status: 'error', message: `Nicht gespeichert: ${e.message}` }));
  };
  const change = (patch) => store(boards.map((b) => (b.id === board.id ? { ...b, ...patch } : b)));
  const choose = (id) => { setActive(id); setTarget(null); setAnswer(null); setFresh([]); setSuggest([]); try { localStorage.setItem('depot.kiBoard', id); } catch { /* private mode */ } };
  const addBoard = () => {
    const id = `b${Date.now().toString(36)}`;
    store([...boards, { id, name: `Dashboard ${boards.length + 1}`, cards: [] }]);
    choose(id);
  };
  const removeBoard = async () => {
    if (!(await confirmDialog(`„${board.name}“ mit allen Karten löschen?`, { confirmLabel: 'Löschen', danger: true }))) return;
    const rest = boards.filter((b) => b.id !== board.id);
    store(rest);
    choose(rest[0].id);
  };
  const back = () => {
    const prev = undo[undo.length - 1];
    setUndo((u) => u.slice(0, -1));
    setAnswer(null); setFresh([]); setTarget(null); setSuggest([]);
    store(prev, false);
  };
  const addReady = (list) => {
    const room = Math.max(0, 24 - cards.length);
    const added = list.slice(0, room).map((c, i) => ({ ...c, id: `k${Date.now().toString(36)}${i}` }));
    if (!added.length) { setAnswer({ status: 'error', message: 'Mehr als 24 Karten passen nicht auf ein Dashboard.' }); return; }
    change({ cards: [...cards, ...added] });
    setFresh(added.map((c) => c.id)); setAnswer(null);
  };
  const [drag, grab] = useDrag((kind, id, to) => {
    const next = (kind === 'card' ? moveCard : moveGroup)(cards, id, to);
    if (next !== cards && next.some((c, i) => c.id !== cards[i].id || c.group !== cards[i].group)) change({ cards: next });
  });
  const addGroup = () => {
    const id = `g${Date.now().toString(36)}`;
    change({ groups: [...groups, { id, title: 'Neue Gruppe', color: COLOR_NAMES[groups.length % COLOR_NAMES.length] }] });
    setNaming(id);
    requestAnimationFrame(() => document.querySelector(`[data-drop="group"][data-id="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
  };
  const side = (key, id) => (drag?.to?.[key] === id && drag.to.after != null ? (drag.to.after ? 'after' : 'before') : null);
  const grid = (list) => (
    <div className="grid grid-flow-row-dense -mr-3" style={{ gridAutoRows: ROW, gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))` }}>
      {list.map((c, i) => (
        <KiCard key={c.id} card={c} d={values[c.id]} fresh={fresh.includes(c.id)} marked={c.id === target} first={i === 0} last={i === list.length - 1}
          drag={drag?.kind === 'card' && drag.id === c.id ? drag : null} side={side('card', c.id)} onGrab={grab('card', c.id)}
          onMark={() => { setTarget(c.id === target ? null : c.id); input.current?.focus(); }}
          onMove={(by) => change({ cards: moveCard(cards, c.id, { card: list[i + by].id, after: by > 0 }) })}
          onSize={(size) => change({ cards: cards.map((x) => (x.id === c.id ? { ...x, ...size } : x)) })}
          onRemove={() => { if (c.id === target) setTarget(null); change({ cards: cards.filter((x) => x.id !== c.id) }); }} />
      ))}
    </div>
  );

  const withColors = (added) => [...groups, ...added.map((g, i) => ({ ...g, color: COLOR_NAMES[(groups.length + i) % COLOR_NAMES.length] }))];
  const inOrder = (list, all) => segments(list, all).flatMap((s) => s.cards);
  const question = suggest.map((q) => ({ ...q, found: cards.filter((c) => q.cards.includes(c.id) && c.group !== q.group.id) })).find((q) => q.found.length);
  const reply = (yes) => {
    setSuggest((list) => list.filter((q) => q.group.id !== question.group.id));
    if (!yes) return;
    const all = groups.some((g) => g.id === question.group.id) ? groups : withColors([question.group]);
    change({ groups: all, cards: inOrder(cards.map((c) => (question.found.includes(c) ? { ...c, group: question.group.id } : c)), all) });
  };

  const ask = async (wish = text) => {
    if (!wish.trim() || busy || !board) return;
    setBusy(true); setAnswer(null); setFresh([]); setSuggest([]);
    try {
      const res = await post('/api/ki/ask', { text: wish, cards, card_id: picked?.id || null, groups, earlier: earlier.current[board.id] || [] });
      earlier.current[board.id] = [...(earlier.current[board.id] || []), wish].slice(-4);
      if (res.status === 'done' || res.status === 'partly') { last.current = { ...last.current, ...res.data }; const all = withColors(res.groups); change({ groups: all, cards: inOrder(res.cards, all) }); setSuggest(res.suggest); setFresh(res.changed); setText(''); setTarget(null); }
      setAnswer({ ...res, asked: wish });
    } catch (e) {
      setAnswer({ status: 'error', message: e.message, asked: wish });
    }
    setBusy(false);
  };

  if (!boards) return <Placeholder h={480}><Loader2 className="animate-spin text-slate-500" /></Placeholder>;
  if (!board) return <p className="text-sm text-slate-400 py-16 text-center">{answer?.message}</p>;
  const S = answer && STATUS[answer.status];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {boards.map((b) => (b.id === board.id && renaming ? (
          <input key={b.id} autoFocus defaultValue={b.name} maxLength={40} aria-label="Name des Dashboards" onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = b.name; e.target.blur(); } }}
            onBlur={(e) => { setRenaming(false); const name = e.target.value.trim(); if (name && name !== b.name) change({ name }); }}
            className="px-3 py-1.5 rounded-full text-sm bg-slate-800 border border-sky-500/50 outline-none w-44" />
        ) : (
          <button key={b.id} disabled={busy} onClick={() => choose(b.id)} className={`px-3.5 py-1.5 rounded-full text-sm whitespace-nowrap border transition ${b.id === board.id ? 'border-sky-500/50 bg-sky-500/10 text-sky-200' : 'border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-600'}`}>{b.name}</button>
        )))}
        <button disabled={busy} onClick={addBoard} title="Neues Dashboard" className="p-2 rounded-full border border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-600"><Plus size={15} /></button>
        <div className="ml-auto flex items-center gap-1 text-sm text-slate-400">
          <button aria-expanded={showKit} disabled={busy} onClick={() => setShowKit(!showKit)} className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 ${showKit ? 'text-sky-300' : ''}`}><LayoutGrid size={15} />Bausteine</button>
          <button disabled={busy || groups.length >= 24} onClick={addGroup} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800"><Group size={15} />Neue Gruppe</button>
          <button disabled={!undo.length || busy} onClick={back} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><Undo2 size={15} />Rückgängig</button>
          <button disabled={busy} onClick={() => setRenaming(true)} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800"><Pencil size={14} />Umbenennen</button>
          <button disabled={boards.length < 2 || busy} onClick={removeBoard} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><Trash2 size={14} />Löschen</button>
        </div>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); ask(); }} className="rounded-2xl border border-slate-700 bg-slate-900/80 p-2.5 focus-within:border-sky-500/60 transition-colors">
        {picked && (
          <div className="flex items-center gap-1.5 text-xs text-sky-200 px-1.5 pb-2">Ändern: <b className="font-semibold">{picked.title}</b>
            <button type="button" onClick={() => setTarget(null)} title="Nicht mehr nur diese Karte" className="p-0.5 rounded hover:bg-slate-800"><X size={13} /></button></div>
        )}
        <div className="flex items-end gap-2">
          <Sparkles size={18} className="shrink-0 mb-2.5 ml-1.5 text-sky-300" />
          <textarea ref={input} rows={1} value={text} disabled={busy} maxLength={1000} onChange={(e) => setText(e.target.value)} aria-label="Was möchtest du sehen?"
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); } }}
            placeholder={picked ? 'z. B. als Tabelle, nur dieses Jahr, mit Prozent' : 'Was möchtest du sehen, ändern oder löschen?'}
            className="flex-1 resize-none bg-transparent outline-none py-2 text-[15px] placeholder:text-slate-500 [field-sizing:content] max-h-40 disabled:opacity-60" />
          <button disabled={busy || !text.trim()} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 text-sm font-medium disabled:opacity-40">
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}{busy ? 'Baue …' : 'Los'}
          </button>
        </div>
      </form>

      {showKit && cards.length > 0 && !busy && <Blocks kit={kit} onAdd={addReady} />}

      {S && (
        <div role="status" className={`flex gap-3 rounded-xl border px-4 py-3 text-sm ${S.cls}`}>
          <S.Icon size={17} className={`shrink-0 mt-0.5 ${S.icon}`} />
          <div className="min-w-0 flex-1 space-y-1">
            {answer.message && <p className="text-slate-200">{answer.message}</p>}
            {answer.cannot && <p className="text-slate-300"><b className="font-semibold text-amber-200">Das geht nicht:</b> {answer.cannot}</p>}
          </div>
          <button onClick={() => setAnswer(null)} title="Schließen" className="p-0.5 h-fit rounded text-slate-500 hover:text-slate-200"><X size={15} /></button>
        </div>
      )}

      {question && !busy && (
        <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border border-violet-500/30 bg-violet-500/[0.07] px-4 py-3 text-sm">
          <Group size={17} className="shrink-0 text-violet-300" />
          <p className="min-w-0 flex-1 text-slate-200">In die Gruppe <b className="font-semibold">„{question.group.title}“</b> ordnen: {question.found.map((c) => c.title).join(', ')}?</p>
          <button onClick={() => reply(true)} className="px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium">Ja</button>
          <button onClick={() => reply(false)} className="px-4 py-1.5 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800">Nein</button>
        </div>
      )}

      {cards.length || groups.length ? (
        <div className="space-y-3">
          {segments(cards, groups).map(({ group, cards: list }, i) => (group ? (
            <CardGroup key={group.id} group={group} naming={naming === group.id} count={list.length}
              color={GROUP_COLORS[group.color] ? group.color : COLOR_NAMES[groups.indexOf(group) % COLOR_NAMES.length]}
              onColor={(color) => change({ groups: groups.map((g) => (g.id === group.id ? { ...g, color } : g)) })}
              drag={drag?.kind === 'group' && drag.id === group.id ? drag : null} into={drag?.kind === 'card' && drag.to?.group === group.id}
              side={drag?.kind === 'group' ? side('group', group.id) : null} onGrab={grab('group', group.id)} onNaming={() => setNaming(group.id)}
              onRename={(title) => { setNaming(null); if (title && title !== group.title) change({ groups: groups.map((g) => (g.id === group.id ? { ...g, title } : g)) }); }}
              onDissolve={() => change({ groups: groups.filter((g) => g.id !== group.id), cards: ungroup(cards, group.id) })}>
              {list.length ? grid(list) : <p className="rounded-xl border border-dashed border-slate-700 py-8 text-center text-sm text-slate-500">Karten an ihrer Überschrift hierher ziehen</p>}
            </CardGroup>
          ) : <div key={`run${i}`}>{grid(list)}</div>))}
          {drag?.kind === 'card' && cards.find((c) => c.id === drag.id)?.group && (
            <div data-drop="out" className={`fixed bottom-6 left-1/2 -translate-x-1/2 z-[36] rounded-xl border border-dashed px-6 py-3 text-sm shadow-2xl ${drag.to && !drag.to.card && !drag.to.group ? 'border-sky-400 bg-sky-950 text-sky-100' : 'border-slate-600 bg-slate-900 text-slate-300'}`}>Hier ablegen: aus der Gruppe nehmen</div>
          )}
        </div>
      ) : (
        <div className="py-6 max-w-5xl">
          <h2 className="text-lg font-semibold text-slate-100">Sag, was du sehen möchtest</h2>
          <p className="text-sm text-slate-400 mt-1.5 leading-relaxed">Die Karten zeigen echte Zahlen aus Echtgeld-Depot, Sim-Depot, Umsätzen, Dividenden und Watchlist. Claude wählt nur die Darstellung und sieht deine Beträge nicht. Fehlen Daten für einen Wunsch, sagt es das.</p>
          <div className="flex flex-wrap gap-2 mt-4">
            {EXAMPLES.map((x) => <button key={x} disabled={busy} onClick={() => { setText(x); ask(x); }} className="px-3 py-2 rounded-xl border border-slate-800 bg-slate-900/60 text-sm text-slate-300 hover:border-sky-500/50 hover:text-sky-200 disabled:opacity-50">{x}</button>)}
          </div>
          <h2 className="text-lg font-semibold text-slate-100 mt-8 mb-3">Oder nimm fertige Bausteine</h2>
          {!busy && <Blocks kit={kit} onAdd={addReady} />}
        </div>
      )}
    </div>
  );
}
