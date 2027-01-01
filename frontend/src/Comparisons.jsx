import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowDown, ArrowUp, Eye, EyeOff, LineChart, Plus, Trash2, X } from 'lucide-react';
import { COMPARISONS, drawable, itemHint, itemName, useComparisons } from './comparisonList';
import { put } from './cache';
import { countryName } from './currency';
import { history } from './local/yahoo';
import DATA from './comparisons.json';
import { getLang, t, percent, readNumber } from './i18n';
import { NumberInput } from './NumberInput';

/** Countries of the Eurostat series of consumer prices that the German inflation comes from; Eurostat writes EL for Greece. */
const HICP = ['AT', 'BE', 'BG', 'CH', 'CY', 'CZ', 'DE', 'DK', 'EE', 'EL', 'ES', 'FI', 'FR', 'HR', 'HU', 'IE', 'IS', 'IT', 'LT', 'LU', 'LV', 'MT', 'NL', 'NO', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK', 'TR'];
const landOf = (geo) => countryName(geo === 'EL' ? 'GR' : geo);
const NEW_COLORS = ['#38bdf8', '#a3e635', '#fbbf24', '#c084fc', '#2dd4bf', '#f472b6', '#fb923c', '#818cf8'];
const INPUT = 'bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100';
const ICON = 'p-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30';

async function store(items) {
  const res = await fetch(COMPARISONS, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items }) });
  if (!res.ok) throw new Error(t('cmp.save_failed'));
  put(COMPARISONS, await res.json());
}

