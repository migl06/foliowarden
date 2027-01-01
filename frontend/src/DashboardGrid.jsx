// The one grid of a dashboard: normal and AI cards side by side, also in groups. Only while editing are they dragged
// (anywhere, with a finger at the header), moved with the keyboard at their grip, and pulled bigger at the corner.
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { GripVertical, MessageSquarePlus, Pencil, Plus, Settings, Ungroup, X, MoveDiagonal2 } from 'lucide-react';
import { CardBody } from './KiCards';
import { ManageComparisons } from './Comparisons';
import { useComparisons } from './comparisonList';
import { current, offered, toggled } from './cardChoices';
import { WIDGETS } from './widgets';
import { Reveal } from './anim';
import { Near } from './Phone';
import { ChartRoom } from './charts';
import { COLS, MAX_H, MIN_H, STEP_H, snapHeight, snapSpan } from './cardLayout';
import { known, preset, readNumber, t, typedNumber } from './i18n';
import { NumberInput } from './NumberInput';
import { foreignDepot } from './dashboards.js';
import { DepotTag } from './depotKind';
import { ErrorBoundary } from './ErrorBoundary';
import { EURO, asTyped } from './currency';
import { TypedIn, useRateOf, useTypedCurrency } from './CurrencyNotes';

const GAP = 12;
const colsPer = () => (window.matchMedia('(min-width: 80rem)').matches ? COLS / 4 : COLS / 2); // two quarters fill a narrower window
const FILLS = new Set(['value_chart', 'monthly_returns', 'dividends']); // their one chart grows with the card

export const cardTitle = (card, ctx) => {
  if (card.type === 'ki') return known('kid', card.ki.title);
  const def = WIDGETS[card.type];
  return (ctx.book === 'live' && def.liveTitle) || (ctx.account === 'sim' && def.simTitle) || def.title;
};

// the system's resize arrows look dated on many desktops
const CURSOR = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="#020617" stroke-width="5"/><path d="M7 7l10 10M7 13V7h6M17 11v6h-6" stroke="white" stroke-width="2"/></svg>')}") 12 12, nwse-resize`; // i18n-ok

/** What a pull at the corner needs to know, measured once. `body` holds the content of a normal card, which is never cut off. */
function measure(card, body) {
  const grid = card.parentElement, per = colsPer(), unit = grid.clientWidth / COLS;
  const box = card.getBoundingClientRect(), area = grid.getBoundingClientRect();
  const added = +(body?.querySelector('[data-room]')?.dataset.room || 0);
  const px = (span) => Math.min(COLS, Math.round(span * per)) * unit - GAP;
  return {
    px, per, unit, full: COLS * unit - GAP, toRight: area.right - GAP - box.left,
    natural: body ? body.offsetTop + body.offsetHeight + 17 - added : 0, // padding and border below the content
    spanOf: (w, current) => snapSpan(w + GAP, unit, per, current),
  };
}

/** Corner at the bottom right. While it is dragged a frame follows the pointer and a second one shows the step it
    snaps to; on release the card takes that size. */
