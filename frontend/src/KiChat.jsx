import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowUp, ChevronDown, Crosshair, MessageSquarePlus, PanelRight, PictureInPicture2, RotateCcw, Sparkles, Square, X } from 'lucide-react';
import { KiPointer, pointAt } from './kiPoint';
import { eur, signedEur, pct, num, tone, toDeDate } from './utils';
import { t } from './i18n';

/* The questions to the depot (PC only): a floating field at the bottom grows into a window over the page, which can
   also be pinned to the right. Ask in words, get an answer in words, the rows it rests on and "Zeig mir". */

const DEPOT_NAMES = { real: 'Echtgeld', sim: 'KI-Agent', regel: 'Algorithmus', live: 'Echtgeld · KI' };
const EVIDENCE_NAMES = { echtgeld: 'Echtgeld', ki: 'KI-Agent', regel: 'Algorithmus', live: 'Echtgeld · KI' };

// suggestions of the empty window: what fits the tab comes first, then what fits the account
const SUGGEST_TAB = {
  positions: { real: ['Welche Position liegt am weitesten im Minus?', 'Welche Aktie ist am größten?'], sim: ['Welche Position liegt am weitesten im Minus?', 'Warum wurde zuletzt gekauft?'] },
  trades: { real: ['Welcher Verkauf hat am meisten gebracht?', 'Was habe ich zuletzt gekauft?'], sim: ['Welcher Verkauf hat am meisten gebracht?', 'Warum wurde zuletzt verkauft?'] },
  structure: { real: ['Wie viel Dividende kommt pro Jahr?', 'Welche Aktie ist am größten?'], sim: ['Welche Aktie ist am größten?', 'Welche Branche überwiegt?'] },
  watchlist: { real: ['Was steigt heute auf der Watchlist am stärksten?'], sim: ['Was steigt heute auf der Watchlist am stärksten?'] },
  agent: { sim: ['Was war der Anlass der letzten Runde?', 'Wo sehe ich die Regeln?'] },
};
const SUGGEST_ACCOUNT = {
  real: ['Wann war mein schlechtester Tag?', 'Welche Aktie hat mir am meisten gebracht?', 'Wie lief der letzte Monat?'],
  sim: ['Warum hat der KI-Agent zuletzt verkauft?', 'Wie steht es seit dem Start?', 'Wo sehe ich die Regeln?'],
  regel: ['Wie steht der Algorithmus im Vergleich zur KI?', 'Was wurde zuletzt gehandelt?', 'Wo sehe ich die Regeln?'],
  live: ['Warum hat der KI-Agent zuletzt verkauft?', 'Wie steht es seit dem Start?', 'Wo sehe ich die Regeln?'],
};
const suggestions = (tab, account) => [...new Set([...(SUGGEST_TAB[tab]?.[account === 'real' ? 'real' : 'sim'] || []), ...SUGGEST_ACCOUNT[account]])].slice(0, 4);

const day = (v) => (/^\d{4}-\d{2}-\d{2}/.test(v || '') ? toDeDate(v.slice(0, 10)) : v);
const month = (v) => new Date(`${v}-01`).toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });

/** One evidence row: what and when, its figure and a second one. */
function summary({ table, row: r }) {
  const signed = (v) => (v == null ? null : <span className={tone(v)}>{signedEur(v)}</span>);
  switch (table) {
    case 'tage': return [day(r.datum), signed(r.tag_gewinn), pct(r.tag_pct)];
    case 'monate': return [month(r.monat), signed(r.gewinn), pct(r.rendite_pct)];
    case 'positionen': return [r.name, signed(r.gewinn), pct(r.gewinn_pct)];
    case 'umsaetze': return [`${day(r.datum)} · ${r.art} ${r.name}`, eur(r.betrag), `${num(r.stueck, r.stueck % 1 ? 3 : 0)} Stück`];
    case 'verkaeufe': return [`${day(r.verkauf)} · ${r.name}`, signed(r.gewinn), pct(r.gewinn_pct)];
    case 'dividenden': return [r.name, eur(r.pro_jahr), 'pro Jahr'];
    case 'watchlist': return [r.name, eur(r.kurs), pct(r.heute_pct)];
    case 'runden': return [`${day(r.datum)} ${r.uhrzeit || ''}`, r.art, r.anlass];
    case 'protokoll': return [`${day(r.datum)} · ${r.art} ${r.name || ''}`, r.kurs == null ? null : eur(r.kurs), null];
    case 'prognosen': return [`${day(r.datum)} · ${r.name}`, eur(r.kurs), null];
    default: return [r.name, null, null];
  }
}

/* ---------------------------------------------------------------- remembered look */

const PREFS_KEY = 'depot.chat';
const LIMITS = { w: [380, 1100], h: [320, 2000], pw: [340, 800] };
const clamp = (v, [lo, hi]) => Math.round(Math.min(hi, Math.max(lo, v)));

