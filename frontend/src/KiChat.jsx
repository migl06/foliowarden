import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowUp, ChevronDown, Crosshair, MessageSquarePlus, PanelRight, PanelBottom, RotateCcw, Square, X } from 'lucide-react';
import { KiPointer, pointAt } from './kiPoint';
import { keyAction, modeOf, shapeOf, windowHeight } from './kiDock';
import { kiPanel, useKiPanel } from './kiPanel';
import { AskMark, EditMark } from './KiMark';
import { EASE } from './anim';
import { eur, signedEur, pct, num, tone } from './utils';
import { date, fmtDate, known, t, term, toDate } from './i18n';
import { frozen } from './frozen';

/* The questions to the depot (PC only): one floating element at the bottom, a field that grows into a window over the
   page, which can also be pinned to the right. Ask in words, get an answer in words, the rows it rests on and "Zeig mir". */

const depotName = (account) => t(`ask.depot_${account}`);

// suggestions of the empty window: what fits the tab comes first, then what fits the account
const SUGGEST_TAB = {
  positions: { real: ['ask.q_worst_position', 'ask.q_biggest'], sim: ['ask.q_worst_position', 'ask.q_why_bought'] },
  trades: { real: ['ask.q_best_sale', 'ask.q_last_bought'], sim: ['ask.q_best_sale', 'ask.q_why_sold'] },
  structure: { real: ['ask.q_dividend', 'ask.q_biggest'], sim: ['ask.q_biggest', 'ask.q_sector'] },
  watchlist: { real: ['ask.q_watchlist'], sim: ['ask.q_watchlist'] },
  agent: { sim: ['ask.q_last_round', 'ask.q_rules'] },
};
const SUGGEST_ACCOUNT = {
  real: ['ask.q_worst_day', 'ask.q_best_stock', 'ask.q_last_month'],
  sim: ['ask.q_agent_sold', 'ask.q_since_start', 'ask.q_rules'],
  regel: ['ask.q_algo_vs_ai', 'ask.q_last_trade', 'ask.q_rules'],
  live: ['ask.q_agent_sold', 'ask.q_since_start', 'ask.q_rules'],
};
const suggestions = (tab, account) => [...new Set([...(SUGGEST_TAB[tab]?.[account === 'real' ? 'real' : 'sim'] || []), ...SUGGEST_ACCOUNT[account]])].slice(0, 4).map((k) => t(k));

const day = (v) => (/^\d{4}-\d{2}-\d{2}/.test(v || '') ? date(v.slice(0, 10)) : v);
const month = (v) => fmtDate(toDate(`${v}-01`), { month: 'long', year: 'numeric' });

/** A row of a table that names its columns' types: when and what, the first amount, the first other figure. */
function plain(r, types) {
  const first = (...kinds) => Object.keys(types).find((k) => kinds.includes(types[k]) && r[k] != null);
  const [when, what, sum, other] = [first('date', 'month'), first('text'), first('eur'), first('pct', 'num', 'int')];
  const figure = (k) => (types[k] === 'pct' ? pct(r[k]) : num(r[k], r[k] % 1 ? 2 : 0));
  const named = (k, shown) => <>{known('kid', k)}: {shown}</>;
  return [[when && day(r[when]), what && known('kid', String(r[what]))].filter(Boolean).join(' · '), sum && named(sum, eur(r[sum])), other && named(other, figure(other))];
}

