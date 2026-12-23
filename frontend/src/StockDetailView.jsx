import { GrowFill } from './anim';
import React, { useState, useEffect } from 'react';
import {
  TrendingUp, Target, Award, ShieldCheck, Calendar, ArrowLeft,
  Loader2, RefreshCw
} from 'lucide-react';
import { StockProChart } from './StockProChart';
import { TargetChips, TargetLadder } from './Targets';
import { TaxTrackerWidget } from './TaxTracker';
import { AddToWatchlist } from './Watchlists';
import { CompanyLogo } from './CompanyLogo';
import { useLiveRefresh } from './live';
import { eur, num, signedEur, pct, tone, compactEur, formatEarningsInfo } from './utils';

const PERIODS = [['1d', '1T'], ['5d', '5T'], ['1mo', '1M'], ['6mo', '6M'], ['1y', '1J'], ['5y', '5J']];

export function StockDetailView({ stock, onClose, refreshSec = 0 }) {
  const [period, setPeriod] = useState('6mo');
  const [modalTab, setModalTab] = useState('overview');
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [topOnly, setTopOnly] = useState(false);
  const key = stock?.symbol || stock?.isin;

  // Browser / Android Back Button Integration
  useEffect(() => {
    window.history.pushState({ stockView: true }, '');
    const handlePopState = () => {
      onClose();
    };
    window.addEventListener('popstate', handlePopState);
    return () => {
      window.removeEventListener('popstate', handlePopState);
    };
  }, [onClose]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(false);
    fetch(`/api/stock-analysis/${encodeURIComponent(key)}?period=${period}`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => {
        if (alive) {
          setData(d);
          setLoading(false);
        }
      })
      .catch(() => {
        if (alive) {
          setError(true);
          setLoading(false);
        }
      });
    return () => { alive = false; };
  }, [key, period]);

  // Live silent refresh
  useLiveRefresh(refreshSec, async () => {
    try {
      const d = await fetch(`/api/stock-analysis/${encodeURIComponent(key)}?period=${period}`)
        .then((r) => (r.ok ? r.json() : Promise.reject()));
      setData(d);
    } catch {
      // ignore live refresh background error
    }
  });

  const own = stock?.total_value != null ? stock : null;
  const rec = { strong_buy: 'Starker Kauf', buy: 'Kaufen', hold: 'Halten', sell: 'Verkaufen', strong_sell: 'Starker Verkauf' };
  const facts = data && [
    ['KGV', data.pe_ratio ?? '–'],
    ['Marktkapitalisierung', data.market_cap ? compactEur(data.market_cap) : '–'],
    ['Dividendenrendite', data.dividend_yield ? `${num(data.dividend_yield)} %` : '–'],
    ['Branche', data.sector || '–'],
    ['Nächste Quartalszahlen', data.earnings_date ? (formatEarningsInfo(data.earnings_date)?.fullText || data.earnings_date) : '–'],
    ['Analysten', rec[data.recommendation] || data.analysts?.ratings_summary?.label || '–'],
    ['Kursziel', data.target_price ? `${eur(data.target_price)} (${pct(data.target_upside, 1)})` : '–'],
  ];

  const analysts = data?.analysts;
  const topAnalystsList = (analysts?.top_analysts || []).filter((a) => !topOnly || a.grade_type !== 'HOLD');

  return (
    <div className="space-y-6 animate-fadeIn pb-12">
      {/* Top Navigation & Breadcrumb Bar */}
      <div className="flex items-center justify-between gap-4">
        <button
          onClick={onClose}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-900 border border-slate-700/80 hover:bg-slate-800 text-slate-200 hover:text-white font-medium text-sm transition shadow-sm group"
        >
          <ArrowLeft size={16} className="text-slate-400 group-hover:text-white group-hover:-translate-x-0.5 transition-transform" />
          <span>Zurück</span>
        </button>

        <div className="flex items-center gap-2 text-xs text-slate-400">
          <span className="hidden sm:inline">DepotLive</span>
          <span className="hidden sm:inline text-slate-600">/</span>
          <span className="text-slate-300 font-medium">{data?.name || stock?.name || key}</span>
          <span className="font-mono text-sky-400 font-semibold">({data?.symbol || stock?.symbol || key})</span>
        </div>
      </div>

      {/* Main Hero Header Card */}
      <div className="p-5 sm:p-7 rounded-2xl bg-slate-900/90 border border-slate-800 shadow-xl backdrop-blur-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-5">
          {/* Company Identity */}
          <div className="flex items-start gap-4">
            <CompanyLogo
              symbol={data?.symbol || stock?.symbol || key}
              isin={data?.isin || stock?.isin}
              name={data?.name || stock?.name}
              size={56}
              className="rounded-2xl shadow-md border-slate-700/80"
            />
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                  {data?.name || stock?.name || key}
                </h1>
                <AddToWatchlist symbol={data?.symbol || key} name={data?.name || stock?.name} />
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-2 text-xs text-slate-400">
                <span className="font-mono font-bold px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/20">
                  {data?.symbol || key}
                </span>
                {stock?.isin && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                    {stock.isin}
                  </span>
                )}
                {data?.sector && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                    {data.sector}
                  </span>
                )}
                {data?.country && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                    {data.country}
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Live Price & Change */}
          {data && (
            <div className="sm:text-right flex sm:flex-col justify-between items-baseline sm:items-end border-t sm:border-t-0 pt-3 sm:pt-0 border-slate-800">
              <div className="text-3xl sm:text-4xl font-extrabold tabular-nums text-white">
                {eur(data.price)}
              </div>
              <div className="flex items-center gap-2 mt-1">
                <span className={`text-sm font-bold tabular-nums px-2.5 py-0.5 rounded-lg ${
                  (data.day_change_percent || 0) >= 0
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                }`}>
                  {pct(data.day_change_percent)} heute
                </span>
                {data.price_orig && data.original_currency && data.original_currency !== 'EUR' && (
                  <span className="text-xs text-slate-400 tabular-nums">
                    ({data.price_orig.toFixed(2)} {data.original_currency})
                  </span>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Owned Position Banner */}
        {own && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-5 pt-5 border-t border-slate-800">
            {[['Bestand', `${num(own.shares, own.shares % 1 ? 3 : 0)} Stk.`], ['Einstand Ø', eur(own.buy_price)], ['Gesamtwert', eur(own.total_value)],
              ['Gewinn / Verlust', <span className={tone(own.profit_loss_amount)}>{signedEur(own.profit_loss_amount)} ({pct(own.profit_loss_percent)})</span>]].map(([l, v]) => (
              <div key={l} className="rounded-xl bg-slate-800/60 border border-slate-700/50 p-3.5">
                <div className="text-xs text-slate-400">{l}</div>
                <div className="text-sm font-bold mt-1 text-slate-100">{v}</div>
              </div>
            ))}
          </div>
        )}

        {/* Upcoming Earnings Callout */}
        {data?.earnings_date && (() => {
          const info = formatEarningsInfo(data.earnings_date);
          if (!info) return null;
          return (
            <div className={`flex items-center justify-between gap-3 p-3.5 rounded-xl border mt-4 text-xs ${
              info.urgent || info.isToday || info.isTomorrow
                ? 'bg-amber-500/10 border-amber-500/30 text-amber-200'
                : 'bg-slate-800/50 border-slate-700/60 text-slate-300'
            }`}>
              <div className="flex items-center gap-2.5">
                <Calendar size={16} className={info.urgent || info.isToday || info.isTomorrow ? 'text-amber-400 shrink-0' : 'text-sky-400 shrink-0'} />
                <span>
                  <strong className="text-slate-100">Nächste Quartalszahlen:</strong> {info.fullText}
                </span>
              </div>
              {(info.urgent || info.isToday || info.isTomorrow) && (
                <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 shrink-0">
                  Volatilität beachten
                </span>
              )}
            </div>
          );
        })()}

        {/* Upcoming Dividend Callout */}
        {(own?.next_ex_date || own?.next_pay_date || data?.next_ex_date) && (() => {
          const exDate = own?.next_ex_date || data?.next_ex_date;
          const payDate = own?.next_pay_date;
          const daysEx = own?.days_until_ex;
          const daysPay = own?.days_until_pay;
          const payout = own?.dividend_payout;
          return (
            <div className="flex items-center justify-between gap-3 p-3.5 rounded-xl border mt-4 text-xs bg-emerald-500/10 border-emerald-500/30 text-emerald-200">
              <div className="flex items-center gap-2.5">
                <span>
                  <strong className="text-slate-100">Nächste Dividende:</strong> {exDate ? `Ex-Tag ${exDate}${daysEx != null && daysEx >= 0 ? ` (in ${daysEx} Tagen)` : ''}` : ''}
                  {payDate ? ` · Zahltag ${payDate}${daysPay != null && daysPay >= 0 ? ` (in ${daysPay} Tagen)` : ''}` : ''}
                  {payout ? ` · ca. ${eur(payout)} für Ihren Bestand` : ''}
                </span>
              </div>
            </div>
          );
        })()}
      </div>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3">
        <button
          onClick={() => setModalTab('overview')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
            modalTab === 'overview'
              ? 'bg-sky-500/20 text-sky-200 border border-sky-500/30 shadow-sm'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
          }`}
        >
          <TrendingUp size={14} />
          Übersicht & Chart
        </button>
        <button
          onClick={() => setModalTab('swing')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
            modalTab === 'swing'
              ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/30 shadow-sm'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
          }`}
        >
          <Target size={14} className="text-emerald-400" />
          Swing-Trade & Kaufspanne
          {data?.swing_setup && (
            <span className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
              data.swing_setup.status === 'IN_BUY_ZONE' ? 'bg-emerald-500/25 text-emerald-300' :
              data.swing_setup.status === 'NEAR_BUY_ZONE' ? 'bg-sky-500/25 text-sky-300' :
              'bg-slate-800 text-slate-300'
            }`}>
              {data.swing_setup.targets?.[0]?.probability != null ? `Ziel 1: ${Math.round(data.swing_setup.targets[0].probability / 10)} von 10` : data.swing_setup.status === 'IN_BUY_ZONE' ? 'Kaufzone' : `${num(data.swing_setup.crv, 2)}:1 CRV`}
            </span>
          )}
        </button>
        <button
          onClick={() => setModalTab('analysts')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
            modalTab === 'analysts'
              ? 'bg-amber-500/20 text-amber-200 border border-amber-500/30 shadow-sm'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
          }`}
        >
          <Award size={14} className="text-amber-400" />
          Analysten-Einschätzungen
          {analysts?.consensus?.upside_percent != null && (
            <span className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${analysts.consensus.upside_percent >= 0 ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'}`}>
              {analysts.consensus.upside_percent >= 0 ? '+' : ''}{num(analysts.consensus.upside_percent, 1)}%
            </span>
          )}
        </button>
        {own && (
          <button
            onClick={() => setModalTab('tax')}
            className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
              modalTab === 'tax'
                ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/30 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
            }`}
          >
            <ShieldCheck size={14} className="text-emerald-400" />
            Steuer-Simulator
          </button>
        )}
      </div>

      {/* State views */}
      {error && (
        <div className="py-20 text-center rounded-2xl bg-slate-900 border border-slate-800">
          <div className="text-rose-400 font-semibold mb-2">Keine Daten gefunden</div>
          <p className="text-xs text-slate-500">{String(key).toUpperCase().endsWith('.DEMO') ? 'Diese Firma ist erfunden (Beispieldepot). Für sie gibt es keinen Chart und keine Analyse.' : <>Bitte Symbol ({key}) oder ISIN überprüfen.</>}</p>
        </div>
      )}

      {loading && !data && (
        <div className="py-24 flex flex-col items-center justify-center rounded-2xl bg-slate-900/40 border border-slate-800">
          <Loader2 className="animate-spin text-sky-400 mb-3" size={28} />
          <span className="text-xs text-slate-400">Analysedaten und Charts werden geladen...</span>
        </div>
      )}

      {/* Tab: Overview & Chart */}
      {data && modalTab === 'overview' && (
        <div className="space-y-6">
          <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-4 sm:p-6 shadow-xl">
            <StockProChart
              data={data}
              stock={stock}
              period={period}
              onPeriodChange={setPeriod}
            />

            {data.range_52_pct != null && data.fifty_two_week_low && (
              <div className="mt-6 p-4 rounded-xl bg-slate-950/60 border border-slate-800">
                <div className="flex justify-between text-xs text-slate-400 mb-2">
                  <span>52W Tief: <strong className="text-slate-200">{eur(data.fifty_two_week_low)}</strong></span>
                  <span className="text-sky-300 font-semibold">{data.range_52_pct} %</span>
                  <span>52W Hoch: <strong className="text-slate-200">{eur(data.fifty_two_week_high)}</strong></span>
                </div>
                <div className="relative h-2.5 rounded-full bg-slate-800">
                  <div
                    className="absolute -top-1 w-4 h-4 rounded-full bg-sky-400 border-2 border-slate-900 shadow"
                    style={{ left: `calc(${Math.min(100, Math.max(0, data.range_52_pct))}% - 8px)` }}
                  />
                </div>
              </div>
            )}

            {data.swing_setup?.targets && (
              <div className="mt-5">
                <div className="text-xs text-slate-400 mb-2 flex items-center justify-between">
                  <span className="font-semibold text-slate-200">Kursziele – wie oft erreicht?</span>
                  <span className="text-[11px] text-sky-400 cursor-pointer hover:underline" onClick={() => setModalTab('swing')}>
                    Alle Details im Tab „Swing-Trade“ →
                  </span>
                </div>
                <TargetChips setup={data.swing_setup} withAnalyst />
              </div>
            )}
          </div>

          {/* Fundamentals Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {facts.map(([l, v]) => (
              <div key={l} className="rounded-xl bg-slate-900/80 border border-slate-800 p-4 shadow-sm">
                <div className="text-xs text-slate-500">{l}</div>
                <div className="text-sm sm:text-base font-semibold text-slate-100 mt-1">{v}</div>
              </div>
            ))}
          </div>

          {data.description && (
            <div className="bg-slate-900/60 border border-slate-800 p-5 rounded-2xl">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">Unternehmensprofil</h3>
              <p className="text-xs text-slate-300 leading-relaxed">{data.description}</p>
            </div>
          )}
        </div>
      )}

      {/* Tab: Analysts */}
      {data && modalTab === 'analysts' && (
        <div className="space-y-6">
          {analysts && analysts.has_analysts ? (
            <>
              {/* 3 Metric Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-5 shadow-sm">
                  <div className="text-xs text-slate-400 mb-1">Analysten-Konsens</div>
                  <div className="text-xl font-bold text-sky-300">
                    {analysts.ratings_summary?.label || rec[data.recommendation] || 'Konsens'}
                  </div>
                  <div className="text-xs text-slate-400 mt-2">
                    Score: <strong className="text-slate-200">{analysts.ratings_summary?.score ?? '–'}</strong> / 5.0 ({analysts.ratings_summary?.total || 0} Analysten)
                  </div>
                </div>

                <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-5 shadow-sm">
                  <div className="text-xs text-slate-400 mb-1">Ø Kurspotenzial</div>
                  <div className={`text-xl font-bold tabular-nums ${(analysts.consensus?.upside_percent ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {(analysts.consensus?.upside_percent ?? 0) >= 0 ? '+' : ''}{num(analysts.consensus?.upside_percent, 1)} %
                  </div>
                  <div className="text-xs text-slate-400 mt-2">
                    Ziel: <strong className="text-slate-200">{eur(analysts.consensus?.mean_target)}</strong> (Aktuell: {eur(data.price)})
                  </div>
                </div>

                <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-5 shadow-sm">
                  <div className="text-xs text-slate-400 mb-1">Höchstes Kursziel</div>
                  <div className="text-xl font-bold text-emerald-400 tabular-nums">
                    {eur(analysts.consensus?.high_target)}
                  </div>
                  <div className="text-xs text-slate-400 mt-2">
                    Maximales Upside: <strong className="text-emerald-400">+{num(analysts.consensus?.high_upside_percent, 1)} %</strong>
                  </div>
                </div>
              </div>

              {/* Price Target Range Visual Bar */}
              {analysts.consensus && analysts.consensus.low_target && analysts.consensus.high_target && (
                <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-5 shadow-sm">
                  <div className="text-xs font-semibold text-slate-300 mb-3 flex items-center gap-2">
                    <Target size={15} className="text-sky-400" />
                    Kursziel-Spanne der Analysten (Min / Ø / Max)
                  </div>
                  <div className="flex justify-between text-xs text-slate-400 mb-2">
                    <span>Tief: <strong className="text-slate-200">{eur(analysts.consensus.low_target)}</strong></span>
                    <span className="text-sky-300 font-semibold">Ø Ziel: {eur(analysts.consensus.mean_target)} ({pct(analysts.consensus.upside_percent, 1)})</span>
                    <span>Hoch: <strong className="text-slate-200">{eur(analysts.consensus.high_target)}</strong></span>
                  </div>
                  <div className="relative h-3 rounded-full bg-slate-800 overflow-hidden">
                    <div className="absolute inset-y-0 bg-gradient-to-r from-rose-500/70 via-sky-400 to-emerald-400 w-full" />
                  </div>
                  <div className="flex justify-between items-center text-[11px] text-slate-500 mt-2.5">
                    <span>Aktueller Kurs: <strong className="text-slate-300">{eur(data.price)}</strong></span>
                    <span>Spanne: {eur(analysts.consensus.high_target - analysts.consensus.low_target)}</span>
                  </div>
                </div>
              )}

              {/* Rating Distribution Bar */}
              {analysts.ratings_summary && analysts.ratings_summary.total > 0 && (
                <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-5 shadow-sm">
                  <div className="text-xs font-semibold text-slate-300 mb-3">
                    Stimmenverteilung ({analysts.ratings_summary.total} Analysten)
                  </div>
                  <div className="flex h-3.5 rounded-full overflow-hidden bg-slate-800 mb-3">
                    {analysts.ratings_summary.strong_buy > 0 && <GrowFill delay={0} pct={(analysts.ratings_summary.strong_buy / analysts.ratings_summary.total) * 100} className="bg-emerald-500" title="Starker Kauf" />}
                    {analysts.ratings_summary.buy > 0 && <GrowFill delay={120} pct={(analysts.ratings_summary.buy / analysts.ratings_summary.total) * 100} className="bg-emerald-400/80" title="Kauf" />}
                    {analysts.ratings_summary.hold > 0 && <GrowFill delay={240} pct={(analysts.ratings_summary.hold / analysts.ratings_summary.total) * 100} className="bg-amber-400" title="Halten" />}
                    {analysts.ratings_summary.sell > 0 && <GrowFill delay={360} pct={(analysts.ratings_summary.sell / analysts.ratings_summary.total) * 100} className="bg-rose-400" title="Verkauf" />}
                    {analysts.ratings_summary.strong_sell > 0 && <GrowFill delay={480} pct={(analysts.ratings_summary.strong_sell / analysts.ratings_summary.total) * 100} className="bg-rose-600" title="Starker Verkauf" />}
                  </div>
                  <div className="flex flex-wrap gap-4 text-xs">
                    <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />Kaufen: <strong>{analysts.ratings_summary.strong_buy + analysts.ratings_summary.buy}</strong></span>
                    <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-amber-400" />Halten: <strong>{analysts.ratings_summary.hold}</strong></span>
                    <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-rose-500" />Verkaufen: <strong>{analysts.ratings_summary.sell + analysts.ratings_summary.strong_sell}</strong></span>
                  </div>
                </div>
              )}

              {/* Top Analysts Table */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
                    <Award size={16} className="text-amber-400" />
                    Letzte Analysten-Einstufungen
                  </h4>
                  <button
                    onClick={() => setTopOnly(!topOnly)}
                    className={`text-xs px-3 py-1.5 rounded-xl border transition-colors ${
                      topOnly ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' : 'bg-slate-800 text-slate-400 border-slate-700 hover:text-slate-200'
                    }`}
                  >
                    {topOnly ? 'Nur Kauf/Verkauf' : 'Alle anzeigen'}
                  </button>
                </div>

                <div className="overflow-x-auto rounded-2xl border border-slate-800 shadow-sm bg-slate-900/60">
                  <table className="w-full text-sm">
                    <thead className="text-xs text-slate-500 uppercase tracking-wide bg-slate-950/80">
                      <tr className="text-left border-b border-slate-800">
                        <th className="py-3 px-4 font-medium">Analystenhaus</th>
                        <th className="py-3 px-4 font-medium">Aktion</th>
                        <th className="py-3 px-4 font-medium">Einstufung</th>
                        <th className="py-3 px-4 font-medium text-right">Kursziel</th>
                        <th className="py-3 px-4 font-medium text-right">Potenzial</th>
                        <th className="py-3 px-4 font-medium text-right">Datum</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {topAnalystsList.map((a, i) => (
                        <tr key={i} className="hover:bg-slate-800/40 transition-colors">
                          <td className="py-3.5 px-4">
                            <div className="font-semibold text-slate-200 flex items-center gap-1.5">
                              {a.firm}
                            </div>
                          </td>
                          <td className="py-3.5 px-4">
                            <div className="text-xs text-slate-400">{a.action}</div>
                          </td>
                          <td className="py-3.5 px-4">
                            <span className={`text-xs px-2 py-0.5 rounded-md font-semibold ${
                              a.grade_type === 'BUY' ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/20' :
                              a.grade_type === 'SELL' ? 'bg-rose-500/15 text-rose-300 border border-rose-500/20' :
                              'bg-amber-500/15 text-amber-300 border border-amber-500/20'
                            }`}>
                              {a.grade}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 text-right tabular-nums font-semibold text-slate-200">
                            {a.target_price ? eur(a.target_price) : '–'}
                          </td>
                          <td className="py-3.5 px-4 text-right tabular-nums font-bold">
                            {a.upside_percent != null ? (
                              <span className={a.upside_percent >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                                {a.upside_percent >= 0 ? '+' : ''}{num(a.upside_percent, 1)} %
                              </span>
                            ) : '–'}
                          </td>
                          <td className="py-3.5 px-4 text-right tabular-nums text-xs text-slate-400">
                            {a.date}
                          </td>
                        </tr>
                      ))}
                      {!topAnalystsList.length && (
                        <tr><td colSpan={6} className="py-10 text-center text-slate-500">Keine Analystenbewertungen für diese Filterauswahl.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          ) : (
            <div className="py-20 text-center rounded-2xl bg-slate-900 border border-slate-800 text-slate-400">
              <Target size={36} className="mx-auto mb-3 text-slate-600" />
              <p className="font-semibold text-slate-200">Keine Analysten-Einstufungen verfügbar</p>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Für dieses Wertpapier (z. B. Index-ETFs oder Fonds) liegen keine individuellen Analysten-Kursziele vor.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Tab: Swing-Trade */}
      {data && modalTab === 'swing' && (
        <div>
          {data.swing_setup ? (
            <div className="space-y-6">
              {/* Status & Action Banner */}
              <div className={`p-5 rounded-2xl border ${
                data.swing_setup.status === 'IN_BUY_ZONE'
                  ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-200'
                  : data.swing_setup.status === 'NEAR_BUY_ZONE'
                  ? 'bg-sky-500/15 border-sky-500/30 text-sky-200'
                  : data.swing_setup.status === 'WAIT_FOR_DIP'
                  ? 'bg-amber-500/15 border-amber-500/30 text-amber-200'
                  : 'bg-purple-500/15 border-purple-500/30 text-purple-200'
              }`}>
                <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`text-xs px-3 py-1 rounded-full font-bold ${
                      data.swing_setup.status === 'IN_BUY_ZONE'
                        ? 'bg-emerald-500/25 text-emerald-300 border border-emerald-500/40'
                        : data.swing_setup.status === 'NEAR_BUY_ZONE'
                        ? 'bg-sky-500/25 text-sky-300 border border-sky-500/40'
                        : data.swing_setup.status === 'WAIT_FOR_DIP'
                        ? 'bg-amber-500/25 text-amber-300 border border-amber-500/40'
                        : 'bg-purple-500/25 text-purple-300 border border-purple-500/40'
                    }`}>
                      {data.swing_setup.status_label}
                    </span>
                    {data.swing_setup.win_probability_percent != null && (
                      <span className="text-xs px-3 py-1 rounded-full font-bold bg-sky-500/20 text-sky-300 border border-sky-500/35">
                        Ziel 1: {Math.round(data.swing_setup.win_probability_percent / 10)} von 10 · Stop: {Math.round((data.swing_setup.stop_info?.probability ?? 0) / 10)} von 10
                      </span>
                    )}
                    <span className={`text-xs px-3 py-1 rounded-full font-bold border ${data.swing_setup.has_edge ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35' : 'bg-slate-800 text-slate-300 border-slate-700'}`}>
                      {data.swing_setup.has_edge ? 'Vorteil ggü. Halten' : 'Kein Vorteil ggü. Halten'}
                    </span>
                    <span className="text-xs text-slate-300 font-medium">
                      Setup: {data.swing_setup.setup_type}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    {data.swing_setup.plan_b?.safety_rating && (
                      <span className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                        {data.swing_setup.plan_b.safety_rating}
                      </span>
                    )}
                    <span className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-slate-900/80 border border-slate-700/80 text-slate-200">
                      CRV: <strong>{data.swing_setup.crv} : 1</strong>
                    </span>
                  </div>
                </div>
                <p className="text-xs sm:text-sm leading-relaxed text-slate-200 font-medium">
                  {data.swing_setup.action_hint}
                </p>
              </div>

              {/* Visual Channel & Range Bar */}
              <div className="p-5 rounded-2xl bg-slate-900/90 border border-slate-800 shadow-sm">
                <div className="flex justify-between items-center text-xs text-slate-400 mb-2.5">
                  <span className="flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full bg-rose-500 inline-block" />
                    Stopp: <strong className="text-rose-400 font-mono">{eur(data.swing_setup.stop_loss)}</strong>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 inline-block" />
                    Kaufspanne: <strong className="text-emerald-300 font-mono">{eur(data.swing_setup.buy_range_min)} – {eur(data.swing_setup.buy_range_max)}</strong>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full bg-sky-400 inline-block" />
                    Ziel 1: <strong className="text-sky-300 font-mono">{eur(data.swing_setup.target_1)}</strong>
                  </span>
                </div>

                <div className="relative h-4 rounded-full bg-slate-800/80 p-0.5 overflow-hidden flex">
                  <div className="h-full bg-rose-500/30 rounded-l-full" style={{ width: '18%' }} />
                  <div className="h-full bg-emerald-500/50 border-x border-emerald-400/40" style={{ width: '26%' }} />
                  <div className="h-full bg-slate-700/40" style={{ width: '30%' }} />
                  <div className="h-full bg-sky-500/40 rounded-r-full" style={{ width: '26%' }} />
                </div>

                <div className="flex justify-between items-center text-[11px] text-slate-500 mt-2.5">
                  <span>Unterstützung S1: {eur(data.swing_setup.support)}</span>
                  <span className="text-slate-400">Position im Handelskanal: <strong className="text-slate-200">{data.swing_setup.channel_position_percent}%</strong></span>
                  <span>Widerstand R1: {eur(data.swing_setup.resistance)}</span>
                </div>
              </div>

              <TargetLadder setup={data.swing_setup} />

              {/* 4 Grid Metrics */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-4 rounded-xl bg-slate-900/90 border border-emerald-500/30 shadow-sm">
                  <div className="text-xs text-emerald-400 font-medium">Empfohlene Kaufspanne</div>
                  <div className="text-base font-bold text-slate-100 tabular-nums mt-1">
                    {eur(data.swing_setup.buy_range_min)} – {eur(data.swing_setup.buy_range_max)}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Optimales Einstiegsfenster
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900/90 border border-rose-500/25 shadow-sm">
                  <div className="text-xs text-rose-400 font-medium">Stop-Loss (Absicherung)</div>
                  <div className="text-base font-bold text-rose-300 tabular-nums mt-1">
                    {eur(data.swing_setup.stop_loss)}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    -{num(data.swing_setup.stop_loss_percent, 1)} % Verlustrisiko
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900/90 border border-slate-700/60 shadow-sm">
                  <div className="text-xs text-amber-400 font-medium">Chance-Risiko (CRV)</div>
                  <div className="text-base font-bold text-amber-300 tabular-nums mt-1">
                    {num(data.swing_setup.crv, 2)} : 1
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    {data.swing_setup.crv >= 2 ? 'Gut (Chance ≥ 2× Risiko)' : data.swing_setup.crv >= 1 ? 'Ausgewogen' : 'Ungünstig'}
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-900/90 border border-slate-700/60 shadow-sm">
                  <div className="text-xs text-slate-400 font-medium">14-Tage RSI Momentum</div>
                  <div className="text-base font-bold text-slate-200 tabular-nums mt-1">
                    {data.swing_setup.rsi}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    {data.swing_setup.rsi < 36 ? 'Überverkauft (Rebound)' : data.swing_setup.rsi > 68 ? 'Überkauft' : 'Neutral'}
                  </div>
                </div>
              </div>

              {/* Strategie-Vergleich: Plan A vs. Plan B */}
              {(data.swing_setup.plan_a || data.swing_setup.plan_b) && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-sm font-bold text-slate-200 flex items-center gap-2">
                      <span>Strategie-Vergleich: Plan A vs. Plan B</span>
                    </h4>
                    <span className="text-[11px] text-slate-400">
                      Wahrscheinlichkeiten aus Modell, im Backtest geprüft
                    </span>
                  </div>

                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    {/* Plan A Card */}
                    <div className="p-5 rounded-2xl bg-slate-900/90 border border-emerald-500/35 flex flex-col justify-between shadow-sm">
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                          <span className="text-emerald-400 font-bold text-sm flex items-center gap-1.5">
                            {data.swing_setup.plan_a?.title || 'Plan A: Schneller Swing-Trade'}
                          </span>
                          <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                            Ziel zuerst: {data.swing_setup.plan_a?.win_probability_percent ?? data.swing_setup.win_probability_percent} %
                          </span>
                        </div>

                        <p className="text-xs text-slate-300 leading-relaxed mb-4">
                          {data.swing_setup.plan_a?.summary}
                        </p>

                        <div className="grid grid-cols-2 gap-2 text-xs mb-4">
                          <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                            <div className="text-[10px] text-slate-500">Zeithorizont</div>
                            <div className="font-semibold text-slate-200 mt-0.5">
                              {data.swing_setup.plan_a?.time_horizon || '1 bis 4 Wochen'}
                            </div>
                          </div>
                          <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                            <div className="text-[10px] text-slate-500">Erwartung vs. Halten</div>
                            <div className={`font-semibold mt-0.5 tabular-nums ${data.swing_setup.plan_a?.edge_vs_hold_percent > 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                              {num(data.swing_setup.plan_a?.expected_return_percent, 2)} % vs. {num(data.swing_setup.plan_a?.hold_return_percent, 2)} %
                            </div>
                          </div>
                          <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                            <div className="text-[10px] text-slate-500">Gewinnziel (T1)</div>
                            <div className="font-semibold text-sky-300 mt-0.5 tabular-nums">
                              {eur(data.swing_setup.target_1)} (+{num(data.swing_setup.target_1_percent, 1)}%)
                            </div>
                          </div>
                          <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                            <div className="text-[10px] text-slate-500">Stop-Loss</div>
                            <div className="font-semibold text-rose-300 mt-0.5 tabular-nums">
                              {eur(data.swing_setup.stop_loss)} (-{num(data.swing_setup.stop_loss_percent, 1)}%)
                            </div>
                          </div>
                        </div>
                      </div>

                      <div className="text-[11px] text-slate-400 bg-emerald-950/20 p-3 rounded-xl border border-emerald-800/30">
                        <strong>Backtest dieses Signaltyps:</strong>{' '}
                        {data.swing_setup.backtest
                          ? `${data.swing_setup.backtest.hit_rate_pct} % Ziel zuerst, Ø ${num(data.swing_setup.backtest.avg_return_pct, 2)} % pro Trade vs. ${num(data.swing_setup.backtest.hold_return_pct, 2)} % Halten (n=${data.swing_setup.backtest.n}).`
                          : 'berechnet im Simulator.'}{' '}
                        Positionsgröße diszipliniert wählen.
                      </div>
                    </div>

                    {/* Plan B Card */}
                    {data.swing_setup.plan_b && (
                      <div className="p-5 rounded-2xl bg-slate-900/90 border border-amber-500/35 flex flex-col justify-between shadow-sm">
                        <div>
                          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                            <span className="text-amber-300 font-bold text-sm flex items-center gap-1.5">
                              {data.swing_setup.plan_b.title}
                            </span>
                            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full border bg-slate-800 text-slate-300 border-slate-700">
                              {data.swing_setup.plan_b.safety_rating}
                            </span>
                          </div>

                          <p className="text-xs text-slate-300 leading-relaxed mb-4">
                            {data.swing_setup.plan_b.action}
                          </p>

                          <div className="grid grid-cols-2 gap-2 text-xs mb-4">
                            <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                              <div className="text-[10px] text-slate-500">Stop-Loss</div>
                              <div className="font-semibold text-rose-300 mt-0.5 tabular-nums">{eur(data.swing_setup.stop_loss)} (-{num(data.swing_setup.stop_loss_percent, 1)} %)</div>
                            </div>
                            <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                              <div className="text-[10px] text-slate-500">Schwankung p. a.</div>
                              <div className="font-semibold text-slate-200 mt-0.5 tabular-nums">{num(data.swing_setup.volatility_annual_percent, 1)} %</div>
                            </div>
                          </div>
                        </div>

                        <div className="text-[11px] text-slate-400 bg-amber-950/20 p-3 rounded-xl border border-amber-800/30">
                          {data.swing_setup.plan_b.fundamental_thesis}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Short-Szenario & Put-Absicherung */}
              {data.swing_setup.short_setup && (
                <div className="p-5 rounded-2xl bg-slate-900/90 border border-rose-500/30 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
                    <span className="text-rose-400 font-bold text-sm flex items-center gap-1.5">
                      {data.swing_setup.short_setup.title}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${
                        data.swing_setup.short_setup.verdict === 'ATTRACTIVE'
                          ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35'
                          : data.swing_setup.short_setup.verdict === 'AVOID'
                          ? 'bg-rose-500/20 text-rose-300 border-rose-500/35'
                          : 'bg-amber-500/20 text-amber-300 border-amber-500/35'
                      }`}>
                        {data.swing_setup.short_setup.verdict_label}
                      </span>
                      <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300">
                        Short-CRV: {data.swing_setup.short_setup.crv} : 1
                      </span>
                    </div>
                  </div>

                  <p className="text-xs text-slate-300 leading-relaxed mb-4">
                    {data.swing_setup.short_setup.action}
                  </p>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs mb-3">
                    <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                      <div className="text-[10px] text-slate-500">Short-Ziel 1</div>
                      <div className="font-semibold text-rose-300 mt-0.5 tabular-nums">
                        +{num(data.swing_setup.short_setup.profit_1_percent, 1)} % Gewinn
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        ({eur(data.swing_setup.short_setup.target_1)})
                      </div>
                    </div>

                    <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                      <div className="text-[10px] text-slate-500">Short-Ziel 2</div>
                      <div className="font-semibold text-rose-400 mt-0.5 tabular-nums">
                        +{num(data.swing_setup.short_setup.profit_2_percent, 1)} % Gewinn
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        ({eur(data.swing_setup.short_setup.target_2)})
                      </div>
                    </div>

                    <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                      <div className="text-[10px] text-slate-500">Short Stop-Loss</div>
                      <div className="font-semibold text-amber-300 mt-0.5 tabular-nums">
                        -{num(data.swing_setup.short_setup.stop_loss_percent, 1)} % Risiko
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        ({eur(data.swing_setup.short_setup.stop_loss)})
                      </div>
                    </div>

                    <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                      <div className="text-[10px] text-slate-500">Trefferquote</div>
                      <div className="font-semibold text-slate-200 mt-0.5 tabular-nums">
                        {data.swing_setup.short_setup.win_probability_percent} %
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        {data.swing_setup.rsi > 65 ? 'Überkauft' : 'Neutral'}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="py-20 text-center rounded-2xl bg-slate-900 border border-slate-800 text-slate-400">
              <Target size={36} className="mx-auto mb-3 text-slate-600" />
              <p className="font-semibold text-slate-200">Keine Swing-Trade-Daten verfügbar</p>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Für dieses Instrument liegen nicht ausreichend historische Kursdaten für die Kanal- und Indikatorberechnung vor.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Tab: Tax Simulator */}
      {data && modalTab === 'tax' && own && (
        <div className="rounded-2xl bg-slate-900/90 border border-slate-800 p-6 shadow-xl">
          <TaxTrackerWidget positions={[own]} />
        </div>
      )}
    </div>
  );
}