function ResizeCorner({ span, height, body, frame, onFrame, onDone }) {
  const drag = useRef(null);
  const down = (e) => {
    if (e.button !== 0 || frame) return;
    const card = e.currentTarget.closest('section');
    const g = measure(card, body?.current);
    const from = card.offsetWidth, tall = card.offsetHeight;
    // a card at the right edge has little room to pull into: there a short pull goes further and the frame grows to the left
    const room = Math.max(10, (window.innerWidth - e.clientX) * 0.8);
    drag.current = { ...g, card, x: e.clientX, y: e.pageY, from, tall, squeeze: Math.max(1, (g.full - from) / room) };
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
    e.stopPropagation();
    show(from, tall, [e.clientX - card.getBoundingClientRect().left, e.clientY - card.getBoundingClientRect().top]);
  };
  const show = (w, h, pointer) => {
    const g = drag.current;
    const kept = Math.abs(h - g.tall) < STEP_H / 3; // a pull sideways leaves the height alone
    g.next = { span: g.spanOf(w, span), height: kept ? height : snapHeight(h, g.natural) };
    const toH = kept ? g.tall : g.next.height || Math.max(MIN_H, g.natural);
    const at = (v) => ({ w: v, left: Math.min(0, g.toRight - v) });
    onFrame({ ...at(w), h, target: { ...at(g.px(g.next.span)), h: toH }, next: g.next, pointer });
  };
  const move = (e) => {
    const g = drag.current;
    if (!g) return;
    if (e.clientY > window.innerHeight - 24) window.scrollBy(0, 16);
    const dx = e.clientX - g.x;
    show(Math.min(g.full, Math.max(g.px(1) * 0.7, g.from + (dx > 0 ? dx * g.squeeze : dx))), Math.min(MAX_H, Math.max(MIN_H, g.tall + e.pageY - g.y)), [e.clientX - g.card.getBoundingClientRect().left, e.clientY - g.card.getBoundingClientRect().top]);
  };
  const end = (keep) => () => {
    const g = drag.current;
    if (!g) return;
    drag.current = null;
    onDone(keep ? g.next : { span, height });
  };
  const key = (e) => {
    const by = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key];
    if (!by) return;
    e.preventDefault();
    const card = e.currentTarget.closest('section');
    const g = measure(card, body?.current);
    const [dw, dh] = by;
    if (dw) {
      const max = Math.ceil(COLS / g.per), now = Math.min(max, dw > 0 ? Math.floor(span) : Math.ceil(span));
      const to = Math.min(max, Math.max(1, now + dw));
      if (g.px(to) !== g.px(span)) onDone({ span: to, height });
    } else {
      onDone({ span, height: snapHeight((height || card.offsetHeight) + dh * STEP_H, g.natural) });
    }
  };
  return (
    <button type="button" data-nodrag title={t('kidash.resize')} aria-label={t('kidash.resize_keys')} onPointerDown={down} onPointerMove={move} onPointerUp={end(true)} onPointerCancel={end(false)} onKeyDown={key}
      onDoubleClick={() => onDone({ span, height: 0 })}
      style={{ cursor: CURSOR, ...(frame && { right: 'auto', bottom: 'auto', left: frame.left + frame.w - 33, top: frame.h - 33 }) }}
      className={`absolute z-10 bottom-0 right-0 w-8 h-8 flex items-center justify-center touch-none rounded-tl-xl rounded-br-2xl text-slate-950 focus-visible:outline-2 focus-visible:outline-white ${frame ? 'bg-white' : 'bg-amber-400 hover:bg-amber-300 edit-nudge'}`}>
      <MoveDiagonal2 size={18} strokeWidth={2.75} aria-hidden />
    </button>
  );
}

/** The frames a pull at the corner shows: the pointer's and, under it, the place the card will take. */
function Frames({ frame }) {
  const { next, target, pointer: [x, y] } = frame;
  return (
    <>
      <div className="absolute -top-px z-10 rounded-2xl border-2 border-dashed border-sky-400 bg-sky-400/10 transition-[width,height,left] duration-150 motion-reduce:transition-none" style={{ left: target.left - 1, width: target.w, height: target.h }} />
      <div className="absolute -top-px z-10 rounded-2xl border border-white/50" style={{ left: frame.left - 1, width: frame.w, height: frame.h }} />
      {/* at the pointer: the bottom of a tall card may be off the screen */}
      <span className="absolute z-20 -translate-x-full -translate-y-full px-2 py-0.5 rounded-md bg-white text-slate-950 text-xs font-medium tabular-nums whitespace-nowrap shadow-lg" style={{ left: x - 8, top: y - 8 }}>
        {t('dash.size', { w: Math.min(4, next.span), h: next.height ? `${next.height} px` : t('dash.auto') })}
      </span>
    </>
  );
}

const MARKS = { // i18n-ok
  new: { key: 'kidash.mark_new', frame: '!border-emerald-500/80 !border-2', badge: 'bg-emerald-400 text-slate-950' },
  changed: { key: 'kidash.mark_changed', frame: '!border-sky-500/80 !border-2', badge: 'bg-sky-400 text-slate-950' },
  moved: { key: 'kidash.mark_moved', frame: '!border-sky-500/50 !border-dashed', badge: 'bg-slate-700 text-slate-100' },
  removed: { key: 'kidash.mark_removed', frame: '!border-rose-500/60 !border-dashed', badge: 'bg-rose-400 text-slate-950', faded: 'opacity-35 grayscale' },
};
const Mark = ({ mark }) => (mark ? <span data-mark={mark} className={`absolute -top-2.5 right-3 z-10 px-2 py-0.5 rounded-full text-[11px] font-semibold ${MARKS[mark].badge}`}>{t(MARKS[mark].key)}</span> : null);