/** One evidence row: what and when, its figure and a second one. */
function summary({ table, row: r, types }) {
  if (types) return plain(r, types);
  const signed = (v) => (v == null ? null : <span className={tone(v)}>{signedEur(v)}</span>);
  switch (table) {
    case 'tage': return [day(r.datum), signed(r.tag_gewinn), pct(r.tag_pct)];
    case 'monate': return [month(r.monat), signed(r.gewinn), pct(r.rendite_pct)];
    case 'positionen': return [r.name, signed(r.gewinn), pct(r.gewinn_pct)];
    case 'umsaetze': return [`${day(r.datum)} · ${term('kind', r.art)} ${r.name}`, eur(r.betrag), t('ask.shares', { shares: num(r.stueck, r.stueck % 1 ? 3 : 0) })];
    case 'verkaeufe': return [`${day(r.verkauf)} · ${r.name}`, signed(r.gewinn), pct(r.gewinn_pct)];
    case 'dividenden': return [r.name, eur(r.pro_jahr), t('ask.per_year')];
    case 'vergleiche': return [r.name, null, pct(r.rendite_pct)];
    case 'watchlist': return [r.name, eur(r.kurs), pct(r.heute_pct)];
    case 'runden': return [`${day(r.datum)} ${r.uhrzeit || ''}`, term('kind', r.art), frozen(r.anlass)];
    case 'protokoll': return [`${day(r.datum)} · ${term('kind', r.art)} ${r.name || ''}`, r.kurs == null ? null : eur(r.kurs), null];
    case 'prognosen': return [`${day(r.datum)} · ${r.name}`, eur(r.kurs), null];
    default: return [r.name, null, null];
  }
}

/* ---------------------------------------------------------------- remembered look */

const PREFS_KEY = 'depot.chat';
const LIMITS = { wc: [380, 1100], h: [320, 2000], pw: [340, 800] };
const clamp = (v, [lo, hi]) => Math.round(Math.min(hi, Math.max(lo, v)));

function usePrefs() {
  const [prefs, setPrefs] = useState(() => {
    const d = { pinned: false, hidden: false, wc: 440, h: null, pw: 420 };   // h null: not dragged
    try {
      const s = JSON.parse(localStorage.getItem(PREFS_KEY)) || {};
      for (const k of ['pinned', 'hidden']) if (typeof s[k] === 'boolean') d[k] = s[k];
      for (const k of ['wc', 'h', 'pw']) if (Number.isFinite(s[k])) d[k] = clamp(s[k], LIMITS[k]);
    } catch { /* private mode */ }
    return d;
  });
  useEffect(() => { try { localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)); } catch { /* private mode */ } }, [prefs]);
  return [prefs, (change) => setPrefs((p) => ({ ...p, ...change }))];
}

/** Where the header ends: a banner can push it down, until the page is scrolled. */
function useHeaderBottom(active) {
  const [bottom, setBottom] = useState(64);
  useLayoutEffect(() => {
    if (!active) return undefined;
    const measure = () => setBottom(Math.round(document.querySelector('header')?.getBoundingClientRect().bottom || 0));
    measure();
    const seen = new ResizeObserver(measure);   // the banner can appear or go at any time
    seen.observe(document.body);
    window.addEventListener('scroll', measure, { passive: true });
    window.addEventListener('resize', measure);
    return () => { seen.disconnect(); window.removeEventListener('scroll', measure); window.removeEventListener('resize', measure); };
  }, [active]);
  return bottom;
}

