import { useEffect, useRef, useState } from 'react';
import { Plus, Save, Search, X } from 'lucide-react';
import { Card } from './Views';
import { confirmDialog } from './dialog';

// What the user has typed survives a change of tab or a reload; it is only theirs, never a default
const DRAFT = 'depot.profileDraft';
const EMPTY = { values: { run: {}, engine: {}, control_group: {} }, stocks: [], benchmark: null };
const readDraft = () => { try { return { ...EMPTY, ...JSON.parse(localStorage.getItem(DRAFT)) }; } catch { return EMPTY; } };
const getJson = async (url, options) => {
  const r = await fetch(url, options);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || 'Fehler');
  return j;
};
const input = 'w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500';
const num = (v) => v.toLocaleString('de-DE');

function Field({ f, value, onChange }) {
  const id = `rule-${f.key}`;
  let control;
  if (f.type === 'bool') {
    control = (
      <select id={id} className={input} value={value === true ? 'ja' : value === false ? 'nein' : ''} onChange={(e) => onChange(e.target.value ? e.target.value === 'ja' : null)}>
        <option value="">Bitte wählen</option><option value="ja">Ja</option><option value="nein">Nein</option>
      </select>
    );
  } else if (f.type === 'setups') {
    const on = value || [];
    control = f.options.map((o) => (
      <label key={o} className="flex items-center gap-2 text-sm text-slate-300 py-0.5">
        <input type="checkbox" checked={on.includes(o)} onChange={(e) => onChange(e.target.checked ? [...on, o] : on.filter((x) => x !== o))} />{o}
      </label>
    ));
  } else {
    control = <input id={id} className={input} type={f.type === 'time' ? 'time' : 'text'} inputMode={f.type === 'time' ? undefined : f.min < 0 ? 'text' : 'decimal'} value={value ?? ''} onChange={(e) => onChange(e.target.value)} />;
  }
  return (
    <div className="flex flex-col">
      <label htmlFor={id} className="text-sm font-medium text-slate-200">{f.label}</label>
      <p className="text-xs text-slate-500 mt-0.5 mb-1.5">{f.help}</p>
      <div className="mt-auto">{control}</div>
      {f.min != null && <p className="text-[11px] text-slate-500 mt-1">erlaubt: {num(f.min)} bis {num(f.max)}{f.optional ? ', oder leer' : ''}</p>}
    </div>
  );
}

