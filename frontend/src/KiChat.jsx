import { useEffect, useRef, useState } from 'react';
import { ArrowUp, Crosshair, Loader2, Trash2, X } from 'lucide-react';
import { KiPointer, pointAt } from './kiPoint';
import { eur, signedEur, pct, num, tone, toDeDate } from './utils';

/* The question panel on the right (PC only): ask in words, get an answer in words, the rows it rests on and "Zeig mir". */

const DEPOT_NAMES = { real: 'Echtgeld', sim: 'KI-Agent', regel: 'Algorithmus', live: 'Echtgeld · KI' };
const EVIDENCE_NAMES = { echtgeld: 'Echtgeld', ki: 'KI-Agent', regel: 'Algorithmus', live: 'Echtgeld · KI' };
const EXAMPLES = ['Wann war mein schlechtester Tag?', 'Welche Aktie hat mir am meisten gebracht?', 'Warum hat der KI-Agent zuletzt verkauft?', 'Wo sehe ich die Regeln?'];

const day = (v) => (/^\d{4}-\d{2}-\d{2}/.test(v || '') ? toDeDate(v.slice(0, 10)) : v);
const month = (v) => new Date(`${v}-01`).toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });

/** One evidence row in two lines: what and when, then its figure. */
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

function Answer({ m }) {
  return (
    <div className="space-y-2">
      <p className="text-sm text-slate-200 leading-relaxed whitespace-pre-line">{m.answer}</p>
      {!!m.evidence.length && (
        <ul className="rounded-xl border border-slate-800 divide-y divide-slate-800/70 overflow-hidden">
          {m.evidence.map((e, i) => {
            const [what, figure, extra] = summary(e);
            return (
              <li key={i}>
                <button onClick={() => pointAt(e.target)} title="In der App zeigen" className="w-full flex items-baseline gap-2 px-2.5 py-1.5 text-left text-xs hover:bg-slate-800/60">
                  <span className="min-w-0 flex-1 truncate text-slate-400">{what}<span className="text-slate-600"> · {EVIDENCE_NAMES[e.depot]}</span></span>
                  <span className="tabular-nums text-slate-200 whitespace-nowrap">{figure}</span>
                  {extra && <span className="tabular-nums text-slate-500 whitespace-nowrap">{extra}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {m.target && <button onClick={() => pointAt(m.target)} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs border border-sky-500/40 text-sky-200 hover:bg-sky-500/10"><Crosshair size={13} />Zeig mir</button>}
    </div>
  );
}

export default function KiChat({ open, onClose, account, tab }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const end = useRef(null);
  const input = useRef(null);

  useEffect(() => { if (open) input.current?.focus(); }, [open]);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [messages, busy, missing, open]);

  const ask = async (question) => {
    const q = question.trim();
    if (!q || busy) return;
    const earlier = messages.filter((m) => m.answer).map(({ question: a, answer }) => ({ question: a, answer }));
    setText(''); setBusy(true); setMissing(false); pointAt(null);
    setMessages((list) => [...list, { question: q }]);
    let got;
    try {
      const res = await fetch('/api/ki/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: q, account, tab, earlier }) });
      const body = await res.json().catch(() => ({}));
      got = res.ok ? body : { error: body.detail || 'Das hat nicht geklappt.' };
    } catch { got = { error: 'Die App ist nicht erreichbar.' }; }
    setMessages((list) => [...list.slice(0, -1), { question: q, ...got }]);
    setBusy(false);
    if (got.go) pointAt(got.target);
  };

  return (
    <>
      <KiPointer onMissing={() => setMissing(true)} />
      {open && (
        <aside aria-label="Fragen" className="fixed right-0 top-16 bottom-0 z-30 w-[24rem] flex flex-col border-l border-slate-800 bg-slate-950/95 backdrop-blur-xl">
          <header className="flex items-center gap-2 px-4 py-3 border-b border-slate-800">
            <h2 className="text-sm font-semibold text-slate-100">Fragen</h2>
            <span className="text-xs text-slate-500">du bist in: {DEPOT_NAMES[account]}</span>
            {!!messages.length && <button onClick={() => { setMessages([]); setMissing(false); pointAt(null); }} disabled={busy} title="Gespräch leeren" className="ml-auto p-1.5 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800 disabled:opacity-30"><Trash2 size={15} /></button>}
            <button onClick={onClose} title="Schließen" className={`${messages.length ? '' : 'ml-auto '}p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800`}><X size={16} /></button>
          </header>
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
            {!messages.length && (
              <div className="space-y-2">
                <p className="text-sm text-slate-400">Frag nach deinen Depots, den Regeln oder den Runden. Die Antwort liest nur, sie ändert nichts.</p>
                {EXAMPLES.map((e) => <button key={e} onClick={() => ask(e)} className="block w-full text-left text-sm px-3 py-2 rounded-xl border border-slate-800 text-slate-300 hover:border-sky-500/40 hover:text-sky-200">{e}</button>)}
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className="space-y-2">
                <div className="ml-8 rounded-2xl rounded-br-md bg-sky-500/15 text-sky-100 text-sm px-3 py-2 w-fit justify-self-end">{m.question}</div>
                {m.error && <p className="text-sm text-rose-300">{m.error}</p>}
                {m.answer && <Answer m={m} />}
              </div>
            ))}
            {busy && <div className="flex items-center gap-2 text-sm text-slate-400"><Loader2 size={15} className="animate-spin" />liest deine Daten …</div>}
            {missing && <p className="text-xs text-amber-300">Die Stelle finde ich in der Ansicht nicht (vielleicht ist die Karte ausgeblendet oder gefiltert).</p>}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="p-3 border-t border-slate-800 flex gap-2">
            <input ref={input} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && onClose()} placeholder="Deine Frage …" maxLength={1000}
              className="flex-1 min-w-0 rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-sky-500/60" />
            <button type="submit" disabled={busy || !text.trim()} title="Fragen" className="w-9 h-9 flex items-center justify-center rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40"><ArrowUp size={17} /></button>
          </form>
        </aside>
      )}
    </>
  );
}
