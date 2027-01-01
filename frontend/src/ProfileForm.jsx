import { useEffect, useRef, useState } from 'react';
import { Plus, Save, Search, X } from 'lucide-react';
import { Card } from './Views';
import { confirmDialog } from './dialog';
import { fmtNumber, t } from './i18n';
import { NumberInput, numberOf } from './NumberInput';
import { Rich } from './lang';

// What the user has typed survives a change of tab or a reload; it is only theirs, never a default
const DRAFT = 'depot.profileDraft';
const EMPTY = { values: { run: {}, engine: {}, control_group: {} }, stocks: [], benchmark: null };
const readDraft = () => { try { return { ...EMPTY, ...JSON.parse(localStorage.getItem(DRAFT)) }; } catch { return EMPTY; } };
const getJson = async (url, options) => {
  const r = await fetch(url, options);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || t('common.error'));
  return j;
};
const input = 'w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500';
const num = (v) => fmtNumber(v);

function Field({ f, value, onChange }) {
  const id = `rule-${f.key}`;
  let control;
  if (f.type === 'bool') {
    control = (
      <select id={id} className={input} value={value === true ? 'ja' : value === false ? 'nein' : ''} onChange={(e) => onChange(e.target.value ? e.target.value === 'ja' : null)}>
        <option value="">{t('profile.please_choose')}</option><option value="ja">{t('common.yes')}</option><option value="nein">{t('common.no')}</option>
      </select>
    );
  } else if (f.type === 'setups') {
    const on = value || [];
    control = f.options.map((o, i) => (
      <label key={o} className="flex items-center gap-2 text-sm text-slate-300 py-0.5">
        <input type="checkbox" checked={on.includes(o)} onChange={(e) => onChange(e.target.checked ? [...on, o] : on.filter((x) => x !== o))} />{f.option_labels?.[i] ?? o}
      </label>
    ));
  } else {
    control = f.type === 'time' ? <input id={id} className={input} type="time" value={value ?? ''} onChange={(e) => onChange(e.target.value)} />
      : <NumberInput id={id} className={input} inputMode={f.min < 0 ? 'text' : 'decimal'} value={value} onChange={onChange} />;
  }
  return (
    <div className="flex flex-col">
      <label htmlFor={id} className="text-sm font-medium text-slate-200">{f.label}</label>
      <p className="text-xs text-slate-500 mt-0.5 mb-1.5">{f.help}</p>
      <div className="mt-auto">{control}</div>
      {f.min != null && <p className="text-[11px] text-slate-500 mt-1">{t(f.optional ? 'profile.allowed_or_empty' : 'profile.allowed', { min: num(f.min), max: num(f.max) })}</p>}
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
    const timer = setTimeout(() => getJson(`/api/search?q=${encodeURIComponent(q.trim())}`)
      .then((j) => n === latest.current && setResults(j.results || [])).catch(() => {}), 300);
    return () => clearTimeout(timer);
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
        <input aria-label={label} className={`${input} !pl-9`} placeholder={t('profile.search', { label })} value={q} onChange={(e) => { setQ(e.target.value); setError(null); }} />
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

/** The draft keeps what was typed; the server gets numbers. */
const readValues = (form, values) => Object.fromEntries(form.sections.map((s) => [s.id, Object.fromEntries(Object.entries(values[s.id] || {}).map(([key, v]) => {
  const f = s.fields.find((x) => x.key === key);
  if (!f || typeof v !== 'string' || ['bool', 'setups', 'time'].includes(f.type)) return [key, v];
  try { return [key, numberOf(v)]; } catch (e) { throw new Error(`${f.label}: ${e.message}`, { cause: e }); }
}))]));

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
    if (!(await confirmDialog(t('profile.save_question')))) return;
    setBusy(true); setError(null);
    try {
      await getJson('/api/sim/profile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...draft, values: readValues(form, draft.values) }) });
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
      <Card title={t('profile.stock_list')}>
        <p className="text-sm text-slate-400 mb-3">{t('profile.stock_list_hint')}</p>
        <StockSearch label={t('profile.add_stock')} onPick={(s) => setDraft((d) => (d.stocks.some((x) => x.symbol === s.symbol) ? d : { ...d, stocks: [...d.stocks, s] }))} />
        <div className="mt-3 space-y-2">
          {draft.stocks.map((s) => (
            <div key={s.symbol} className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/40 p-2.5">
              <div className="min-w-0 flex-1 basis-40"><div className="text-sm truncate">{s.name}</div><div className="text-xs text-slate-500">{s.symbol} · {s.ccy}</div></div>
              <input aria-label={t('profile.sector_of', { name: s.name })} className={`${input} !w-44`} value={s.sector} onChange={(e) => setStock(s.symbol, { sector: e.target.value })} />
              <button type="button" title={t('profile.remove_stock', { name: s.name })} onClick={() => setDraft((d) => ({ ...d, stocks: d.stocks.filter((x) => x.symbol !== s.symbol) }))} className="p-2 rounded-lg text-slate-400 hover:bg-slate-800"><X size={15} /></button>
            </div>
          ))}
        </div>
        <h4 className="text-sm font-medium text-slate-200 mt-5">{t('profile.benchmark')}</h4>
        <p className="text-xs text-slate-500 mb-2">{t('profile.benchmark_hint')}</p>
        {draft.benchmark ? (
          <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/40 p-2.5">
            <div className="min-w-0 flex-1"><div className="text-sm truncate">{draft.benchmark.name}</div><div className="text-xs text-slate-500">{draft.benchmark.symbol} · {draft.benchmark.ccy}</div></div>
            <button type="button" title={t('profile.benchmark_remove')} onClick={() => setDraft((d) => ({ ...d, benchmark: null }))} className="p-2 rounded-lg text-slate-400 hover:bg-slate-800"><X size={15} /></button>
          </div>
        ) : <StockSearch label={t('profile.benchmark_choose')} onPick={(s) => setDraft((d) => ({ ...d, benchmark: s }))} />}
      </Card>
      <Card title={t('common.save')}>
        <ul className="text-sm text-slate-400 list-disc pl-5 space-y-1 mb-3">
          <li>{t('profile.built_in')}</li>
          <li><Rich k="profile.prompt_hint" /></li>
          <li>{t('profile.timer_hint')}</li>
          <li>{t('profile.no_advice')}</li>
        </ul>
        {error && <div role="alert" className="whitespace-pre-line rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200 mb-3">{error}</div>}
        <button type="submit" disabled={busy} className="px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40"><Save size={14} className="inline mr-1.5" />{t('profile.save_rules')}</button>
      </Card>
    </form>
  );
}