const btn = 'p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-sky-400';
const edited = 'border-dashed !border-sky-400/70 cursor-grab active:cursor-grabbing select-none';

/** The keyboard's way to move: arrows on the focused grip. */
export function Grip({ name, onMove, className = '' }) {
  const key = (e) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    onMove(by);
  };
  return (
    <button type="button" data-grip onKeyDown={key} title={t('dash.move', { name })} aria-label={t('dash.move', { name })}
      className={`shrink-0 touch-none cursor-[inherit] -ml-1.5 p-0.5 rounded-md text-sky-400 bg-sky-500/15 hover:text-sky-200 focus-visible:outline-2 focus-visible:outline-sky-400 ${className}`}><GripVertical size={16} /></button>
  );
}

/** The buttons of one 'multi' setting: which entries the card offers. */
function Offer({ option, ctx, opts, onChange }) {
  const list = useComparisons();
  const items = option.items(ctx, list);
  const all = items.map((x) => x.v);
  const max = Math.min(option.max || all.length, all.length);
  const shown = offered(all, opts[option.key], max, items.filter((x) => x.std !== false).map((x) => x.v));
  const pick = (v) => {
    const next = toggled(all, shown, v, max);
    const active = option.active;
    onChange({ ...opts, [option.key]: next, ...(active ? { [active]: current(opts[active], next, next) } : {}) });
  };
  return (
    <div className="sm:col-span-2 text-xs text-slate-400">
      <div className="mb-1">{option.label}{max < all.length && <span className="ml-1.5 text-slate-600 tabular-nums">{shown.length}/{max}</span>}</div>
      <div className="flex flex-wrap items-center gap-1">
        {items.map(({ v, l }) => {
          const on = shown.includes(v);
          return (
            <button key={v} type="button" aria-pressed={on} disabled={!on && shown.length >= max} onClick={() => pick(v)}
              className={`rounded-lg px-2.5 py-1 max-md:min-w-10 border disabled:opacity-35 ${on ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'bg-slate-800 border-slate-700 text-slate-400'}`}>{l}</button>
          );
        })}
        {option.comparisons && <ManageComparisons />}
      </div>
    </div>
  );
}

/** An amount, stored in euro; typed in another currency it has <key>_typed beside it (asTyped() in currency.js). */
function Amount({ option: { key, label }, opts, onChange }) {
  const [amount, was] = asTyped(opts[key], opts[`${key}_typed`]), now = useTypedCurrency(), [picked, setPicked] = useState(null), [typed, setTyped] = useState(null);
  const ccy = picked || was, rates = { [now]: useRateOf(now), [was]: useRateOf(was), [EURO]: 1 };
  const store = (text, code) => {
    const { [`${key}_typed`]: _, ...rest } = opts, n = readNumber(text) ?? 0, euros = Math.floor((n / rates[code]) * 1e6 + 0.5) / 1e6;
    setPicked(code);
    setTyped(text);
    if (readNumber(text) === null && String(text).trim()) return;      // the field says so; what was there before stays
    onChange(code === EURO || String(text).trim() === '' ? { ...rest, [key]: text === '' ? '' : n } : { ...rest, [key]: euros, [`${key}_typed`]: [n, code, euros] });
  };
  return (
    <div className="flex gap-1">
      <NumberInput aria-label={label} disabled={!rates[ccy]} value={typed ?? typedNumber(amount)} onChange={(text) => store(text, ccy)}
        box="flex-1 min-w-0" className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100" />
      <TypedIn value={ccy} was={was} onChange={(code) => store(typed ?? typedNumber(amount), code)} />
    </div>
  );
}