function StockSearch({ label, onPick }) {
  const [q, setQ] = useState('');
  const [results, setResults] = useState([]);
  const [error, setError] = useState(null);
  const latest = useRef(0);
  useEffect(() => {
    const n = ++latest.current;
    if (q.trim().length < 2) return undefined;
    const t = setTimeout(() => getJson(`/api/search?q=${encodeURIComponent(q.trim())}`)
      .then((j) => n === latest.current && setResults(j.results || [])).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [q]);
  const pick = async (r) => {
    setError(null);
    try {
      const s = await getJson(`/api/sim/profile/stock?symbol=${encodeURIComponent(r.symbol)}`);
      onPick({ ...s, name: s.name === s.symbol ? r.name : s.name });
      setQ(''); setResults([]);
    } catch (e) { setError(e.message); }
  };
  return (
    <div>
      <div className="relative">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
        <input aria-label={label} className={`${input} !pl-9`} placeholder={`${label}: Name, Ticker oder ISIN`} value={q} onChange={(e) => { setQ(e.target.value); setError(null); }} />
      </div>
      {error && <p className="text-sm text-amber-300 mt-2">{error}</p>}
      {q.trim().length >= 2 && results.length > 0 && (
        <div className="mt-1 rounded-lg border border-slate-700 bg-slate-900 divide-y divide-slate-800 max-h-72 overflow-y-auto">
          {results.map((r) => (
            <button key={r.symbol} type="button" onClick={() => pick(r)} className="w-full flex items-center gap-2 px-3 py-2 text-left text-sm hover:bg-slate-800">
              <Plus size={14} className="shrink-0 text-sky-400" /><span className="truncate">{r.name}</span>
              <span className="ml-auto shrink-0 text-xs text-slate-500">{r.symbol} · {r.exchange}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Creates the first trading profile: one field per rule, the stock list and the benchmark. */
export default function ProfileForm({ form, onSaved }) {
  const [draft, setDraft] = useState(readDraft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { try { localStorage.setItem(DRAFT, JSON.stringify(draft)); } catch { /* private mode */ } }, [draft]);
  const set = (section, key, v) => setDraft((d) => ({ ...d, values: { ...d.values, [section]: { ...d.values[section], [key]: v } } }));
  const setStock = (symbol, patch) => setDraft((d) => ({ ...d, stocks: d.stocks.map((s) => (s.symbol === symbol ? { ...s, ...patch } : s)) }));
  const save = async (e) => {
    e.preventDefault();
    if (!(await confirmDialog('Regeln und Aktienliste speichern? Danach kannst du sie in der App nicht mehr ändern, nur noch in den Dateien des Profils.'))) return;
    setBusy(true); setError(null);
    try {
      await getJson('/api/sim/profile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft) });
      localStorage.removeItem(DRAFT);
      await onSaved();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="space-y-4">
      {form.sections.map((s) => (
        <Card key={s.id} title={s.title}>
          <p className="text-sm text-slate-400 mb-4">{s.note}</p>
          <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-x-5 gap-y-4">
            {s.fields.map((f) => <Field key={f.key} f={f} value={draft.values[s.id]?.[f.key]} onChange={(v) => set(s.id, f.key, v)} />)}
          </div>
        </Card>
      ))}
      <Card title="Aktienliste">
        <p className="text-sm text-slate-400 mb-3">Nur diese Aktien dürfen gekauft werden. Die Branche zählt für den Höchstanteil, du kannst sie ändern.</p>
        <StockSearch label="Aktie hinzufügen" onPick={(s) => setDraft((d) => (d.stocks.some((x) => x.symbol === s.symbol) ? d : { ...d, stocks: [...d.stocks, s] }))} />
        <div className="mt-3 space-y-2">
          {draft.stocks.map((s) => (
            <div key={s.symbol} className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/40 p-2.5">
              <div className="min-w-0 flex-1 basis-40"><div className="text-sm truncate">{s.name}</div><div className="text-xs text-slate-500">{s.symbol} · {s.ccy}</div></div>
              <input aria-label={`Branche von ${s.name}`} className={`${input} !w-44`} value={s.sector} onChange={(e) => setStock(s.symbol, { sector: e.target.value })} />
              <button type="button" title={`${s.name} entfernen`} onClick={() => setDraft((d) => ({ ...d, stocks: d.stocks.filter((x) => x.symbol !== s.symbol) }))} className="p-2 rounded-lg text-slate-400 hover:bg-slate-800"><X size={15} /></button>
            </div>
          ))}
        </div>
        <h4 className="text-sm font-medium text-slate-200 mt-5">Vergleichs-ETF</h4>
        <p className="text-xs text-slate-500 mb-2">Daran wird gemessen, ob sich das Handeln gegenüber einfachem Halten lohnt.</p>
        {draft.benchmark ? (
          <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/40 p-2.5">
            <div className="min-w-0 flex-1"><div className="text-sm truncate">{draft.benchmark.name}</div><div className="text-xs text-slate-500">{draft.benchmark.symbol} · {draft.benchmark.ccy}</div></div>
            <button type="button" title="Vergleichs-ETF entfernen" onClick={() => setDraft((d) => ({ ...d, benchmark: null }))} className="p-2 rounded-lg text-slate-400 hover:bg-slate-800"><X size={15} /></button>
          </div>
        ) : <StockSearch label="Vergleichs-ETF wählen" onPick={(s) => setDraft((d) => ({ ...d, benchmark: s }))} />}
      </Card>
      <Card title="Speichern">
        <ul className="text-sm text-slate-400 list-disc pl-5 space-y-1 mb-3">
          <li>Fest eingebaut: Es wird immer die ganze Position verkauft, und der KI-Agent verkauft selbst nur im Plus.</li>
          <li>Die Anweisung an den KI-Agenten beginnt als neutraler Beispieltext ohne Strategie (<code>prompt.md</code> im Profil).</li>
          <li>Die tägliche Runde startet erst von allein, wenn du den Timer eingerichtet hast (README, „Handelsprofil“).</li>
          <li>Keine Anlageberatung. Die Werte legst du selbst fest.</li>
        </ul>
        {error && <div role="alert" className="whitespace-pre-line rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200 mb-3">{error}</div>}
        <button type="submit" disabled={busy} className="px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40"><Save size={14} className="inline mr-1.5" />Regeln speichern</button>
      </Card>
    </form>
  );
}
