import { GrowFill } from './anim';
import React, { useState, useEffect } from 'react';
import { ShieldCheck, Calculator, ArrowRight, Settings2, Check, RefreshCw, AlertCircle } from 'lucide-react';
import { eur, pct, tone } from './utils';

// the same stock can be held at two brokers
const posKey = (p) => `${p.broker}|${p.isin}`;

export function TaxTrackerWidget({ positions = [], onTradeSimulate }) {
  const [taxData, setTaxData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [editingLimit, setEditingLimit] = useState(false);
  const [limitInput, setLimitInput] = useState('1000');

  // Simulator state
  const [selectedIsin, setSelectedIsin] = useState('');
  const [simShares, setSimShares] = useState(1);
  const [simResult, setSimResult] = useState(null);
  const [simLoading, setSimLoading] = useState(false);

  const loadTaxSummary = async () => {
    try {
      const res = await fetch('/api/tax/summary');
      if (res.ok) {
        const d = await res.json();
        setTaxData(d);
        setLimitInput(String(d.allowance_total));
      }
    } catch {
      /* offline */
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTaxSummary();
  }, []);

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

  // Run simulation whenever selection or shares change
  useEffect(() => {
    if (!activePos) return;
    let cancelled = false;
    const runSim = async () => {
      setSimLoading(true);
      try {
        const res = await fetch('/api/tax/simulate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ isin: activePos.isin, broker: activePos.broker, shares: Number(simShares) }),
        });
        if (res.ok && !cancelled) {
          const r = await res.json();
          setSimResult(r);
        }
      } catch {
        /* offline */
      } finally {
        if (!cancelled) setSimLoading(false);
      }
    };
    const t = setTimeout(runSim, 150);
    return () => { cancelled = true; clearTimeout(t); };
  }, [activePos?.isin, activePos?.broker, simShares]);

  const saveLimit = async () => {
    const val = parseFloat(limitInput.replace(',', '.'));
    if (Number.isNaN(val) || val < 0) return;
    try {
      await fetch('/api/tax/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sparerpauschbetrag: val }),
      });
      setEditingLimit(false);
      loadTaxSummary();
    } catch {
      /* error */
    }
  };

  if (loading && !taxData) {
    return <div className="p-6 rounded-2xl bg-slate-900 border border-slate-800 text-center text-slate-500 text-sm">Lade Steuerdaten …</div>;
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
              <h3 className="font-bold text-base text-white">Steuer & Sparerpauschbetrag {d.year}</h3>
              <p className="text-xs text-slate-400">
                Automatischer Freibetrags-Tracker für realisierte Gewinne und Dividenden
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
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
                title="Freibetrag anpassen (z. B. 1.000 € Single / 2.000 € Verheiratet)"
                className="flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-xl bg-slate-800/80 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"
              >
                <Settings2 size={13} />
                <span>Limit anpassen</span>
              </button>
            )}
          </div>
        </div>

        {/* Progress Bar */}
        <div className="space-y-2">
          <div className="flex justify-between items-center text-xs">
            <span className="font-semibold text-slate-300">
              {eur(d.allowance_used)} von {eur(d.allowance_total)} genutzt ({pctUsed.toFixed(1)} %)
            </span>
            <span className={`font-semibold ${d.allowance_remaining > 0 ? 'text-emerald-400' : 'text-amber-400'}`}>
              {eur(d.allowance_remaining)} noch steuerfrei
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
        </div>

        {/* 4 Key Metric Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">Freibetrag</span>
            <span className="text-base font-black text-white">{eur(d.allowance_total)}</span>
          </div>
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">Realisierter Gewinn YTD</span>
            <span className={`text-base font-black ${tone(d.net_realized_ytd)}`}>{eur(d.net_realized_ytd)}</span>
          </div>
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-emerald-400/90 block">Steuerfreier Puffer</span>
            <span className="text-base font-black text-emerald-400">{eur(d.allowance_remaining)}</span>
          </div>
          <div className="p-3 rounded-2xl bg-slate-950/70 border border-slate-800/80">
            <span className="text-[10px] uppercase font-bold text-slate-400 block">Fällige Steuer YTD</span>
            <span className="text-base font-black text-slate-200">{eur(d.estimated_tax_paid)}</span>
          </div>
        </div>
      </div>

      {/* 2. INTERAKTIVER VERKAUFS- & STEUER-SIMULATOR */}
      <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl space-y-5">
        <div className="flex items-center gap-2.5">
          <span className="p-2 rounded-xl bg-sky-500/10 text-sky-400 border border-sky-500/20">
            <Calculator size={20} />
          </span>
          <div>
            <h3 className="font-bold text-base text-white">Verkaufs- & Steuer-Simulator</h3>
            <p className="text-xs text-slate-400">
              Prüfen Sie vor einem Verkauf exakt, wie viel Abgeltungsteuer anfällt und was netto ankommt
            </p>
          </div>
        </div>

        {positions.length === 0 ? (
          <p className="text-xs text-slate-500 py-3">Keine offenen Positionen zum Simulieren vorhanden.</p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {/* Position selector */}
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
                  Position wählen
                </label>
                <select
                  value={selectedIsin}
                  onChange={(e) => setSelectedIsin(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl bg-slate-800 border border-slate-700 text-white font-medium outline-none focus:border-sky-500"
                >
                  {positions.map((p) => (
                    <option key={posKey(p)} value={posKey(p)}>
                      {p.name}{positions.some((o) => o !== p && o.isin === p.isin) ? ` · ${p.broker}` : ''} ({p.shares} Stk. · {eur(p.current_price)})
                    </option>
                  ))}
                </select>
              </div>

              {/* Shares input */}
              <div>
                <div className="flex justify-between items-center mb-1.5">
                  <label className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    Stückzahl verkaufen
                  </label>
                  <button
                    onClick={() => setSimShares(activePos?.shares || 1)}
                    className="text-[11px] text-sky-400 hover:text-sky-300 font-semibold"
                  >
                    Alles ({activePos?.shares || 0})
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

            {/* Simulation Results Table */}
            {simResult && (
              <div className="p-4 rounded-2xl bg-slate-950 border border-slate-800/80 space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                  <div>
                    <span className="text-slate-500 block">Brutto-Verkaufserlös:</span>
                    <span className="text-sm font-bold text-white">{eur(simResult.proceeds)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Kaufwert (Einstand):</span>
                    <span className="text-sm font-medium text-slate-300">{eur(simResult.cost_basis)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Realisierter Gewinn:</span>
                    <span className={`text-sm font-black ${tone(simResult.capital_gain)}`}>
                      {eur(simResult.capital_gain)}
                    </span>
                  </div>
                </div>

                <div className="pt-2 border-t border-slate-800/80 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  {simResult.loss_applied > 0 && (
                    <div>
                      <span className="text-slate-500 block">Verluste verrechnet:</span>
                      <span className="font-semibold text-emerald-400">{eur(simResult.loss_applied)}</span>
                    </div>
                  )}
                  <div>
                    <span className="text-slate-500 block">Freibetrag genutzt:</span>
                    <span className="font-semibold text-emerald-400">
                      {eur(simResult.allowance_applied)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Steuerpflichtiger Anteil:</span>
                    <span className="font-semibold text-slate-300">
                      {eur(simResult.taxable_gain)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Voraussichtl. Steuer (26,38 %):</span>
                    <span className={`font-semibold ${simResult.estimated_tax > 0 ? 'text-rose-400' : 'text-slate-400'}`}>
                      {eur(simResult.estimated_tax)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Effektiver Steuersatz:</span>
                    <span className="font-semibold text-amber-400">
                      {simResult.effective_tax_percent.toFixed(1)} %
                    </span>
                  </div>
                </div>

                {/* Net Payout Banner */}
                <div className="p-3 rounded-xl bg-gradient-to-r from-emerald-500/10 via-teal-500/10 to-transparent border border-emerald-500/30 flex items-center justify-between">
                  <div>
                    <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400/90 block">
                      Tatsächlicher Netto-Zufluss aufs Konto
                    </span>
                    <span className="text-lg font-black text-emerald-300">
                      {eur(simResult.net_proceeds)}
                    </span>
                  </div>
                  <div className="text-right text-[11px] text-slate-400">
                    <div>Freibetrag danach:</div>
                    <div className="font-bold text-white">{eur(simResult.allowance_remaining_after)} frei</div>
                  </div>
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
  const [d, setD] = useState(null);
  useEffect(() => {
    fetch('/api/tax/yearly').then((r) => (r.ok ? r.json() : null)).then(setD).catch(() => {});
  }, []);
  if (!d) return <div className="p-6 rounded-2xl bg-slate-900 border border-slate-800 text-center text-slate-500 text-sm">Lade Verlustverrechnung …</div>;
  const years = [...d.years].reverse();
  if (!years.length) return null;
  return (
    <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
      <div>
        <h3 className="font-bold text-base text-white">Gewinne & Verluste je Jahr und Broker</h3>
        <p className="text-xs text-slate-500">Gewinne und Verluste aller Broker werden verrechnet, nur der Rest wird besteuert (nach Freibetrag).</p>
      </div>
      {years.map((y) => (
        <div key={y.year} className="rounded-xl border border-slate-800 p-3 space-y-2">
          <div className="flex justify-between items-baseline">
            <span className="font-semibold text-white">{y.year}</span>
            <span className={`tabular-nums font-semibold ${tone(y.net)}`}>Netto {eur(y.net)}</span>
          </div>
          <table className="w-full text-xs tabular-nums">
            <thead><tr className="text-slate-500 text-right"><th className="text-left font-medium">Broker</th><th className="font-medium">Gewinne</th><th className="font-medium">Verluste</th><th className="font-medium">Saldo</th></tr></thead>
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
                <td className="text-left py-1">Gesamt</td>
                <td className="text-emerald-400">{eur(y.gains)}</td><td className="text-rose-400">{eur(y.losses)}</td><td className={tone(y.net)}>{eur(y.net)}</td>
              </tr>
            </tbody>
          </table>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div><span className="text-slate-500 block">Verrechnet</span>{eur(y.offset)}</div>
            <div><span className="text-slate-500 block">Verlustvortrag{y.carry_in > 0 ? ' (aus Vorjahr)' : ''}</span>{y.carry_in > 0 ? `${eur(y.carry_in)} → ${eur(y.carry_out)}` : eur(y.carry_out)}</div>
            <div><span className="text-slate-500 block">Steuerpfl. nach {eur(y.allowance, 0)} Freibetrag</span>{eur(y.taxable)}</div>
            <div><span className="text-slate-500 block">Steuer fällig / bisher gezahlt</span>{eur(y.tax_due)} / {eur(y.tax_paid)}</div>
          </div>
        </div>
      ))}
      <p className="text-[11px] text-slate-500">Schätzung: {d.rate_percent.toFixed(3).replace('.', ',')} % auf realisierte Kursgewinne (FIFO), ohne Dividenden, Aktien-/Sonstige-Verlusttöpfe und Kirchensteuer. Verluste bei einem Broker werden von ihm nur intern verrechnet – broker-übergreifend holst du sie über die Steuererklärung (Verlustbescheinigung) zurück.</p>
    </div>
  );
}