function usePrefs() {
  const [prefs, setPrefs] = useState(() => {
    const d = { pinned: false, hidden: false, w: 640, h: null, pw: 420 };   // h null: as high as the talk, up to a limit
    try {
      const s = JSON.parse(localStorage.getItem(PREFS_KEY)) || {};
      for (const k of ['pinned', 'hidden']) if (typeof s[k] === 'boolean') d[k] = s[k];
      for (const k of ['w', 'h', 'pw']) if (Number.isFinite(s[k])) d[k] = clamp(s[k], LIMITS[k]);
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

/** Handles on the edges of the window. Floating, it is centred, so a side moves both sides. */
function ResizeHandles({ box, pinned, set }) {
  const drag = (dirX, dirY) => (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const start = box.current.getBoundingClientRect();
    const { clientX: x0, clientY: y0 } = e;
    const move = (ev) => {
      const next = {};
      if (dirX) next[pinned ? 'pw' : 'w'] = clamp(Math.min(start.width + dirX * (ev.clientX - x0) * (pinned ? 1 : 2), window.innerWidth - 24), LIMITS[pinned ? 'pw' : 'w']);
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
    else set(dw ? { w: clamp(r.width + dw, LIMITS.w) } : { h: clamp(Math.min(r.height + dh, window.innerHeight - 96), LIMITS.h) });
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
      <button type="button" onPointerDown={drag(-1, pinned ? 0 : 1)} onKeyDown={keys} aria-label="Fenstergröße ändern (Pfeiltasten)" title="Größe ziehen"
        className={`${edge} -left-1 -top-1 w-5 h-5 rounded-tl-2xl ${pinned ? 'cursor-ew-resize' : 'cursor-nwse-resize'} focus-visible:outline-2 focus-visible:outline-sky-400`} />
    </>
  );
}

/* ---------------------------------------------------------------- talk */

function Evidence({ rows, onShow }) {
  return (
    <ul aria-label="Belege" className="grid gap-2 grid-cols-1 @lg:grid-cols-2">
      {rows.map((e, i) => {
        const [what, figure, extra] = summary(e);
        return (
          <li key={i} className="min-w-0">
            <button onClick={() => onShow(e.target)} title={`In der App zeigen: ${what}`}
              className="group w-full h-full text-left rounded-xl border border-slate-700/70 bg-slate-800/40 px-3 py-2 hover:border-sky-500/60 hover:bg-slate-800/80 focus-visible:outline-2 focus-visible:outline-sky-400 transition-colors">
              <span className="flex items-center gap-2 text-xs text-slate-400">
                <span className="min-w-0 flex-1 truncate">{what}</span>
                <Crosshair size={13} aria-hidden className="shrink-0 text-slate-600 group-hover:text-sky-300" />
              </span>
              <span className="mt-1 flex items-baseline gap-2 whitespace-nowrap">
                <span className="text-sm font-semibold tabular-nums text-slate-100">{figure}</span>
                <span className="min-w-0 truncate text-xs tabular-nums text-slate-500">{extra}</span>
                <span className="ml-auto text-[11px] text-slate-500">{EVIDENCE_NAMES[e.depot]}</span>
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
          <span role={m.error ? 'alert' : undefined} className="min-w-0 flex-1">{m.error || 'Abgebrochen.'}</span>
          {onRetry && <button onClick={onRetry} className="flex items-center gap-1.5 rounded-lg border border-slate-600 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"><RotateCcw size={12} />Noch einmal</button>}
        </div>
      )}
      {m.answer && (
        <div className="space-y-3">
          {m.answer.split(/\n\s*\n/).map((part, i) => <p key={i} className="text-[15px] leading-relaxed text-slate-100 whitespace-pre-line break-words">{part}</p>)}
          {m.target && (
            <div className="sticky -bottom-4 z-10 pointer-events-none py-2.5 bg-gradient-to-t from-slate-900 from-70% to-transparent">{/* stays in view under a long answer */}
              <button onClick={() => onShow(m.target)} className="pointer-events-auto flex items-center gap-2 rounded-full bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 shadow-lg shadow-black/50 hover:bg-sky-400"><Crosshair size={15} />Zeig mir</button>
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
      <span role="status" className="text-sm text-slate-400">liest deine Daten …</span>
      <button onClick={onCancel} className="ml-auto flex items-center gap-1.5 rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:bg-slate-800"><Square size={9} fill="currentColor" />Abbrechen</button>
    </div>
  );
}

const IconButton = ({ label, children, ...props }) => (
  <button type="button" aria-label={label} title={label} {...props}
    className="w-8 h-8 flex items-center justify-center rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-sky-400 disabled:opacity-30">{children}</button>
);

const SURFACE = 'fixed z-[35] border border-slate-700 bg-slate-900/95 backdrop-blur-xl shadow-2xl shadow-black/70';   // below the header and its menus

export default function KiChat({ account, tab }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [open, setOpen] = useState(false);
  const [showing, setShowing] = useState(false);   // the window makes room while "Zeig mir" points at a place
  const [unseen, setUnseen] = useState(false);
  const [prefs, setPrefs] = usePrefs();
  const box = useRef(null);
  const scroller = useRef(null);
  const input = useRef(null);
  const dock = useRef(null);
  const running = useRef(null);       // AbortController of the question under way
  const cancelled = useRef(false);    // the server still works on a cancelled question
  const isOpen = useRef(false);
  const refocus = useRef(false);
  const wide = open && !showing;
  const headerBottom = useHeaderBottom(wide);

  const show = () => { setOpen(true); setShowing(false); setUnseen(false); };
  const close = () => { refocus.current = true; setOpen(false); setShowing(false); setMissing(false); pointAt(null); };
  const reveal = (target) => { setMissing(false); setShowing(true); pointAt(target); };

  useEffect(() => { isOpen.current = open; }, [open]);
  useEffect(() => { if (wide) input.current?.focus(); }, [wide, prefs.pinned]);
  useEffect(() => { if (!open && refocus.current) { refocus.current = false; dock.current?.focus(); } }, [open]);

  // Strg+K opens and closes from anywhere, Escape closes while the focus is in here or nowhere
  useEffect(() => {
    const onKey = (e) => {
      if (document.querySelector('dialog[open], [aria-modal="true"]')) return;
      const inside = !!e.target.closest?.('[data-ki-chat]');
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (!wide) show();
        else if (inside) close();
        else input.current?.focus();
      } else if (e.key === 'Escape' && open && (inside || e.target === document.body)) {
        e.preventDefault();
        close();
      }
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
  }, [messages, busy, missing, wide, prefs.pinned]);

  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text, wide, prefs.pinned, prefs.w, prefs.pw]);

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
      got = res.ok ? body : { error: body.detail || 'Das hat nicht geklappt.' };
    } catch { got = { error: 'Die App ist nicht erreichbar.' }; }
    if (control.signal.aborted) return;
    if (cancelled.current && got.error === t('ai.question_running')) got = { error: 'Die abgebrochene Frage läuft noch zu Ende. Versuch es gleich noch einmal.' };
    else cancelled.current = false;
    setMessages((list) => [...list.slice(0, -1), { question: q, ...got }]);
    setBusy(false);
    if (!isOpen.current) setUnseen(true);
    if (got.go) { if (isOpen.current) reveal(got.target); else pointAt(got.target); }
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
  const pointer = <KiPointer onMissing={() => { setMissing(true); setShowing(false); }} />;

  if (!open) {
    if (prefs.hidden) {
      return (
        <>
          {pointer}
          <button ref={dock} data-ki-chat onClick={show} aria-label="Frag dein Depot (Strg+K)" title="Frag dein Depot (Strg+K)"
            className={`${SURFACE} right-4 bottom-4 w-11 h-11 flex items-center justify-center rounded-full text-sky-300 hover:bg-slate-800`}>
            <Sparkles size={18} />
            {unseen && <span aria-hidden className="absolute top-0 right-0 w-2.5 h-2.5 rounded-full bg-sky-400" />}
          </button>
        </>
      );
    }
    return (
      <>
        {pointer}
        <div data-ki-chat className={`${SURFACE} inset-x-0 mx-auto bottom-4 w-[min(26rem,calc(100vw-2rem))] flex items-center gap-1 rounded-full p-1.5 hover:border-sky-500/60 transition-colors`}>
          <button ref={dock} onClick={show} aria-keyshortcuts="Control+K" className="min-w-0 flex-1 flex items-center gap-2.5 rounded-full pl-3 pr-1 h-9 text-left focus-visible:outline-2 focus-visible:outline-sky-400 cursor-text">
            <Sparkles size={16} aria-hidden className="shrink-0 text-sky-300" />
            <span className={`min-w-0 flex-1 truncate text-sm ${unseen || busy ? 'text-slate-100' : 'text-slate-400'}`}>{busy ? 'liest deine Daten …' : unseen ? 'Die Antwort ist da' : text || 'Frag dein Depot …'}</span>
            <kbd aria-hidden className="shrink-0 rounded-md border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[11px] font-sans text-slate-400">Strg K</kbd>
          </button>
          <IconButton label="Eingabefeld wegklappen" onClick={() => { refocus.current = false; setPrefs({ hidden: true }); }}><ChevronDown size={16} /></IconButton>
        </div>
      </>
    );
  }

  if (showing) {
    return (
      <>
        {pointer}
        <div data-ki-chat className={`${SURFACE} ki-rise inset-x-0 mx-auto bottom-4 w-[min(36rem,calc(100vw-2rem))] flex items-center gap-3 rounded-2xl py-2.5 pl-4 pr-2`}>
          <Crosshair size={16} aria-hidden className="shrink-0 text-sky-300" />
          <p role="status" className="min-w-0 flex-1 text-sm text-slate-300 line-clamp-2">{last?.answer || 'Ich zeige dir die Stelle.'}</p>
          <button autoFocus onClick={show} className="shrink-0 rounded-full border border-slate-600 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-800">Zur Antwort</button>
          <IconButton label="Schließen" onClick={close}><X size={16} /></IconButton>
        </div>
      </>
    );
  }

  const { pinned, w, h, pw } = prefs;
  const room = `calc(100vh - ${headerBottom + 28}px)`;   // never over the header
  const style = pinned ? { width: `min(${pw}px, calc(100vw - 1.5rem))`, top: headerBottom + 12 }
    : { width: `min(${w}px, calc(100vw - 1.5rem))`, maxHeight: room, ...(messages.length ? (h ? { height: h } : { maxHeight: `min(40rem, ${room})` }) : {}) };

  return (
    <>
      {pointer}
      <section ref={box} data-ki-chat role="dialog" aria-label="Fragen" style={style}
        className={`${SURFACE} ki-rise flex flex-col rounded-2xl ${pinned ? 'right-3 bottom-3' : 'inset-x-0 mx-auto bottom-4'}`}>
        <ResizeHandles box={box} pinned={pinned} set={setPrefs} />
        <header className="flex items-center gap-2 pl-4 pr-2 pt-2 pb-1">
          <Sparkles size={15} aria-hidden className="shrink-0 text-sky-300" />
          <h2 className="text-sm font-semibold text-slate-100">Fragen</h2>
          <span className="min-w-0 truncate rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">{DEPOT_NAMES[account]}</span>
          <div className="ml-auto flex">
            {!!messages.length && <IconButton label="Neues Gespräch" onClick={restart}><MessageSquarePlus size={16} /></IconButton>}
            <IconButton label={pinned ? 'Wieder schweben lassen' : 'Rechts anheften'} onClick={() => setPrefs({ pinned: !pinned })}>{pinned ? <PictureInPicture2 size={16} /> : <PanelRight size={16} />}</IconButton>
            <IconButton label="Schließen (Esc)" onClick={close}><X size={16} /></IconButton>
          </div>
        </header>

        <div ref={scroller} role="log" aria-label="Gespräch" className={`@container relative min-h-0 overflow-y-auto overscroll-contain px-4 ${messages.length || pinned ? 'flex-1 py-4 space-y-6' : 'py-2'}`}>
          {!messages.length && (
            <div className={pinned ? 'h-full flex flex-col justify-end gap-3' : 'space-y-2.5'}>
              <p className="text-sm text-slate-400">Was möchtest du wissen? Ich lese nur, ich ändere nichts.</p>
              <div className="flex flex-wrap gap-2">
                {suggestions(tab, account).map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border border-slate-700 px-3 py-1.5 text-left text-[13px] text-slate-300 hover:border-sky-500/60 hover:bg-sky-500/10 hover:text-sky-100 transition-colors">{s}</button>)}
              </div>
            </div>
          )}
          {messages.map((m, i) => <Turn key={i} m={m} onShow={reveal} onRetry={i === messages.length - 1 && !busy ? () => ask(m.question) : null} />)}
          {busy && <Waiting onCancel={cancel} />}
          {missing && <p role="status" className="text-xs text-amber-300">Die Stelle finde ich in der Ansicht nicht (vielleicht ist die Karte ausgeblendet oder gefiltert).</p>}
        </div>

        <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="p-3 pt-2">
          <div className="flex items-end gap-2 rounded-2xl border border-slate-700 bg-slate-950/70 py-1.5 pl-3.5 pr-1.5 focus-within:border-sky-500/70">
            <textarea ref={input} rows={1} value={text} maxLength={1000} aria-label="Deine Frage" placeholder={messages.length ? 'Weiterfragen …' : 'Frag dein Depot …'}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(text); } }}
              className="min-w-0 flex-1 resize-none bg-transparent py-1.5 text-sm leading-5 text-slate-100 placeholder:text-slate-500 focus:outline-none" />
            <button type="submit" disabled={busy || !text.trim()} aria-label="Fragen" title="Fragen (Enter, neue Zeile mit Umschalt+Enter)"
              className="shrink-0 w-8 h-8 flex items-center justify-center rounded-full bg-sky-500 text-slate-950 hover:bg-sky-400 disabled:bg-slate-800 disabled:text-slate-500"><ArrowUp size={17} /></button>
          </div>
        </form>
      </section>
    </>
  );
}