function Search({ onPick }) {
  const [q, setQ] = useState('');
  const [found, setFound] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) return undefined;
    let alive = true;
    const t = setTimeout(() => {
      fetch(`/api/search?q=${encodeURIComponent(q.trim())}`).then((r) => r.json())
        .then((d) => alive && setFound(d.results || [])).catch(() => alive && setFound([]));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [q]);
  return (
    <div>
      <input className={`${INPUT} w-full`} placeholder={t('cmp.search')} value={q} onChange={(e) => { setQ(e.target.value); setFound(null); }} />
      {q.trim().length >= 2 && (
        <div className="mt-1 max-h-52 overflow-y-auto rounded-lg border border-slate-800">
          {!found && <p className="px-3 py-2 text-xs text-slate-500">{t('common.searching')}</p>}
          {found && !found.length && <p className="px-3 py-2 text-xs text-slate-500">{t('common.nothing_found')}</p>}
          {(found || []).map((r) => (
            <button key={r.symbol} type="button" onClick={() => { setQ(''); onPick(r); }} className="w-full text-left px-3 py-2 hover:bg-slate-800">
              <span className="block text-sm truncate">{r.name}</span>
              <span className="block text-xs text-slate-500">{r.symbol} · {r.type || r.exchange}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Manager({ items, onClose }) {
  const [error, setError] = useState('');
  const [rate, setRate] = useState({ name: '', value: '' });
  const save = (next) => { setError(''); store(next).catch((e) => setError(e.message)); };
  const change = (id, patch) => save(items.map((i) => (i.id === id ? { ...i, ...patch } : i)));
  const move = (from, to) => { const next = [...items]; next.splice(to, 0, ...next.splice(from, 1)); save(next); };
  const add = (item) => {
    if (items.some((i) => i.id === item.id)) return setError(t('cmp.already', { name: item.name }));
    // what is added by hand is offered in the chart, as far as a line can be drawn for it
    save([...items, { color: NEW_COLORS[items.length % NEW_COLORS.length], ...item, chart: drawable(item) }]);
  };
  const addSearched = async ({ symbol, name }) => {
    setError('');
    try {
      const h = await history(symbol);
      if (!h.rows?.length) throw new Error('empty');
      const index = symbol.startsWith('^');
      const ccy = index ? 'EUR' : (h.currency || 'EUR').toUpperCase();
      add({ id: `s_${symbol}`, name, group: 'own', source: { type: 'price', symbol, ...(ccy !== 'EUR' ? { ccy } : {}) },
        hint: index ? t('cmp.index_hint') : ccy !== 'EUR' ? t('cmp.price_hint_ccy', { ccy }) : t('cmp.price_hint') });
    } catch { setError(t('cmp.no_prices', { name })); }
  };
  const addRate = (e) => {
    e.preventDefault();
    const value = readNumber(rate.value);
    if (value === null || !(value >= -5 && value <= 50)) return setError(t('cmp.rate_range'));
    const name = rate.name.trim() || t('cmp.rate_name', { rate: percent(value, String(value).split('.')[1]?.length || 0) });
    add({ id: `rate_${Date.now().toString(36)}`, name, group: 'safe', source: { type: 'rate', rate: value }, hint: t('cmp.rate_hint') });
    setRate({ name: '', value: '' });
  };
  const addInflation = (geo) => add({ id: `hicp_${geo}`, name: t('cmp.inflation_name', { country: landOf(geo) }), group: 'safe', source: { type: 'hicp', geo }, hint: itemHint(DATA.catalog.find((p) => p.id === 'inflation')) });
  const inflation = HICP.filter((geo) => !items.some((i) => i.source.type === 'hicp' && i.source.geo === geo)).map((geo) => [geo, landOf(geo)]).sort((a, b) => a[1].localeCompare(b[1], getLang()));
  const presets = DATA.catalog.filter((p) => !items.some((i) => i.id === p.id));
  return createPortal(
    <div className="fixed inset-0 z-50 bg-black/70 flex items-end sm:items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]" onClick={onClose}>
      <div role="dialog" aria-label={t('cmp.title')} className="w-full max-w-xl max-h-[85vh] overflow-y-auto rounded-2xl bg-slate-900 border border-slate-700 p-5 text-slate-100" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center mb-3"><h3 className="font-semibold">{t('cmp.title')}</h3><button type="button" title={t('common.close')} className="ml-auto p-1 hover:bg-slate-800 rounded-lg" onClick={onClose}><X size={18} /></button></div>
        <div className="space-y-1.5">
          {items.map((i, n) => (
            <div key={i.id} className={`flex max-md:flex-wrap max-md:justify-end items-center gap-1.5 ${i.hidden ? 'opacity-50' : ''}`}>
              <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: i.color }} />
              <input key={itemName(i)} aria-label={t('cmp.name_of', { i: itemName(i) })} title={itemHint(i)} defaultValue={itemName(i)} className={`${INPUT} flex-1 min-w-0 max-md:min-w-[80%]`}
                onBlur={(e) => { const name = e.target.value.trim(); if (name && name !== itemName(i)) change(i.id, { name }); else e.target.value = itemName(i); }}
                onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} />
              <button type="button" title={t('common.up')} className={ICON} disabled={n === 0} onClick={() => move(n, n - 1)}><ArrowUp size={14} /></button>
              <button type="button" title={t('common.down')} className={ICON} disabled={n === items.length - 1} onClick={() => move(n, n + 1)}><ArrowDown size={14} /></button>
              {drawable(i)
                ? <button type="button" title={i.chart ? t('cmp.chart_off') : t('cmp.chart_on')} aria-pressed={i.chart} className={`${ICON} ${i.chart ? 'text-sky-300' : 'text-slate-500'}`} onClick={() => change(i.id, { chart: !i.chart })}><LineChart size={14} /></button>
                : <span className="w-[26px]" />}
              <button type="button" title={i.hidden ? t('common.show') : t('common.hide')} className={ICON} onClick={() => change(i.id, { hidden: !i.hidden })}>{i.hidden ? <EyeOff size={14} /> : <Eye size={14} />}</button>
              <button type="button" title={t('common.remove')} className={`${ICON} text-rose-400`} onClick={() => save(items.filter((x) => x.id !== i.id))}><Trash2 size={14} /></button>
            </div>
          ))}
          {!items.length && <p className="text-sm text-slate-500 py-3">{t('cmp.none')}</p>}
        </div>
        {error && <p role="alert" className="text-xs text-amber-300 mt-3">{error}</p>}
        <h4 className="text-xs uppercase tracking-wide text-slate-500 mt-5 mb-2">{t('cmp.add')}</h4>
        <Search onPick={addSearched} />
        <form onSubmit={addRate} className="flex flex-wrap gap-2 mt-2">
          <input className={`${INPUT} flex-1 min-w-32`} placeholder={t('cmp.rate_name_eg')} value={rate.name} onChange={(e) => setRate({ ...rate, name: e.target.value })} />
          <NumberInput box="w-24" className={INPUT} placeholder={t('cmp.rate_pct')} value={rate.value} onChange={(value) => setRate((r) => ({ ...r, value }))} />
          <button type="submit" className="px-3 py-1.5 rounded-lg text-sm border border-slate-700 hover:bg-slate-800">{t('cmp.rate_add')}</button>
        </form>
        <select aria-label={t('cmp.inflation_add')} value="" onChange={(e) => addInflation(e.target.value)} className={`${INPUT} mt-2`}>
          <option value="" disabled>{t('cmp.inflation_add')}</option>
          {inflation.map(([geo, name]) => <option key={geo} value={geo}>{name}</option>)}
        </select>
        {presets.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mt-3">
            {presets.map((p) => (
              <button key={p.id} type="button" title={itemHint(p)} onClick={() => add({ ...p })} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs border border-slate-700 text-slate-300 hover:bg-slate-800"><Plus size={11} />{itemName(p)}</button>
            ))}
          </div>
        )}
      </div>
    </div>, document.body);
}

/** Opens the list of comparisons. */
export function ManageComparisons({ className = '' }) {
  const list = useComparisons();
  const [open, setOpen] = useState(false);
  if (!list) return null;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition ${className}`}><Plus size={12} />{t('cmp.add')}</button>
      {open && <Manager items={list.items} onClose={() => setOpen(false)} />}
    </>
  );
}
