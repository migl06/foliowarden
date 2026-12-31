// "Tax-free after holding": shows for gold and the like when each purchase can be sold tax-free.
import React, { useEffect } from 'react';
import { Hourglass } from 'lucide-react';
import { useData } from './cache';
import { holdingKind, schedule } from './holding';
import { saveTax } from './TaxSettings';
import { date, number, t } from './i18n';

const KEY = 'depot.holding'; // the choices of earlier versions, kept on this device only; now they are the kind of the paper

/** The user's choice per ISIN ('yes' or 'no') and how to change it: one answer with "kind of paper" in the tax settings. */
function useChoices() {
  const { data } = useData('/api/tax/settings');
  const choices = Object.fromEntries((data?.papers || []).filter((p) => p.by === 'user').map((p) => [p.isin, p.kind === 'private_sale' ? 'yes' : 'no']));
  const kindFor = (isin, value) => {
    if (value === 'yes') return 'private_sale';
    // "no" is only an answer where the app would have thought of it; everything else goes back to its suggestion
    return holdingKind(data.papers.find((p) => p.isin === isin) || { isin }) === 'no' ? null : 'other';
  };
  const offered = !!data?.kinds?.some((k) => k.id === 'private_sale' && (k.after_years === undefined || k.after_years === 1));
  useEffect(() => {
    if (!offered) return;
    const old = readOld();
    if (!old) return;
    const kinds = Object.fromEntries(Object.entries(old).filter(([isin]) => !(isin in choices)).map(([isin, v]) => [isin, kindFor(isin, v)]));
    saveTax({ kinds }).then((done) => { if (done) localStorage.removeItem(KEY); });
  }, [offered]); // eslint-disable-line react-hooks/exhaustive-deps
  return { choices, choose: (isin, value) => saveTax({ kinds: { [isin]: kindFor(isin, value) } }), offered };
}

function readOld() {
  try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; }
}

const amount = (n) => number(n, n % 1 ? 3 : 0);

function wait(days) {
  if (days < 14) return t('holding.days', { n: days });
  if (days < 61) return t('holding.weeks', { n: Math.round(days / 7), days });
  return t('holding.months', { n: Math.round(days / 30.44), days });
}

const button = 'px-2.5 py-1 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800';

function Position({ p, kind, choose }) {
  const lots = schedule(p.lots);
  const free = lots.filter((l) => !l.days).reduce((s, l) => s + l.shares, 0);
  return (
    <div className="rounded-xl border border-slate-800 p-3 space-y-2">
      <div className="flex flex-wrap justify-between items-baseline gap-2">
        <span className="font-semibold text-white">{p.name}<span className="ml-2 text-xs font-normal text-slate-500">{p.broker}</span></span>
        {kind === 'yes' && <span className="text-xs text-slate-400">{t('holding.free_of', { free: amount(free), total: amount(p.shares) })}</span>}
      </div>
      {kind === 'ask' ? (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-amber-300 basis-full">{t('holding.ask')}</span>
          <button className={button} onClick={() => choose(p.isin, 'yes')}>{t('holding.yes')}</button>
          <button className={button} onClick={() => choose(p.isin, 'no')}>{t('holding.no')}</button>
        </div>
      ) : (
        <ul className="divide-y divide-slate-800/60 text-xs tabular-nums">
          {lots.map((l, i) => (
            <li key={i} className="py-1.5 flex flex-wrap justify-between gap-x-3">
              <span className="text-slate-300">{t('holding.lot', { shares: amount(l.shares), day: date(l.date) })}</span>
              {l.days
                ? <span className="text-amber-300">{t('holding.from', { day: date(l.from), wait: wait(l.days) })}</span>
                : <span className="text-emerald-400 font-semibold">{t('holding.free')}</span>}
            </li>
          ))}
          {p.unknown > 0 && <li className="py-1.5 text-slate-500">{t('holding.unknown', { shares: amount(p.unknown) })}</li>}
        </ul>
      )}
    </div>
  );
}

/** Renders nothing unless something held has such a period. With `isin` it covers that position only and lets the user switch it. */
export function HoldingPeriod({ isin, broker }) {
  const { data } = useData('/api/tax/lots');
  const { choices, choose, offered } = useChoices();
  const all = (data?.positions || []).filter((p) => !isin || (p.isin === isin && (!broker || p.broker === broker)));
  const rows = all.map((p) => [p, holdingKind(p, choices)]).filter(([, kind]) => kind !== 'no');
  if (!offered || !all.length || (!isin && !rows.length)) return null; // no card with a heading only
  return (
    <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
      <div className="flex items-center gap-2.5">
        <Hourglass size={18} className="text-amber-300 shrink-0" />
        <h3 className="font-bold text-base text-white">{t('holding.title')}</h3>
      </div>
      {isin && (
        <label className="flex items-center gap-2 text-xs text-slate-300">
          <input type="checkbox" checked={holdingKind(all[0], choices) === 'yes'} onChange={(e) => choose(isin, e.target.checked ? 'yes' : 'no')} />
          {t('holding.applies')}
        </label>
      )}
      {rows.map(([p, kind]) => <Position key={`${p.broker}|${p.isin}`} p={p} kind={kind} choose={choose} />)}
      {(rows.length > 0 || isin) && <p className="text-[11px] text-slate-500">{t('holding.note')}</p>}
    </div>
  );
}