/** The one element glides from its last place and size to the new one when its form changes. */
function useMorph(box, form) {
  const last = useRef(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) { last.current = null; return; }
    const changed = last.current && last.current.form !== form;
    const running = el.getAnimations();
    if (!changed && running.length) return;
    const from = changed && (running.length ? el.getBoundingClientRect() : last.current.rect);
    running.forEach((a) => a.cancel());
    const rect = el.getBoundingClientRect();
    last.current = { form, rect };
    if (!from || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    // clip, not hidden: focusing the input must not scroll the box while it is still small
    const at = (r) => ({ left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px`, right: 'auto', bottom: 'auto', margin: 0, maxHeight: 'none', minHeight: 0, overflow: 'clip' });
    el.animate([at(from), at(rect)], { duration: 260, easing: EASE });
  });
}

/** A window pinned to the right takes its own strip of the page, so that it covers no button (see index.css). */
function useSideRoom(width) {
  useLayoutEffect(() => {
    if (!width) return undefined;
    const root = document.documentElement;
    const apply = () => {
      const px = Math.min(width, window.innerWidth - 24) + 24;
      const fits = window.innerWidth - px >= 640;   // too narrow otherwise: the window lies over the page
      root.toggleAttribute('data-ki-side', fits);
      root.style.setProperty('--ki-side', `${px}px`);
    };
    apply();
    window.addEventListener('resize', apply);
    return () => { window.removeEventListener('resize', apply); root.removeAttribute('data-ki-side'); root.style.removeProperty('--ki-side'); };
  }, [width]);
}

/** Handles on the edges of the window. Floating, it is centred, so a side moves both sides. */
function ResizeHandles({ box, pinned, set }) {
  const drag = (dirX, dirY) => (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const start = box.current.getBoundingClientRect();
    const { clientX: x0, clientY: y0 } = e;
    const move = (ev) => {
      const next = {};
      if (dirX) next[pinned ? 'pw' : 'wc'] = clamp(Math.min(start.width + dirX * (ev.clientX - x0) * (pinned ? 1 : 2), window.innerWidth - 24), LIMITS[pinned ? 'pw' : 'wc']);
      if (dirY) next.h = clamp(Math.min(start.height + y0 - ev.clientY, window.innerHeight - 96), LIMITS.h);
      set(next);
    };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };
  const keys = (e) => {
    const [dw, dh] = { ArrowLeft: [-40, 0], ArrowRight: [40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key] || [];
    if (dw === undefined) return;
    e.preventDefault();
    const r = box.current.getBoundingClientRect();
    if (pinned) set({ pw: clamp(r.width - dw, LIMITS.pw) });   // the free edge is the left one
    else set(dw ? { wc: clamp(r.width + dw, LIMITS.wc) } : { h: clamp(Math.min(r.height + dh, window.innerHeight - 96), LIMITS.h) });
  };
  const edge = 'absolute touch-none';
  return (
    <>
      <div aria-hidden onPointerDown={drag(-1, 0)} className={`${edge} -left-1 top-4 bottom-4 w-2.5 cursor-ew-resize`} />
      {!pinned && (
        <>
          <div aria-hidden onPointerDown={drag(1, 0)} className={`${edge} -right-1 top-4 bottom-4 w-2.5 cursor-ew-resize`} />
          <div aria-hidden onPointerDown={drag(0, 1)} className={`${edge} -top-1 left-4 right-4 h-2.5 cursor-ns-resize`} />
          <div aria-hidden onPointerDown={drag(1, 1)} className={`${edge} -top-1 -right-1 w-5 h-5 cursor-nesw-resize`} />
        </>
      )}
      <button type="button" onPointerDown={drag(-1, pinned ? 0 : 1)} onKeyDown={keys} aria-label={t('ask.resize')} title={t('ask.drag')}
        className={`${edge} -left-1 -top-1 w-5 h-5 rounded-tl-3xl ${pinned ? 'cursor-ew-resize' : 'cursor-nwse-resize'} focus-visible:outline-2 focus-visible:outline-sky-400`} />
    </>
  );
}

/* ---------------------------------------------------------------- talk */

function Evidence({ rows, onShow }) {
  return (
    <ul aria-label={t('ask.evidence')} className="grid gap-2 grid-cols-1 @lg:grid-cols-2">
      {rows.map((e, i) => {
        const [what, figure, extra] = summary(e);
        return (
          <li key={i} className="min-w-0">
            <button disabled={!e.target} onClick={() => onShow(e.target)} title={e.target ? t('ask.show_in_app', { what }) : undefined}
              className="group w-full h-full text-left rounded-xl border border-slate-700/70 bg-slate-800/40 px-3 py-2 enabled:hover:border-sky-500/60 enabled:hover:bg-slate-800/80 focus-visible:outline-2 focus-visible:outline-sky-400 transition-colors">
              <span className="flex items-center gap-2 text-xs text-slate-400">
                <span className="min-w-0 flex-1 truncate">{what}</span>
                {e.target && <Crosshair size={13} aria-hidden className="shrink-0 text-slate-600 group-hover:text-sky-300" />}
              </span>
              <span className="mt-1 flex items-baseline gap-2 whitespace-nowrap">
                <span className="text-sm font-semibold tabular-nums text-slate-100">{figure}</span>
                <span className="min-w-0 truncate text-xs tabular-nums text-slate-500">{extra}</span>
                <span className="ml-auto text-[11px] text-slate-500">{depotName(e.depot === 'echtgeld' ? 'real' : e.depot === 'ki' ? 'sim' : e.depot)}</span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function Turn({ m, onShow, onRetry }) {
  return (
    <div data-turn className="space-y-3">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-sky-500/15 px-3.5 py-2 text-sm text-sky-50 whitespace-pre-wrap break-words">{m.question}</p>
      {(m.error || m.cancelled) && (
        <div className={`flex flex-wrap items-center gap-x-3 gap-y-2 text-sm ${m.error ? 'rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2.5 text-rose-200' : 'text-slate-500'}`}>
          <span role={m.error ? 'alert' : undefined} className="min-w-0 flex-1">{m.error || t('ask.cancelled')}</span>
          {onRetry && <button onClick={onRetry} className="flex items-center gap-1.5 rounded-lg border border-slate-600 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"><RotateCcw size={12} />{t('ask.retry')}</button>}
        </div>
      )}
      {m.answer && (
        <div className="space-y-3">
          {m.answer.split(/\n\s*\n/).map((part, i) => <p key={i} className="text-[15px] leading-relaxed text-slate-100 whitespace-pre-line break-words">{part}</p>)}
          {m.target && (
            <div className="sticky -bottom-4 z-10 pointer-events-none py-2.5 bg-gradient-to-t from-slate-900 from-70% to-transparent">{/* stays in view under a long answer */}
              <button onClick={() => onShow(m.target)} className="pointer-events-auto flex items-center gap-2 rounded-full bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 shadow-lg shadow-black/50 hover:bg-sky-400"><Crosshair size={15} />{t('ask.show_me')}</button>
            </div>
          )}
          {!!m.evidence.length && <Evidence rows={m.evidence} onShow={onShow} />}
        </div>
      )}
    </div>
  );
}

function Waiting({ onCancel }) {
  return (
    <div className="flex items-center gap-3">
      <span aria-hidden className="ki-dots flex gap-1"><i /><i /><i /></span>
      <span role="status" className="text-sm text-slate-400">{t('ask.reading')}</span>
      <button onClick={onCancel} className="ml-auto flex items-center gap-1.5 rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:bg-slate-800"><Square size={9} fill="currentColor" />{t('common.cancel')}</button>
    </div>
  );
}

const IconButton = ({ label, children, ...props }) => (
  <button type="button" aria-label={label} title={label} {...props}
    className="w-8 h-8 flex items-center justify-center rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-sky-400 disabled:opacity-30">{children}</button>
);

const MODE = 'relative flex-1 min-w-0 h-8 flex items-center justify-center gap-2 rounded-full text-[13px] font-semibold focus-visible:outline-2 focus-visible:outline-sky-400';
const SURFACE = 'fixed z-[35] flex flex-col rounded-3xl border shadow-2xl shadow-black/70 ki-glass';   // below the header and its menus

export default function KiChat({ account, tab, aside, off }) { // aside: something else needs the bottom of the page; off: window too narrow
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [open, setOpen] = useState(false);
  const [showing, setShowing] = useState(false);   // the window makes room while "Zeig mir" points at a place
  const [unseen, setUnseen] = useState(false);
  const [prefs, setPrefs] = usePrefs();
  const [wanted, setWanted] = useState('ask');
  const panel = useKiPanel();
  const mode = modeOf(wanted, panel.board);
  const editing = mode === 'edit';
  const asked = useRef(panel.request.n);
  const slot = useCallback((node) => kiPanel.set({ slot: node }), []);
  const box = useRef(null);
  const scroller = useRef(null);
  const input = useRef(null);
  const dock = useRef(null);
  const running = useRef(null);       // AbortController of the question under way
  const cancelled = useRef(false);    // the server still works on a cancelled question
  const isWide = useRef(false);
  const refocus = useRef(false);
  const wide = open && !showing;
  const headerBottom = useHeaderBottom(wide && !off);
  const shape = shapeOf({ open, showing, round: prefs.hidden || aside, pinned: prefs.pinned });

  const show = () => {
    if (!open && panel.news && !unseen) setWanted('edit');   // what waits is on the dashboard
    setOpen(true); setShowing(false); setUnseen(false);
  };
  const close = (focusBack = true) => { refocus.current = focusBack; setOpen(false); setShowing(false); setMissing(false); pointAt(null); };
  const reveal = (target) => { setMissing(false); setShowing(true); pointAt(target); };

  useEffect(() => { isWide.current = wide && !editing; }, [wide, editing]);
  useEffect(() => { if (wide) input.current?.focus(); }, [wide, prefs.pinned, editing]);
  useEffect(() => { kiPanel.set({ editing: !off && wide && editing }); }, [off, wide, editing]);
  useEffect(() => {
    if (asked.current === panel.request.n) return;
    asked.current = panel.request.n;
    if (!panel.request.mode) { setOpen(false); setShowing(false); return; }
    setWanted(panel.request.mode); setOpen(true); setShowing(false);
  }, [panel.request]);
  useEffect(() => { if (!open && refocus.current) { refocus.current = false; dock.current?.focus(); } }, [open]);

  useEffect(() => {
    if (off) return undefined;
    const onKey = (e) => {
      const modal = !!document.querySelector('dialog[open], [aria-modal="true"]');
      const action = keyAction(e, { open, showing, modal });
      if (!action || (e.key === 'Escape' && document.querySelector('.drag-ghost'))) return;   // Escape ends the drag first
      e.preventDefault();
      // the focus goes back to the field only if it was in here, not out of another input
      if (action === 'open') show();
      else close(!!e.target.closest?.('[data-ki-chat]') || e.target === document.body);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  });

  // a new turn is read from its beginning; while waiting and on opening the end is in view
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const last = [...el.querySelectorAll('[data-turn]')].pop();
    el.scrollTop = busy || missing || !last ? el.scrollHeight : last.offsetTop - 16;
  }, [messages, busy, missing, wide, off, prefs.pinned, editing]);

  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text, wide, off, prefs.pinned, prefs.wc, prefs.pw, editing]);

  useMorph(box, off ? null : `${shape}${aside && open ? ' raised' : ''}`);
  useSideRoom(!off && shape === 'pinned' ? prefs.pw : 0);

  const ask = async (question) => {
    const q = question.trim();
    if (!q || busy) return;
    const earlier = messages.filter((m) => m.answer).map(({ question: a, answer }) => ({ question: a, answer }));
    const control = running.current = new AbortController();
    setText(''); setBusy(true); setMissing(false); pointAt(null);
    setMessages((list) => [...list, { question: q }]);
    input.current?.focus();
    let got;
    try {
      const res = await fetch('/api/ki/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: q, account, tab, earlier }), signal: control.signal });
      const body = await res.json().catch(() => ({}));
      got = res.ok ? body : { error: body.detail || t('common.failed') };
    } catch { got = { error: t('ask.unreachable') }; }
    if (control.signal.aborted) return;
    if (cancelled.current && got.error === t('ai.question_running')) got = { error: t('ask.still_running') };
    else cancelled.current = false;
    setMessages((list) => [...list.slice(0, -1), { question: q, ...got }]);
    setBusy(false);
    if (!isWide.current) setUnseen(true);
    else if (got.go) reveal(got.target);   // asked to be shown, and still looking
  };

  const cancel = () => {
    running.current?.abort();
    cancelled.current = true;
    setBusy(false);
    setMessages((list) => [...list.slice(0, -1), { question: list[list.length - 1].question, cancelled: true }]);
    input.current?.focus();
  };

  const restart = () => {
    if (busy) { running.current?.abort(); cancelled.current = true; setBusy(false); }
    setMessages([]); setMissing(false); pointAt(null);
    input.current?.focus();
  };

  const last = messages[messages.length - 1];
  const pointer = <KiPointer onMissing={() => setMissing(true)} />;
  if (off) return pointer;

  const { pinned, wc, h, pw } = prefs;
  const working = busy || panel.news;
  const lift = aside ? 80 : 16;   // above the bar of editing or of a proposal
  const room = `calc(100vh - ${headerBottom + lift + 12}px)`;   // never over the header
  const centred = 'inset-x-0 mx-auto';
  const LOOK = {
    dot: { className: 'right-4 bottom-4 w-12 h-12 hover:bg-slate-800' },
    field: { className: `${centred} bottom-4 w-[min(16rem,calc(100vw-2rem))] h-12 hover:border-sky-500/60 cursor-text`, onClick: show },
    show: { className: `${centred} w-[min(32rem,calc(100vw-2rem))] min-h-12 cursor-pointer hover:border-sky-500/60`, style: { bottom: lift }, onClick: show },
    window: { className: centred, style: { bottom: lift, width: `min(${wc}px, calc(100vw - 1.5rem))`, ...windowHeight(h, messages.length > 0, room) } },
    pinned: { className: 'right-3', style: { bottom: aside ? lift : 12, width: `min(${pw}px, calc(100vw - 1.5rem))`, top: headerBottom + 12 } },
  }[shape];

  let content;
  if (shape === 'dot') {
    content = (
      <button ref={dock} onClick={show} aria-label={unseen ? t('ask.answer_ready') : t('ask.open')} title={unseen ? t('ask.answer_ready') : t('ask.open')} aria-keyshortcuts="Control+K"
        className="w-full h-full flex items-center justify-center rounded-3xl text-sky-300 focus-visible:outline-2 focus-visible:outline-sky-400">
        <AskMark size={26} />
        {(unseen || working) && <span aria-hidden className={`absolute top-0.5 right-0.5 w-2.5 h-2.5 rounded-full bg-sky-400 ${working ? 'animate-pulse motion-reduce:animate-none' : ''}`} />}
      </button>
    );
  } else if (shape === 'field') {
    content = (
      <div className="flex items-center gap-1 p-[5px]">
        <button ref={dock} aria-keyshortcuts="Control+K" title={t('ask.open')} className="min-w-0 flex-1 flex items-center gap-2.5 rounded-full pl-1 pr-1 h-9 text-left focus-visible:outline-2 focus-visible:outline-sky-400 cursor-pointer">
          <AskMark size={28} />
          <span className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-100">{busy ? t('ask.reading') : unseen ? t('ask.answer_ready') : t('ask.ai')}</span>
          {(unseen || panel.news) && !busy && <span aria-hidden className="shrink-0 w-2.5 h-2.5 rounded-full bg-sky-400" />}
          <kbd aria-hidden className="shrink-0 rounded-md border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[11px] font-sans text-slate-400">{t('ask.shortcut')}</kbd>
        </button>
        <IconButton label={t('ask.collapse')} onClick={(e) => { e.stopPropagation(); setPrefs({ hidden: true }); }}><ChevronDown size={16} /></IconButton>
      </div>
    );
  } else if (shape === 'show') {
    content = (
      <div className="flex items-center gap-3 py-[5px] pl-4 pr-2">
        <Crosshair size={16} aria-hidden className="shrink-0 text-sky-300" />
        <p role="status" className={`min-w-0 flex-1 text-sm line-clamp-2 ${missing ? 'text-amber-300' : 'text-slate-300'}`}>{missing ? t('ask.not_found') : busy ? t('ask.reading') : unseen ? t('ask.answer_ready') : last?.answer || t('ask.showing')}</p>
        <button autoFocus className="shrink-0 rounded-full border border-slate-600 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-sky-400">{t('ask.to_answer')}</button>
        <IconButton label={t('common.close')} onClick={(e) => { e.stopPropagation(); close(); }}><X size={16} /></IconButton>
      </div>
    );
  } else {
    content = (
      <>
        <ResizeHandles box={box} pinned={pinned} set={setPrefs} />
        <header className="flex items-center gap-1 pl-3 pr-2 pt-2.5">
          <div role="group" aria-label={t('ask.ai')} className="relative flex min-w-0 flex-1 rounded-full bg-slate-950/60 p-[3px]">
            <span aria-hidden className={`ki-knob ${editing ? 'ki-knob-edit' : ''}`} />
            <button type="button" aria-pressed={!editing} onClick={() => setWanted('ask')} className={`${MODE} ${editing ? 'text-slate-400' : 'text-sky-50'}`}><AskMark size={16} /><span className="truncate">{t('ask.title')}</span></button>
            <button type="button" aria-pressed={editing} disabled={!panel.board} title={panel.board ? undefined : t('ask.edit_only')} onClick={() => setWanted('edit')} className={`${MODE} ${editing ? 'text-orange-50' : 'text-slate-400'} disabled:opacity-40`}><EditMark size={16} /><span className="truncate">{t('ask.mode_edit')}</span></button>
          </div>
          <div className="ml-auto flex">
            {!!messages.length && <span className={editing ? 'invisible' : undefined}><IconButton label={t('ask.new_talk')} onClick={restart}><MessageSquarePlus size={16} /></IconButton></span>}
            <IconButton label={pinned ? t('ask.float') : t('ask.pin')} onClick={() => setPrefs({ pinned: !pinned })}>{pinned ? <PanelBottom size={16} /> : <PanelRight size={16} />}</IconButton>
            <IconButton label={t('ask.close_esc')} onClick={() => close()}><X size={16} /></IconButton>
          </div>
        </header>
        <p className="px-4 pt-1.5 text-xs text-slate-400">{editing ? t('ask.edit_note', { name: panel.board.name }) : t('ask.reads_only', { depot: depotName(account) })}</p>

        {editing && <div ref={slot} className="min-h-0 flex-1 flex flex-col overflow-y-auto overscroll-contain p-2 [&>:first-child]:mt-auto" />}
        {!editing && <>
        <div ref={scroller} role="log" aria-label={t('ask.talk')} className={`@container relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 ${messages.length || pinned ? 'py-4 space-y-6' : 'py-2'}`}>
          {!messages.length && (
            <div className="min-h-full flex flex-col justify-end gap-3">
              <p className="text-sm text-slate-400">{t('ask.intro')}</p>
              <div className="flex flex-wrap gap-2">
                {suggestions(tab, account).map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border border-slate-700 px-3 py-1.5 text-left text-[13px] text-slate-300 hover:border-sky-500/60 hover:bg-sky-500/10 hover:text-sky-100 transition-colors">{s}</button>)}
              </div>
            </div>
          )}
          {messages.map((m, i) => <Turn key={i} m={m} onShow={reveal} onRetry={i === messages.length - 1 && !busy ? () => ask(m.question) : null} />)}
          {busy && <Waiting onCancel={cancel} />}
          {missing && <p role="status" className="text-xs text-amber-300">{t('ask.not_found')}</p>}
        </div>

        <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="p-2">
          <div className="flex items-end gap-2 rounded-2xl border border-slate-700 bg-slate-950/70 py-1.5 pl-3.5 pr-1.5 focus-within:border-sky-500/70">
            <textarea ref={input} rows={1} value={text} maxLength={1000} aria-label={t('ask.question')} placeholder={messages.length ? t('ask.follow_up') : t('ask.field')}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(text); } }}
              className="min-w-0 flex-1 resize-none bg-transparent py-1.5 text-sm leading-5 text-slate-100 placeholder:text-slate-500 focus:outline-none" />
            <button type="submit" disabled={busy || !text.trim()} aria-label={t('ask.title')} title={t('ask.send_hint')}
              className="shrink-0 w-8 h-8 flex items-center justify-center rounded-full bg-sky-500 text-slate-950 hover:bg-sky-400 disabled:bg-slate-800 disabled:text-slate-500"><ArrowUp size={17} /></button>
          </div>
        </form>
        </>}
      </>
    );
  }

  // the same element in every form, so that it grows and shrinks instead of being replaced
  return (
    <>
      {pointer}
      <div ref={box} data-ki-chat={shape} role={wide ? 'dialog' : undefined} aria-label={wide ? t('ask.ai') : undefined} style={LOOK.style} onClick={LOOK.onClick} className={`${SURFACE} ${LOOK.className}`}>
        <div key={wide ? 'open' : shape} className={`ki-fade ${wide ? 'flex-1 min-h-0 flex flex-col' : shape === 'dot' ? 'h-full' : ''}`}>{content}</div>
      </div>
    </>
  );
}
