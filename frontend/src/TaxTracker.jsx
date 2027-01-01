import { GrowFill } from './anim';
import React, { useState, useEffect, useRef } from 'react';
import { ShieldCheck, Calculator, ArrowRight, Settings2, Check, RefreshCw, AlertCircle } from 'lucide-react';
import { eur, money, pct, tone } from './utils';
import { percent, t } from './i18n';
import { useData } from './cache';
import { Placeholder } from './Placeholder';
import { KindSelect, saveTax, TaxBasis, TaxNotes, offText } from './TaxSettings';

// the same stock can be held at two brokers
const posKey = (p) => `${p.broker}|${p.isin}`;

const share = (v) => (v == null ? '–' : percent(v));

/** [key, loader] of "what tax would selling this cost", for the cache. */
export function taxSimRequest(p, shares) {
  const body = JSON.stringify({ isin: p.isin, broker: p.broker, shares: Number(shares) });
  return [`/api/tax/simulate#${body}`, () => fetch('/api/tax/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error('simulate'))))];
}

export function TaxTrackerWidget({ positions = [], onTradeSimulate }) {
  const { data: taxData, error: taxError } = useData('/api/tax/summary');
  const [editingLimit, setEditingLimit] = useState(false);
  const [limitInput, setLimitInput] = useState('1000');
  useEffect(() => { if (taxData) setLimitInput(String(taxData.allowance_total)); }, [taxData]);

  // Simulator state
  const [selectedIsin, setSelectedIsin] = useState(() => (positions[0] ? posKey(positions[0]) : ''));
  const [simShares, setSimShares] = useState(() => positions[0]?.shares || 1);

  // Set default selected ISIN when positions load
  useEffect(() => {
    if (positions.length && !selectedIsin) {
      setSelectedIsin(posKey(positions[0]));
      setSimShares(positions[0].shares || 1);
    }
  }, [positions, selectedIsin]);

  const activePos = positions.find((p) => posKey(p) === selectedIsin) || positions[0];

  useEffect(() => {
    if (activePos) {
      setSimShares(activePos.shares || 1);
    }
  }, [selectedIsin]);

  // the answer follows the selection and the number of shares; the previous one stays until it is there
  const request = activePos ? taxSimRequest(activePos, simShares) : null;
  const sim = useData(request?.[0], request?.[1]);
  const lastSim = useRef(null);
  if (sim.data && !sim.data.off) lastSim.current = sim.data;
  const simResult = sim.data?.off ? null : sim.data || lastSim.current;

  const saveLimit = async () => {
    const val = parseFloat(limitInput.replace(',', '.'));
    if (Number.isNaN(val) || val < 0) return;
    if (!await saveTax({ allowance: val })) return;
    setEditingLimit(false);
  };

  if (taxData?.off) {
    return <p className="p-5 rounded-2xl bg-slate-900 border border-slate-800 text-sm text-slate-400">{offText(taxData)}</p>;
  }

  if (!taxData && !taxError) {
    return <Placeholder h={620} className="rounded-2xl bg-slate-900 border border-slate-800">{t('tax.loading')}</Placeholder>;
  }

  const d = taxData || {
    year: 2026,
    allowance_total: 1000,
    allowance_used: 0,
    allowance_remaining: 1000,
    allowance_percent: 0,
    net_realized_ytd: 0,
    estimated_tax_paid: 0,
  };

  const hasAllowance = d.basis?.allowance !== false; // not every country has one
  const pctUsed = Math.min(100, Math.max(0, d.allowance_percent));

  return (
    <div className="space-y-6">
      {/* 1. SPARERPAUSCHBETRAG ÜBERSICHT */}
      <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="p-2 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <ShieldCheck size={20} />
            </span>
            <div>
              <h3 className="font-bold text-base text-white">{t(hasAllowance ? 'tax.title' : 'tax.title_plain', { year: d.year })}</h3>
              <p className="text-xs text-slate-400">
                {t(hasAllowance ? 'tax.subtitle' : 'tax.subtitle_plain')}
              </p>
            </div>
          </div>
          {hasAllowance && <div className="flex items-center gap-2">
            {editingLimit ? (
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={limitInput}
                  onChange={(e) => setLimitInput(e.target.value)}
                  className="w-24 px-2.5 py-1 text-xs rounded-lg bg-slate-800 border border-slate-700 text-white font-mono"
                  placeholder="1000"
                />
                <button
                  onClick={saveLimit}
                  className="p-1.5 rounded-lg bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30 text-xs font-semibold"
                >
                  <Check size={14} />
                </button>
              </div>
            ) : (
              <button
                onClick={() => setEditingLimit(true)}
                title={t('tax.limit_title')}
                className="flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-xl bg-slate-800/80 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"
              >
                <Settings2 size={13} />
                <span>{t('tax.limit')}</span>
              </button>
            )}
          </div>}
        </div>

        {/* Progress Bar */}
        {hasAllowance && <div className="space-y-2">
          <div className="flex justify-between items-center text-xs">
            <span className="font-semibold text-slate-300">
              {t('tax.used', { used: eur(d.allowance_used), total: eur(d.allowance_total), share: percent(pctUsed) })}
            </span>
            <span className={`font-semibold ${d.allowance_remaining > 0 ? 'text-emerald-400' : 'text-amber-400'}`}>
              {t('tax.still_free', { allowance_remaining: eur(d.allowance_remaining) })}
            </span>
          </div>
          <div className="w-full h-3 rounded-full bg-slate-950 overflow-hidden p-0.5 border border-slate-800">
            <GrowFill
              pct={pctUsed}
              className={`h-full rounded-full ${
                pctUsed >= 100
                  ? 'bg-rose-500'
                  : pctUsed > 80
                  ? 'bg-amber-400'
                  : 'bg-gradient-to-r from-emerald-500 to-teal-400'
              }`}
            />
          </div>
        </div>}

        {d.loss_carry_used > 0 && <p className="text-xs text-slate-400">{t('tax.carry_offset', { amount: eur(d.loss_carry_used) })}</p>}

        {/* 4 Key Metric Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
          {hasAllowance && <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">{t('tax.allowance')}</span>
            <span className="text-base font-black text-white">{eur(d.allowance_total)}</span>
          </div>}
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">{t('tax.realized_ytd')}</span>
            <span className={`text-base font-black ${tone(d.net_realized_ytd)}`}>{eur(d.net_realized_ytd)}</span>
          </div>
          {hasAllowance && <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-emerald-400/90 block">{t('tax.buffer')}</span>
            <span className="text-base font-black text-emerald-400">{eur(d.allowance_remaining)}</span>
          </div>}
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">{t('tax.due_ytd')}</span>
            <span className="text-base font-black text-slate-200">{eur(d.estimated_tax_paid)}</span>
          </div>
        </div>
        {d.dividends_ytd > 0 && <p className="text-xs text-slate-400">{t('tax.dividends_ytd', { amount: eur(d.dividends_ytd) })}</p>}
        <TaxNotes d={d} />
      </div>

      {/* 2. INTERAKTIVER VERKAUFS- & STEUER-SIMULATOR */}
      <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl space-y-5">
        <div className="flex items-center gap-2.5">
          <span className="p-2 rounded-xl bg-sky-500/10 text-sky-400 border border-sky-500/20">
            <Calculator size={20} />
          </span>
          <div>
            <h3 className="font-bold text-base text-white">{t('tax.simulator')}</h3>
            <p className="text-xs text-slate-400">
              {t('tax.simulator_hint')}
            </p>
          </div>
        </div>

        {positions.length === 0 ? (
          <p className="text-xs text-slate-500 py-3">{t('tax.no_positions')}</p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {/* Position selector */}
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
                  {t('tax.choose')}
                </label>
                <select
                  value={selectedIsin}
                  onChange={(e) => setSelectedIsin(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl bg-slate-800 border border-slate-700 text-white font-medium outline-none focus:border-sky-500"
                >
                  {positions.map((p) => (
                    <option key={posKey(p)} value={posKey(p)}>
                      {t('tax.option', { name: p.name, x: positions.some((o) => o !== p && o.isin === p.isin) ? ` · ${p.broker}` : '', shares: p.shares, current_price: money(p.current_price, p.currency) })}
                    </option>
                  ))}
                </select>
              </div>

              {/* Shares input */}
              <div>
                <div className="flex justify-between items-center mb-1.5">
                  <label className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    {t('tax.sell_shares')}
                  </label>
                  <button
                    onClick={() => setSimShares(activePos?.shares || 1)}
                    className="text-[11px] text-sky-400 hover:text-sky-300 font-semibold"
                  >
                    {t('tax.all', { x: activePos?.shares || 0 })}
                  </button>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="range"
                    min="0.1"
                    max={activePos?.shares || 1}
                    step="0.1"
                    value={simShares}
                    onChange={(e) => setSimShares(Number(e.target.value))}
                    className="flex-1 accent-sky-500"
                  />
                  <input
                    type="number"
                    min="0.001"
                    max={activePos?.shares || 1}
                    step="any"
                    value={simShares}
                    onChange={(e) => setSimShares(Number(e.target.value))}
                    className="w-20 px-2 py-1.5 text-xs text-right rounded-xl bg-slate-800 border border-slate-700 text-white font-mono"
                  />
                </div>
              </div>
            </div>

            {activePos && (
              <div>
                <span className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">{t('tax.kind')}</span>
                <KindSelect isin={activePos.isin} />
              </div>
            )}

            {/* Simulation Results Table */}
            {!simResult && activePos && <Placeholder h={230} pending={!sim.error} className="rounded-2xl border border-slate-800/80">{sim.error ? t('tax.failed') : t('tax.calculating')}</Placeholder>}
            {simResult && (
              <div className="p-4 rounded-2xl bg-slate-950 border border-slate-800/80 space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                  <div>
                    <span className="text-slate-500 block">{t('tax.proceeds')}</span>
                    <span className="text-sm font-bold text-white">{eur(simResult.proceeds)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">{t('tax.cost')}</span>
                    <span className="text-sm font-medium text-slate-300">{eur(simResult.cost_basis)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">{t('tax.realized')}</span>
                    <span className={`text-sm font-black ${tone(simResult.capital_gain)}`}>
                      {eur(simResult.capital_gain)}
                    </span>
                  </div>
                </div>

                <div className="pt-2 border-t border-slate-800/80 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  {simResult.loss_applied > 0 && (
                    <div>
                      <span className="text-slate-500 block">{t('tax.losses_used')}</span>
                      <span className="font-semibold text-emerald-400">{eur(simResult.loss_applied)}</span>
                    </div>
                  )}
                  {!simResult.private_sale && simResult.exempt !== 0 && (
                    <div>
                      <span className="text-slate-500 block">{t('tax.exempt')}</span>
                      <span className="font-semibold text-emerald-400">{eur(simResult.exempt)}</span>
                    </div>
                  )}
                  {hasAllowance && <div>
                    <span className="text-slate-500 block">{t('tax.allowance_used')}</span>
                    <span className="font-semibold text-emerald-400">
                      {eur(simResult.allowance_applied)}
                    </span>
                  </div>}
                  <div>
                    <span className="text-slate-500 block">{t('tax.taxable')}</span>
                    <span className="font-semibold text-slate-300">
                      {eur(simResult.taxable_gain)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">{t('tax.expected', { rate: share(simResult.tax_rate_percent) })}</span>
                    <span className={`font-semibold ${simResult.estimated_tax > 0 ? 'text-rose-400' : 'text-slate-400'}`}>
                      {eur(simResult.estimated_tax)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">{t('tax.effective')}</span>
                    <span className="font-semibold text-amber-400">
                      {share(simResult.effective_tax_percent)}
                    </span>
                  </div>
                </div>

                {simResult.private_sale && <p className="text-xs text-slate-400">{t('tax.private_sale')}</p>}
                <TaxNotes d={simResult} />

                {/* Net Payout Banner */}
                <div className="p-3 rounded-xl bg-gradient-to-r from-emerald-500/10 via-teal-500/10 to-transparent border border-emerald-500/30 flex items-center justify-between">
                  <div>
                    <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400/90 block">
                      {t('tax.net')}
                    </span>
                    <span className="text-lg font-black text-emerald-300">
                      {eur(simResult.net_proceeds)}
                    </span>
                  </div>
                  {hasAllowance && <div className="text-right text-[11px] text-slate-400">
                    <div>{t('tax.after')}</div>
                    <div className="font-bold text-white">{t('tax.free', { allowance_remaining_after: eur(simResult.allowance_remaining_after) })}</div>
                  </div>}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}


export function TaxYearsWidget() {
  const { data: d, error } = useData('/api/tax/yearly');
  if (!d) return <Placeholder h={220} pending={!error} className="rounded-2xl bg-slate-900 border border-slate-800">{error ? t('tax.years_failed') : t('tax.years_loading')}</Placeholder>;
  const years = [...d.years].reverse();
  if (!years.length) return null;
  return (
    <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
      <div>
        <h3 className="font-bold text-base text-white">{t('tax.years_title')}</h3>
        {d.basis?.allowance !== false && <p className="text-xs text-slate-500">{t('tax.years_hint')}</p>}
      </div>
      {years.map((y) => (
        <div key={y.year} className="rounded-xl border border-slate-800 p-3 space-y-2">
          <div className="flex justify-between items-baseline">
            <span className="font-semibold text-white">{y.year}</span>
            <span className={`tabular-nums font-semibold ${tone(y.net)}`}>{t('tax.net_of', { net: eur(y.net) })}</span>
          </div>
          <table className="w-full text-xs tabular-nums">
            <thead><tr className="text-slate-500 text-right"><th className="text-left font-medium">{t('common.broker')}</th><th className="font-medium">{t('tax.gains')}</th><th className="font-medium">{t('tax.losses')}</th><th className="font-medium">{t('tax.balance')}</th></tr></thead>
            <tbody>
              {Object.entries(y.brokers).map(([b, v]) => (
                <tr key={b} className="border-t border-slate-800/60 text-right">
                  <td className="text-left py-1 text-slate-300">{b}</td>
                  <td className="text-emerald-400">{eur(v.gains)}</td>
                  <td className="text-rose-400">{eur(v.losses)}</td>
                  <td className={tone(v.net)}>{eur(v.net)}</td>
                </tr>
              ))}
              <tr className="border-t border-slate-700 text-right font-semibold">
                <td className="text-left py-1">{t('common.total')}</td>
                <td className="text-emerald-400">{eur(y.gains)}</td><td className="text-rose-400">{eur(y.losses)}</td><td className={tone(y.net)}>{eur(y.net)}</td>
              </tr>
            </tbody>
          </table>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div><span className="text-slate-500 block">{t('tax.offset')}</span>{eur(y.offset)}</div>
            <div><span className="text-slate-500 block">{t(y.carry_in > 0 ? 'tax.carry_from_last' : 'tax.carry')}</span>{y.carry_in > 0 ? `${eur(y.carry_in)} → ${eur(y.carry_out)}` : eur(y.carry_out)}</div>
            <div><span className="text-slate-500 block">{d.basis?.allowance === false ? t('tax.taxable_year') : t('tax.taxable_after', { allowance: eur(y.allowance, 0) })}</span>{eur(y.taxable)}</div>
            <div><span className="text-slate-500 block">{t('tax.due_paid')}</span>{eur(y.tax_due)} / {eur(y.tax_paid)}</div>
            {y.dividends !== 0 && <div><span className="text-slate-500 block">{t('tax.dividends')}</span>{eur(y.dividends)}</div>}
            {y.exempt !== 0 && <div><span className="text-slate-500 block">{t('tax.exempt')}</span>{eur(y.exempt)}</div>}
            {y.private_sales !== 0 && <div><span className="text-slate-500 block">{t('tax.private_sales')}</span>{eur(y.private_sales)}</div>}
          </div>
          {y.pots.stock > 0 && <p className="text-[11px] text-slate-400">{t('tax.pots', { stock: eur(y.pots.stock), other: eur(y.pots.other) })}</p>}
          {y.pots.gains !== undefined && y.carry_out > 0 && <p className="text-[11px] text-slate-400">{t('tax.pots_gains', { gains: eur(y.pots.gains), other: eur(y.pots.other) })}</p>}
          {Object.keys(y.brokers).length > 1 && Object.entries(y.bank_pots).map(([b, v]) => (
            <p key={b} className="text-[11px] text-slate-500">{t('tax.bank_pots', { broker: b, stock: eur(v.stock ?? 0), other: eur(v.other) })}</p>
          ))}
          <TaxNotes d={y} disclaimer={false} />
        </div>
      ))}
      <TaxBasis d={d} />
      <TaxNotes d={d} />
    </div>
  );
}