function OptionsEditor({ def, ctx, opts, onChange }) {
  return (
    <div className="grid sm:grid-cols-2 gap-3">
      {def.options.map((o) => (o.type === 'multi' ? <Offer key={o.key} option={o} ctx={ctx} opts={opts} onChange={onChange} /> : (
        <label key={o.key} className="text-xs text-slate-400 flex flex-col gap-1">
          {o.label}
          {o.type === 'select' && (
            <select value={opts[o.key]} onChange={(e) => onChange({ ...opts, [o.key]: e.target.value })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100">
              {o.options.map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}
            </select>
          )}
          {o.type === 'amount' && <Amount option={o} opts={opts} onChange={onChange} />}
          {o.type === 'toggle' && (
            <button type="button" onClick={() => onChange({ ...opts, [o.key]: !opts[o.key] })}
              className={`rounded-lg px-2 py-1.5 text-sm border text-left ${opts[o.key] ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'bg-slate-800 border-slate-700 text-slate-400'}`}>
              {opts[o.key] ? t('common.on') : t('common.off')}
            </button>
          )}
        </label>
      )))}
    </div>
  );
}

/** The gear of a card that has settings, and the cross that takes it off the dashboard. */
export function CardTools({ name, gear, open, onGear, onRemove }) {
  return (
    <>
      {gear && <button type="button" title={t('common.settings')} aria-label={`${t('common.settings')}: ${name}`} aria-expanded={open} onClick={onGear}
        className={`flex items-center gap-1.5 mr-1 px-2 py-1.5 rounded-lg text-xs font-medium focus-visible:outline-2 focus-visible:outline-violet-300 ${open ? 'bg-violet-400 text-slate-950' : 'bg-violet-500/25 text-violet-100 ring-1 ring-violet-400/70 hover:bg-violet-500/45 edit-nudge'}`}>
        <Settings size={15} /><span className="hidden @[18rem]:inline">{t('widget.adjust')}</span></button>}
      <button type="button" data-remove title={t('common.remove')} aria-label={`${t('common.remove')}: ${name}`} onClick={onRemove} className={`${btn} hover:!text-rose-300 hover:!bg-rose-500/15`}><X size={16} /></button>
    </>
  );
}

export function WidgetOptions({ card, ctx, onUpdate, onAskAi }) {
  const def = WIDGETS[card.type];
  return (
    <div data-nodrag className="mb-4 p-3 rounded-xl bg-slate-950/60 border border-slate-800 cursor-auto">
      <ErrorBoundary><OptionsEditor def={def} ctx={ctx} opts={card.opts} onChange={(opts) => onUpdate({ opts })} /></ErrorBoundary>
      {onAskAi && def.options.some((o) => o.type === 'multi') && (
        <p className="mt-3 text-xs text-slate-500">{t('widget.ai_hint')}{' '}
          <button type="button" onClick={onAskAi} className="text-orange-300 hover:text-orange-200 underline underline-offset-2">{t('widget.ai_ask')}</button></p>
      )}
    </div>
  );
}

export function WidgetCard({ card, column, ctx, editing, preview, mark, fresh, slot, delay, phone, onGrab, onUpdate, onMove, onSize, onRemove, onAskAi }) {
  const def = WIDGETS[card.type];
  const [showOpts, setShowOpts] = useState(() => !!fresh && def.options.length > 0); // a new card starts with its settings
  const [frame, setFrame] = useState(null);
  const [room, setRoom] = useState(0);
  const body = useRef(null);
  const Comp = def.Comp;
  const title = cardTitle(card, ctx);
  const height = phone ? 0 : card.height; // pulled to that size on the PC
  const fills = height && FILLS.has(card.type);
  useLayoutEffect(() => {
    if (!fills) { setRoom(0); return undefined; }
    const el = body.current;
    const fit = () => {
      const added = +(el.querySelector('[data-room]')?.dataset.room || 0);
      setRoom(Math.max(0, height - el.offsetTop - 17 - (el.offsetHeight - added)));
    };
    const o = new ResizeObserver(fit);
    o.observe(el);
    return () => o.disconnect();
  }, [fills, height]);
  const content = <Comp ctx={ctx} opts={card.opts} onOpts={(opts) => onUpdate({ opts })} />;
  return (
    <Reveal as="section" delay={delay} data-ki={`widget:${card.type}`} data-drop="card" data-flip={card.id} data-id={card.id} onPointerDown={editing ? onGrab : undefined}
      style={{ gridColumn: `span ${column}`, minHeight: height || undefined }}
      className={`relative @container min-w-0 mr-3 rounded-2xl border bg-slate-900/60 backdrop-blur p-4 ${slot ? 'drag-slot' : ''} ${frame ? 'z-30 select-none' : ''} ${fresh ? 'border-emerald-500/50' : editing ? edited : 'border-slate-800'} ${MARKS[mark]?.frame || ''}`}>
      <Mark mark={mark} />
      <header className={`flex items-center gap-2 mb-3 ${editing ? 'touch-none min-h-7' : ''} ${MARKS[mark]?.faded || ''}`}>
        {editing && <Grip name={title} onMove={onMove} />}
        <h3 className="min-w-0 text-[13px] font-semibold uppercase tracking-wider text-slate-400">{title}</h3>
        {editing && (
          <div className="ml-auto flex shrink-0 items-center -my-1 -mr-1.5">
            <CardTools name={title} gear={def.options.length > 0} open={showOpts} onGear={() => setShowOpts((v) => !v)} onRemove={onRemove} />
          </div>
        )}
      </header>
      {editing && showOpts && <WidgetOptions card={card} ctx={ctx} onUpdate={onUpdate} onAskAi={onAskAi} />}
      {/* while editing a pull anywhere moves the card, nothing in it reacts */}
      <div ref={body} inert={editing || preview} className={MARKS[mark]?.faded}>
        <ErrorBoundary resetKey={JSON.stringify(card.opts)}>
        {card.type === 'signals' && !ctx.advisor?.data?.bell
          ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_notify')}</p>
          : ctx.account === 'sim' && def.realOnly
          ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_broker')}</p>
          : phone ? <Near id={`${ctx.account}:${ctx.book}:${card.id}`} type={card.type}>{content}</Near> : <ChartRoom value={room}>{content}</ChartRoom>}
        </ErrorBoundary>
      </div>
      {frame && <Frames frame={frame} />}
      {editing && <ResizeCorner span={card.span} height={card.height || 0} body={body} frame={frame} onFrame={setFrame}
        onDone={(size) => { setFrame(null); if (size.span !== card.span || size.height !== (card.height || 0)) onSize(size); }} />}
    </Reveal>
  );
}

export function KiCard({ card: saved, phone, depot, column, d, editing, preview, mark, fresh, marked, slot, delay, onGrab, onMark, onMove, onSize, onRemove }) {
  const [frame, setFrame] = useState(null);
  const card = phone && saved.height ? { ...saved, height: 0 } : saved; // that size was pulled on the PC
  const spec = useMemo(() => ({ ...card.ki, height: card.height }), [card.ki, card.height]);
  const body = useMemo(() => <CardBody card={spec} d={d} />, [spec, d]); // not drawn again for every pixel
  const title = known('kid', card.ki.title);
  const fixed = !!card.height;
  const other = foreignDepot(card.ki, depot);
  // a set height is the least one: in its row the card is as tall as its neighbours, its content never makes it taller
  return (
    <Reveal as="section" delay={delay} data-drop="card" data-flip={card.id} data-id={card.id} onPointerDown={editing ? onGrab : undefined}
      style={{ gridColumn: `span ${column}`, minHeight: card.height || undefined }}
      className={`relative flex flex-col min-w-0 mr-3 rounded-2xl border bg-slate-900/60 ${slot ? 'drag-slot' : ''} ${frame ? 'z-30 select-none' : ''} ${marked ? 'border-sky-400 ring-2 ring-sky-400/60' : fresh ? 'border-emerald-500/50' : editing ? edited : 'border-slate-800'} ${MARKS[mark]?.frame || ''}`}>
      <Mark mark={mark} />
      <div className={`@container flex flex-col p-4 ${fixed ? 'absolute inset-0' : 'flex-1'} ${MARKS[mark]?.faded || ''}`}>
        <header className={`flex items-start gap-2 mb-3 ${editing ? 'touch-none' : ''}`}>
          {editing && <Grip name={title} onMove={onMove} className="-mt-0.5" />}
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-semibold text-slate-200">{title}{other && <span className="ml-2 align-middle"><DepotTag id={other} /></span>}</h3>
            <p className="text-[11px] leading-snug text-slate-500 mt-0.5">{d?.note || ''}</p>
            {d?.saved_at && <p data-as-of className="text-[11px] leading-snug text-slate-500">{t('kidash.as_of', { time: { date: d.saved_at, f: 'full' } })}</p>}
          </div>
          {editing && (
            <div className="flex shrink-0 -mr-1.5 -mt-1">
              {onMark && <button type="button" className={`${btn} ${marked ? '!text-sky-300' : ''}`} title={t('kidash.edit_words')} aria-label={`${t('kidash.edit_words')}: ${title}`} onClick={onMark}><MessageSquarePlus size={15} /></button>}
              <CardTools name={title} onRemove={onRemove} />
            </div>
          )}
        </header>
        <div inert={editing || preview} className={fixed ? 'flex-1 min-h-0 overflow-auto' : ''}><ErrorBoundary resetKey={body}>{phone ? <Near id={`${depot}:${card.id}`} type="ki">{body}</Near> : body}</ErrorBoundary></div>
      </div>
      {frame && <Frames frame={frame} />}
      {editing && <ResizeCorner span={card.span} height={card.height || 0} frame={frame} onFrame={setFrame}
        onDone={(size) => { setFrame(null); if (size.span !== card.span || size.height !== (card.height || 0)) onSize(size); }} />}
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
export function CardGroup({ group, color, count, editing, slot, naming, onGrab, onMove, onNaming, onRename, onColor, onDissolve, onAdd, children }) {
  const tint = GROUP_COLORS[color];
  const name = groupName(group);
  return (
    <section id={`group-${group.id}`} data-drop="group" data-flip={`group-${group.id}`} data-id={group.id}
      className={`relative rounded-3xl border bg-gradient-to-b to-slate-900/20 p-1.5 md:p-3 scroll-mt-20 ${tint.frame} ${slot ? 'drag-slot' : ''}`}>
      <header onPointerDown={editing ? onGrab : undefined} title={editing ? t('kidash.drag_group') : undefined}
        className={`flex flex-wrap items-center gap-2.5 px-2 pt-0.5 pb-3 ${editing ? 'touch-none select-none cursor-grab active:cursor-grabbing' : ''}`}>
        {editing && <Grip name={name} onMove={onMove} />}
        <span className={`w-2.5 h-2.5 shrink-0 rounded-full ${tint.dot}`} />
        {naming ? (
          <input autoFocus defaultValue={name} maxLength={40} aria-label={t('kidash.group_name')} onFocus={(e) => e.target.select()}
            onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = name; e.target.blur(); } }}
            onBlur={(e) => onRename(e.target.value.trim())} className="px-2 py-0.5 rounded-lg text-sm font-semibold bg-slate-800 border border-sky-500/50 outline-none w-56" />
        ) : <h3 className={`text-[15px] font-semibold tracking-tight ${tint.title}`} onDoubleClick={editing ? onNaming : undefined}>{name}</h3>}
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium tabular-nums ${tint.badge}`}>{count}</span>
        {editing && (
          <div className="ml-auto flex flex-wrap items-center">
            {COLOR_NAMES.map((n) => (
              <button key={n} type="button" title={t('kidash.group_color')} aria-label={t('kidash.color', { n })} aria-pressed={n === color} onClick={() => onColor(n)} className="p-1 rounded-full focus-visible:outline-2 focus-visible:outline-sky-400">
                <span className={`block w-3 h-3 rounded-full ${GROUP_COLORS[n].dot} ${n === color ? 'ring-2 ring-white/80' : 'opacity-60 hover:opacity-100'}`} />
              </button>
            ))}
            <span className="w-px h-4 mx-1.5 bg-slate-700" />
            <button type="button" className={btn} title={t('dash.add_widget')} aria-label={t('dash.add_widget')} onClick={onAdd}><Plus size={15} /></button>
            <button type="button" className={btn} title={t('kidash.group_rename')} aria-label={t('kidash.group_rename')} onClick={onNaming}><Pencil size={14} /></button>
            <button type="button" className={btn} title={t('kidash.group_dissolve')} aria-label={t('kidash.group_dissolve')} onClick={onDissolve}><Ungroup size={15} /></button>
          </div>
        )}
      </header>
      {children}
    </section>
  );
}
