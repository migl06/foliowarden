import { useCallback, useEffect, useRef, useState } from 'react';
import { Eye, Plus, Trash2, Pencil, Check, X, Loader2, Search, Bot, Star, Lock, Unlock, Bell } from 'lucide-react';
import AlarmsPanel from './Alarms';
import { TypedIn, useTypedCurrency } from './CurrencyNotes';
import { money, pct, tone, num } from './utils';
import { EarningsBadge } from './Earnings';
import { useLiveRefresh } from './live';
import { load as fetchNow, useData } from './cache';
import { Placeholder } from './Placeholder';
import { preset, t, typedNumber } from './i18n';
import { NumberInput, numberOf } from './NumberInput';
import { attempt, send } from './send';
import { marketText } from './market_texts';

const api = (url, method = 'GET', body) => send(url, body, { method });

const DEFAULT_LIST = 'Meine Watchlist'; // i18n-ok: stored id
const listName = (w) => preset('watchlist.default_name', w.name);

/** "+ Watchlist" button for the stock detail view. */
export function AddToWatchlist({ symbol, name }) {
  const [lists, setLists] = useState(null);
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(null);

  const add = async (wl) => {
    setOpen(false);
    await api(`/api/watchlists/${encodeURIComponent(wl)}/items`, 'POST', { symbol, name });
    setDone(wl);
  };
  const click = async () => {
    const d = await api('/api/watchlists').catch(() => ({ lists: [] }));
    const ls = d.lists || [];
    setLists(ls);
    if (ls.length <= 1) add(ls[0]?.id || DEFAULT_LIST);
    else setOpen((v) => !v);
  };

  if (!symbol) return null;
  return (
    <div className="relative inline-block mt-1.5">
      <button onClick={click} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] border ${done ? 'border-emerald-500/40 text-emerald-300' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`}>
        {done ? <Check size={12} /> : <Star size={12} />}{done ? t('watchlist.on') : t('watchlist.add')}
      </button>
      {open && (
        <div className="absolute z-10 mt-1 w-48 rounded-xl bg-slate-800 border border-slate-700 shadow-xl py-1">
          {lists.map((w) => (
            <button key={w.id} onClick={() => add(w.id)} className="block w-full text-left px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700">{listName(w)}</button>
          ))}
        </div>
      )}
    </div>
  );
}

function StockSearch({ onPick }) {
  const [q, setQ] = useState('');
  const [res, setRes] = useState([]);
  const [busy, setBusy] = useState(false);
  const timer = useRef(null);
  useEffect(() => {
    clearTimeout(timer.current);
    const query = q.trim();
    if (query.length < 2) { setRes([]); return undefined; }
    setBusy(true);
    timer.current = setTimeout(() => {
      fetch(`/api/search?q=${encodeURIComponent(query)}&limit=6`).then((r) => r.json())
        .then((d) => setRes(d.results || [])).catch(() => {}).finally(() => setBusy(false));
    }, 250);
    return () => clearTimeout(timer.current);
  }, [q]);
  const pick = (item) => { setQ(''); setRes([]); onPick(item); };
  return (
    <form className="relative" onSubmit={(e) => { e.preventDefault(); if (res[0]) pick(res[0]); else if (q.trim()) pick({ symbol: q.trim() }); }}>
      <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('watchlist.search')}
        className="w-full pl-9 pr-9 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-slate-100 placeholder:text-slate-500 focus:border-sky-500/50 outline-none" />
      {busy && <Loader2 size={14} className="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-slate-500" />}
      {res.length > 0 && (
        <div className="absolute z-20 mt-1 w-full rounded-xl bg-slate-900 border border-slate-700 shadow-2xl overflow-hidden">
          {res.map((r) => (
            <button type="button" key={r.symbol} onClick={() => pick(r)} className="w-full text-left px-3 py-2 hover:bg-slate-800 flex items-center gap-2">
              <span className="text-sm text-slate-100 truncate">{r.name || r.symbol}</span>
              <span className="ml-auto text-xs text-slate-500 shrink-0">{r.symbol}{r.exchange ? ` · ${marketText(r.exchange)}` : ''}</span>
            </button>
          ))}
        </div>
      )}
    </form>
  );
}

import { CompanyLogo } from './CompanyLogo';
import { confirmDialog } from './dialog';

function ItemRow({ it, listId, onChanged, openStock, onAlarm }) {
  const [edit, setEdit] = useState(false);
  const [note, setNote] = useState(it.note || '');
  const euros = it.target_price_eur ?? (it.currency ? null : it.target_price);
  const typed = it.target_typed || (euros ? { amount: euros, currency: 'EUR' } : null); // as it was typed, before there was a choice in euro
  const [target, setTarget] = useState(() => typedNumber(typed?.amount));
  const chosen = useTypedCurrency(), [picked, setPicked] = useState(typed?.currency || null), ccy = picked || chosen;
  const save = async () => {
    if (!await attempt(async () => api(`/api/watchlists/${encodeURIComponent(listId)}/items`, 'POST', { symbol: it.symbol, note, target_price: numberOf(target) ?? 0, currency: ccy }))) return;
    setEdit(false); onChanged();
  };
  const del = async () => { await attempt(() => api(`/api/watchlists/${encodeURIComponent(listId)}/items/${encodeURIComponent(it.symbol)}`, 'DELETE')); onChanged(); };

  return (
    <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3">
      <div className="flex items-start gap-3">
        <CompanyLogo symbol={it.symbol} isin={it.isin} name={it.name} size={32} className="rounded-xl shadow-sm" />
        <button onClick={() => openStock({ symbol: it.symbol, name: it.name })} className="text-left min-w-0">
          <div className="text-sm font-medium text-slate-100 flex items-center gap-1.5">
            <span className="truncate">{it.name || it.symbol}</span>
            {it.added_by === 'ki' && <span title={t('watchlist.by_ai')} className="shrink-0 inline-flex items-center gap-0.5 text-[10px] px-1.5 rounded bg-violet-500/15 text-violet-300"><Bot size={10} />{t('watchlist.ai')}</span>}
          </div>
          <div className="text-xs text-slate-500 flex items-center gap-1.5 mt-0.5">
            <span>{it.symbol}</span>
            {it.earnings_date && <EarningsBadge dateStr={it.earnings_date} compact />}
          </div>
        </button>
        <div className="ml-auto text-right shrink-0">
          <div className="text-sm font-semibold tabular-nums">{it.price != null ? money(it.price, it.currency) : '–'}</div>
          <div className={`text-xs tabular-nums ${tone(it.day_change_percent)}`}>{pct(it.day_change_percent)}</div>
        </div>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-[11px] text-slate-400">
        {it.since_added_percent != null && <span>{t('watchlist.since_added')}{' '}<b className={tone(it.since_added_percent)}>{pct(it.since_added_percent)}</b></span>}
        {it.target_price ? <span>{t('watchlist.target', { target_price: it.target_typed ? money(it.target_typed.amount, it.target_typed.currency) : money(it.target_price, it.currency) })} <b className={tone(it.to_target_percent)}>({pct(it.to_target_percent)})</b></span> : null}
        {it.raw_currency && it.raw_currency !== (it.currency || 'EUR') && it.raw_price != null && <span>{num(it.raw_price)} {it.raw_currency}</span>}
        <span className="ml-auto flex gap-1">
          <button onClick={() => onAlarm({ symbol: it.symbol, name: it.name, metric: 'price', op: 'above', value: typed?.amount || '', ...(typed ? { currency: typed.currency } : {}) })} className="p-1 rounded hover:bg-slate-800" title={t('watchlist.alarm')}><Bell size={13} /></button>
          <button onClick={() => setEdit((v) => !v)} className="p-1 rounded hover:bg-slate-800" title={t('watchlist.note_title')}><Pencil size={13} /></button>
          <button onClick={del} className="p-1 rounded hover:bg-slate-800 hover:text-rose-300" title={t('common.remove')}><Trash2 size={13} /></button>
        </span>
      </div>
      {it.note && !edit && <div className="mt-2 text-xs text-slate-300 whitespace-pre-line">{it.note}</div>}
      {edit && (
        <div className="mt-2 space-y-2">
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} placeholder={t('watchlist.note_placeholder')}
            className="w-full px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 outline-none" />
          <div className="flex gap-2">
            <TypedIn value={ccy} was={typed?.currency} onChange={setPicked} className="order-1" />
            <NumberInput value={target} onChange={setTarget} placeholder={t('watchlist.target_placeholder')}
              box="flex-1 min-w-0" className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 outline-none" />
            <button onClick={save} className="order-2 px-3 py-1.5 rounded-lg bg-sky-500 text-slate-950 text-xs font-semibold">{t('common.save')}</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function WatchlistView({ openStock, refreshSec }) {
  const { data, error } = useData('/api/watchlists');
  const [active, setActive] = useState(null);
  const [newName, setNewName] = useState(null);
  const [renaming, setRenaming] = useState(null);
  const [view, setView] = useState('lists');
  const [alarmPrefill, setAlarmPrefill] = useState(null);

  const load = useCallback(() => fetchNow('/api/watchlists').catch(() => {}), []);
  useLiveRefresh(refreshSec, load);

  const lists = data?.lists || [];
  const cur = lists.find((w) => w.id === active) || lists[0];

  const createList = async () => {
    await attempt(async () => {
      const wl = await api('/api/watchlists', 'POST', { name: newName });
      setNewName(null); setActive(wl.id); load();
    });
  };
  const renameList = async () => { if (await attempt(() => api(`/api/watchlists/${cur.id}/update`, 'POST', { name: renaming }))) { setRenaming(null); load(); } };
  const togglePrivate = async () => { await attempt(() => api(`/api/watchlists/${cur.id}/update`, 'POST', { private: !cur.private })); load(); };
  const openAlarm = (pre) => { setAlarmPrefill(pre); setView('alarms'); };
  const deleteList = async () => {
    if (!(await confirmDialog(t('watchlist.delete_question', { name: listName(cur) }), { confirmLabel: t('common.delete'), danger: true }))) return;
    if (await attempt(() => api(`/api/watchlists/${cur.id}`, 'DELETE'))) setActive(null);
    load();
  };
  const addStock = async (item) => {
    await attempt(() => api(`/api/watchlists/${encodeURIComponent(cur?.id || DEFAULT_LIST)}/items`, 'POST', { symbol: item.symbol, name: item.name }));
    load();
  };

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <div className="flex gap-1 p-1 rounded-xl bg-slate-900 border border-slate-800 w-fit">
        {[['lists', t('watchlist.lists'), Eye], ['alarms', t('watchlist.alarms'), Bell]].map(([k, l, Icon]) => (
          <button key={k} onClick={() => setView(k)} className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm ${view === k ? 'bg-slate-800 text-white' : 'text-slate-400'}`}><Icon size={14} />{l}</button>
        ))}
      </div>
      {view === 'alarms' ? <AlarmsPanel prefill={alarmPrefill} onPrefillUsed={() => setAlarmPrefill(null)} /> : (<>
      <div className="flex items-center gap-2 flex-wrap">
        {lists.map((w) => (
          <button key={w.id} onClick={() => setActive(w.id)}
            className={`px-3 py-1.5 rounded-xl text-sm ${cur?.id === w.id ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:text-slate-200 border border-transparent'}`}>
            {w.private && <Lock size={11} className="inline mr-1 text-amber-300" />}{listName(w)} <span className="text-xs text-slate-500">{w.items.length}</span>
          </button>
        ))}
        {newName == null ? (
          <button onClick={() => setNewName('')} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl text-xs text-slate-400 border border-dashed border-slate-700 hover:text-slate-200"><Plus size={13} />{t('watchlist.new_list')}</button>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); createList(); }} className="flex gap-1">
            <input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} placeholder={t('common.name')}
              className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 outline-none w-36" />
            <button className="p-1.5 rounded-lg bg-sky-500 text-slate-950"><Check size={14} /></button>
            <button type="button" onClick={() => setNewName(null)} className="p-1.5 rounded-lg text-slate-400"><X size={14} /></button>
          </form>
        )}
      </div>

      <StockSearch onPick={addStock} />
      {error && data && <div className="text-xs text-rose-300">{t('watchlist.reload_failed')}</div>}

      {!data ? (
        <Placeholder h={240} pending={!error} className="rounded-2xl border border-slate-800">{error ? t('watchlist.load_failed') : t('watchlist.loading')}</Placeholder>
      ) : !cur || cur.items.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-400">
          {t('watchlist.empty')}
        </div>
      ) : (
        <div className="space-y-2">
          {cur.items.map((it) => <ItemRow key={it.symbol} it={it} listId={cur.id} onChanged={load} openStock={openStock} onAlarm={openAlarm} />)}
        </div>
      )}

      {cur && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-slate-500 pt-2 whitespace-nowrap">
          {renaming == null ? (
            <>
              <button onClick={() => setRenaming(listName(cur))} className="inline-flex items-center gap-1 hover:text-slate-300"><Pencil size={12} />{t('watchlist.rename')}</button>
              <button onClick={togglePrivate} title={cur.private ? t('watchlist.ai_blocked_title') : t('watchlist.ai_allowed_title')} className={`inline-flex items-center gap-1 hover:text-slate-300 ${cur.private ? 'text-amber-300' : ''}`}>
                {cur.private ? <Lock size={12} /> : <Unlock size={12} />}{cur.private ? t('watchlist.private') : t('watchlist.ai_allowed')}
              </button>
              <button onClick={deleteList} className="inline-flex items-center gap-1 hover:text-rose-300"><Trash2 size={12} />{t('watchlist.delete_list')}</button>
            </>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); renameList(); }} className="flex gap-1">
              <input autoFocus value={renaming} onChange={(e) => setRenaming(e.target.value)} className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 outline-none" />
              <button className="px-2 rounded-lg bg-sky-500 text-slate-950"><Check size={13} /></button>
            </form>
          )}
          {refreshSec > 0 && <span className="ml-auto">{t('watchlist.every', { time: refreshSec >= 60 ? `${refreshSec / 60} min` : `${refreshSec} s` })}</span>}
        </div>
      )}
      </>)}
    </div>
  );
}
