import React, { useState, useMemo } from 'react';
import { GrowFill, useGrow, EASE } from './anim';
import { currencySign, date, percent, t, term, tx } from './i18n';
import { money, num } from './utils';
import {
  PieChart, Globe, ShieldCheck, AlertTriangle, Calendar, Wallet,
  ArrowUpRight, ArrowDownRight, ChevronRight, Info, Sparkles, RefreshCw
} from 'lucide-react';

const SECTOR_COLORS = [
  '#10b981', // emerald
  '#06b6d4', // cyan
  '#6366f1', // indigo
  '#f59e0b', // amber
  '#ec4899', // pink
  '#8b5cf6', // purple
  '#3b82f6', // blue
  '#14b8a6', // teal
  '#f97316', // orange
  '#64748b'  // slate
];

export default function StructureAndDividends({
  portfolio,
  tradeHistory,
  portfolioAnalysis,
  totalReturnPct, // null while the history is still loading
  onRefresh,
  loading = false,
  openStockAnalysis,
  showDividends = true, // the Sim-Depot books no dividends
}) {
  const [donutOn, donutRef] = useGrow();
  const [selectedSectorIndex, setSelectedSectorIndex] = useState(null);
  const [selectedMonth, setSelectedMonth] = useState(null);
  const [dividendSort, setDividendSort] = useState('payout'); // 'payout', 'yield', 'name'

  const currency = portfolio?.summary?.currency; // nothing for euro
  const formatCurrency = (val) => money(val || 0, currency);
  const formatPercent = (val) => (val == null ? '–' : `${val > 0 ? '+' : ''}${percent(val || 0)}`);

  // Performance calculations
  const totalValue = portfolio?.summary?.total_value || 0;
  const totalCost = portfolio?.summary?.total_cost || 0;
  const unrealizedProfit = portfolio?.summary?.total_profit_loss || 0;
  const unrealizedProfitPct = portfolio?.summary?.total_profit_loss_percent || 0;
  const realizedProfit = tradeHistory?.summary?.total_realized_profit ?? (portfolio?.summary?.total_realized_profit || 0);
  const closedCount = tradeHistory?.summary?.closed_trades_count || 0;
  const winRate = tradeHistory?.summary?.win_rate || 0;

  const allTimeProfit = useMemo(() => {
    if (portfolio?.summary?.all_time_profit !== undefined) {
      return portfolio.summary.all_time_profit;
    }
    return unrealizedProfit + realizedProfit;
  }, [portfolio, unrealizedProfit, realizedProfit]);

  const allTimeProfitPct = totalReturnPct;

  // Dividends data with robust fallback
  const dividends = portfolioAnalysis?.dividends || {};
  const annualDividends = dividends.total_annual ?? (portfolioAnalysis?.estimated_annual_dividends || 0);
  const monthlyAverage = dividends.monthly_average ?? (annualDividends / 12);
  const divYieldPortfolio = dividends.yield_portfolio ?? (totalValue > 0 ? (annualDividends / totalValue) * 100 : 0);
  const divYieldCost = dividends.yield_cost ?? (totalCost > 0 ? (annualDividends / totalCost) * 100 : 0);
  const upcomingDividends = portfolio?.summary?.upcoming_dividends || dividends?.upcoming_dividends || [];

  // Sectors data
  const sectors = portfolioAnalysis?.sectors || [];
  const countries = portfolioAnalysis?.countries || [];
  const regions = portfolioAnalysis?.regions || [];
  const diversification = portfolioAnalysis?.diversification || {};

  // 12-month calendar
  const monthlyCalendar = useMemo(() => {
    if (dividends.monthly_calendar && dividends.monthly_calendar.length === 12) {
      return dividends.monthly_calendar;
    }
    // Fallback: distribute evenly or mock 12 empty months
    return Array.from({ length: 12 }, (_, i) => ({
      month: i + 1,
      amount: 0,
      stocks: []
    }));
  }, [dividends.monthly_calendar]);

  const maxMonthlyPayout = useMemo(() => {
    const maxVal = Math.max(...monthlyCalendar.map((m) => m.amount || 0), 1);
    return maxVal;
  }, [monthlyCalendar]);

  // Dividend stocks list with sorting
  const dividendStocks = useMemo(() => {
    const stocks = [...(dividends.stocks || [])];
    if (dividendSort === 'payout') {
      stocks.sort((a, b) => (b.annual_payout || 0) - (a.annual_payout || 0));
    } else if (dividendSort === 'yield') {
      stocks.sort((a, b) => (b.dividend_yield || 0) - (a.dividend_yield || 0));
    } else if (dividendSort === 'name') {
      stocks.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
    }
    return stocks;
  }, [dividends.stocks, dividendSort]);

  // Interactive SVG Donut calculations
  const donutSlices = useMemo(() => {
    if (!sectors.length || totalValue <= 0) return [];

    let accumulatedAngle = 0;
    const radius = 80;
    const circumference = 2 * Math.PI * radius;

    return sectors.map((sec, idx) => {
      const pct = (sec.value / totalValue);
      const strokeDash = pct * circumference;
      const strokeDashoffset = -accumulatedAngle * circumference;
      accumulatedAngle += pct;

      return {
        ...sec,
        color: SECTOR_COLORS[idx % SECTOR_COLORS.length],
        strokeDasharray: `${strokeDash} ${circumference}`,
        strokeDashoffset,
        percentNum: sec.percent || (pct * 100)
      };
    });
  }, [sectors, totalValue]);

  const rating = diversification.rating;
  const atRisk = rating === 'Erhöhtes Klumpenrisiko'; // i18n-ok: identifier
  // the server's sentences come with their keys (advice); older answers only have the German text
  const advice = (diversification.recommendations || []).map((r, i) => (diversification.advice?.[i] ? tx(diversification.advice[i]) : r));
  const activeSector = selectedSectorIndex !== null ? sectors[selectedSectorIndex] : null;

  return (
    <div className="space-y-6">
      {/* 1. HERO CARD: ALL-TIME PERFORMANCE & CAPITAL BASE */}
      <div className="rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900/95 to-slate-950 border border-slate-800/80 p-6 md:p-8 shadow-2xl relative overflow-hidden">
        {/* Glowing background accents */}
        <div className="absolute top-0 right-0 w-96 h-96 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="absolute bottom-0 left-1/3 w-80 h-80 bg-teal-500/5 rounded-full blur-3xl pointer-events-none" />

        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center justify-between gap-6 pb-6 border-b border-slate-800/80">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400 bg-emerald-500/10 px-2.5 py-0.5 rounded-full border border-emerald-500/20 flex items-center gap-1.5">
                <Sparkles className="w-3 h-3" />
                {t('structure.overall')}
              </span>
              <span className="text-xs text-slate-400 hidden sm:inline">{t('structure.all_synced')}</span>
            </div>

            <div className="text-slate-400 text-xs font-semibold uppercase tracking-wider mb-1">
              {t('structure.all_time')}
            </div>

            <div className="flex flex-wrap items-baseline gap-3">
              <div className={`text-3xl md:text-5xl font-black tracking-tight ${
                allTimeProfit >= 0 ? 'text-emerald-400' : 'text-rose-400'
              }`}>
                {formatCurrency(allTimeProfit)}
              </div>
              <div className={`flex items-center gap-1 px-3 py-1 rounded-xl text-sm font-bold ${
                allTimeProfit >= 0
                  ? 'bg-emerald-500/10 text-emerald-300 border border-emerald-500/20'
                  : 'bg-rose-500/10 text-rose-300 border border-rose-500/20'
              }`}>
                {allTimeProfit >= 0 ? <ArrowUpRight className="w-4 h-4" /> : <ArrowDownRight className="w-4 h-4" />}
                <span>{formatPercent(allTimeProfitPct)}</span>
                <span className="text-[10px] text-slate-400 font-medium ml-0.5">{t('structure.all_time_return')}</span>
              </div>
            </div>

            <p className="text-xs text-slate-400 mt-2 max-w-xl">
              {t('structure.all_time_hint')}
            </p>
          </div>

          {/* Quick Refresh Button */}
          {onRefresh && (
            <div className="flex items-center gap-2 self-start lg:self-auto">
              <button
                onClick={onRefresh}
                disabled={loading}
                className="px-4 py-2 rounded-xl bg-slate-800/80 hover:bg-slate-700/80 text-slate-200 text-xs font-bold transition border border-slate-700/60 flex items-center gap-2"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-emerald-400' : ''}`} />
                <span>{t('structure.refresh')}</span>
              </button>
            </div>
          )}
        </div>

        {/* 4 Stat Metric Pillars */}
        <div className={`tiles md:grid md:grid-cols-4 gap-3.5 pt-6 relative z-10`}>
          {/* Card 1: Offene Buchgewinne */}
          <div className="p-4 max-md:p-2.5 rounded-2xl bg-slate-950/60 border border-slate-800/80">
            <span className="text-[11px] font-semibold text-slate-400 block mb-1">{t('structure.open_gains')}</span>
            <div className={`text-base md:text-xl font-black ${
              unrealizedProfit >= 0 ? 'text-emerald-400' : 'text-rose-400'
            }`}>
              {formatCurrency(unrealizedProfit)}
            </div>
            <div className="flex flex-wrap items-center gap-x-1 text-[11px] text-slate-400 mt-0.5 font-medium whitespace-nowrap">
              <span>{formatPercent(unrealizedProfitPct)}</span>
              <span>•</span>
              <span className="text-slate-500">{t('structure.unrealized')}</span>
            </div>
          </div>

          {/* Card 2: Realisierte Gewinne */}
          <div className="p-4 max-md:p-2.5 rounded-2xl bg-slate-950/60 border border-slate-800/80">
            <span className="text-[11px] font-semibold text-slate-400 block mb-1">{t('structure.realized_gains')}</span>
            <div className={`text-base md:text-xl font-black ${
              realizedProfit >= 0 ? 'text-emerald-400' : 'text-rose-400'
            }`}>
              {formatCurrency(realizedProfit)}
            </div>
            <div className="flex flex-wrap items-center gap-x-1 text-[11px] text-slate-400 mt-0.5 font-medium whitespace-nowrap">
              <span>{t('structure.trades', { n: closedCount })}</span>
              {winRate > 0 && (
                <>
                  <span>•</span>
                  <span className="text-emerald-400">{t('structure.win_rate', { share: percent(String(winRate)) })}</span>
                </>
              )}
            </div>
          </div>

          {/* Card 3: Erwartete Dividende */}
          <div className="p-4 max-md:p-2.5 rounded-2xl bg-slate-950/60 border border-slate-800/80">
            <span className="text-[11px] font-semibold text-slate-400 block mb-1">{t('structure.expected_div')}</span>
            <div className="text-base md:text-xl font-black text-amber-400">
              {formatCurrency(annualDividends)}
            </div>
            <div className="flex flex-wrap items-center gap-x-1 text-[11px] text-slate-400 mt-0.5 font-medium whitespace-nowrap">
              <span>{t('structure.yield', { share: percent(divYieldPortfolio) })}</span>
              <span>•</span>
              <span className="text-slate-500">{t('structure.per_year')}</span>
            </div>
          </div>

          {/* Card 4: Depot-Marktwert vs. Investiertes Kapital */}
          <div className="p-4 max-md:p-2.5 rounded-2xl bg-slate-950/60 border border-slate-800/80">
            <span className="text-[11px] font-semibold text-slate-400 block mb-1">{t('structure.value_capital')}</span>
            <div className="text-base md:text-xl font-black text-white">
              {formatCurrency(totalValue)}
            </div>
            <div className="flex flex-wrap items-center gap-x-1 text-[11px] text-slate-400 mt-0.5 font-medium whitespace-nowrap">
              <span className="text-slate-500">{t('structure.invested')}</span>
              <span>{formatCurrency(totalCost)}</span>
            </div>
          </div>
        </div>

        {/* Visual Capital Progress Comparison */}
        {totalCost > 0 && totalValue > 0 && (
          <div className="mt-5 pt-4 border-t border-slate-800/60 relative z-10">
            <div className="flex items-center justify-between text-xs text-slate-400 mb-1.5 font-medium">
              <span className="flex items-center gap-1.5">
                <Wallet className="w-3.5 h-3.5 text-slate-400" />
                {t('structure.capital_vs_value')}
              </span>
              <span className="font-semibold text-slate-200">
                {t('structure.growth')}{' '}<span className={allTimeProfit >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                  {formatPercent(allTimeProfitPct)}
                </span> ({formatCurrency(allTimeProfit)})
              </span>
            </div>
            <div className="w-full h-2.5 rounded-full bg-slate-950 overflow-hidden flex p-0.5 border border-slate-800">
              <div
                style={{
                  width: `${Math.min(100, (totalCost / Math.max(totalValue, totalCost)) * 100)}%`
                }}
                className="bg-slate-600 rounded-full h-full"
                title={t('structure.invested_of', { amount: formatCurrency(totalCost) })}
              />
              {totalValue > totalCost && (
                <div
                  style={{
                    width: `${Math.min(100, ((totalValue - totalCost) / totalValue) * 100)}%`
                  }}
                  className="bg-emerald-500 rounded-full h-full ml-0.5 shadow-sm shadow-emerald-500/50"
                  title={t('structure.gain_of', { amount: formatCurrency(totalValue - totalCost) })}
                />
              )}
            </div>
          </div>
        )}
      </div>

      {/* 2. DIVERSIFIKATIONS- & RISIKO-CHECK BADGE */}
      <div className="p-5 md:p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-start gap-3.5">
            <div className={`w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 shadow-lg ${
              atRisk
                ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
            }`}>
              {atRisk ? (
                <AlertTriangle className="w-6 h-6" />
              ) : (
                <ShieldCheck className="w-6 h-6" />
              )}
            </div>

            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-bold text-base text-white">{t('structure.risk_title')}</h3>
                <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full uppercase tracking-wider ${
                  atRisk
                    ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                    : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                }`}>
                  {rating ? term('rating', rating) : t('structure.solid_base')}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-1 max-w-2xl">
                {advice[0] || t('structure.balanced')}
              </p>
            </div>
          </div>

          {/* Quick Metrics Bar */}
          <div className="flex max-md:flex-wrap items-center gap-4 bg-slate-950 p-3 rounded-2xl border border-slate-800/80 text-xs shrink-0">
            <div>
              <span className="text-[10px] text-slate-500 uppercase block font-semibold">{t('structure.largest')}</span>
              <span className="font-bold text-slate-200">
                {diversification.top_1_name || '-'}: <span className="text-amber-400">{percent(String(diversification.top_1_weight || 0))}</span>
              </span>
            </div>
            <div className="border-l border-slate-800 pl-3">
              <span className="text-[10px] text-slate-500 uppercase block font-semibold">{t('structure.top3')}</span>
              <span className="font-bold text-slate-200">{percent(String(diversification.top_3_weight || 0))}</span>
            </div>
            <div className="border-l border-slate-800 pl-3">
              <span className="text-[10px] text-slate-500 uppercase block font-semibold">{t('structure.sectors_label')}</span>
              <span className="font-bold text-emerald-400">{t('structure.sectors', { n: diversification.sector_count || sectors.length })}</span>
            </div>
          </div>
        </div>

        {advice.length > 1 && (
          <div className="mt-3.5 pt-3.5 border-t border-slate-800/80 flex items-start gap-2 text-xs text-slate-400">
            <Info className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
            <span>{advice[1]}</span>
          </div>
        )}
      </div>

      {/* 3. BRANCHEN- & SEKTORENSYMMETRIE + LÄNDERSTRUKTUR */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* SEKTOR-ALLOKATION MIT INTERAKTIVEM DONUT-CHART (7 Cols) */}
        <div className="lg:col-span-7 p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <PieChart className="w-5 h-5 text-emerald-400" />
                <h3 className="font-bold text-base text-white">{t('structure.sector_title')}</h3>
              </div>
              <span className="shrink-0 text-xs text-slate-400 font-semibold">{t('structure.sectors', { n: sectors.length })}</span>
            </div>
            <p className="text-xs text-slate-400 mb-6">
              {t('structure.donut_hint')}
            </p>

            {/* Donut and Legend Grid */}
            <div className="flex flex-col sm:flex-row items-center sm:items-start gap-8 my-2">
              {/* SVG Donut */}
              <div className="relative w-48 h-48 shrink-0 flex items-center justify-center">
                <svg ref={donutRef} className="w-full h-full -rotate-90" viewBox="0 0 200 200">
                  {donutSlices.length === 0 ? (
                    <circle
                      cx="100"
                      cy="100"
                      r="80"
                      fill="none"
                      stroke="#1e293b"
                      strokeWidth="24"
                    />
                  ) : (
                    donutSlices.map((slice, idx) => (
                      <circle
                        key={idx}
                        cx="100"
                        cy="100"
                        r="80"
                        fill="none"
                        stroke={slice.color}
                        strokeWidth={selectedSectorIndex === idx ? 28 : 22}
                        strokeDasharray={donutOn ? slice.strokeDasharray : `0 ${2 * Math.PI * 80}`}
                        style={{ transition: `stroke-dasharray 1.1s ${EASE} ${idx * 90}ms, stroke-width .3s, opacity .3s` }}
                        strokeDashoffset={slice.strokeDashoffset}
                        strokeLinecap="butt"
                        className="transition-all duration-300 cursor-pointer hover:opacity-90"
                        onMouseEnter={() => setSelectedSectorIndex(idx)}
                        onClick={() => setSelectedSectorIndex(selectedSectorIndex === idx ? null : idx)}
                      />
                    ))
                  )}
                </svg>

                {/* Center Label inside Donut */}
                <div data-ring-label className="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none px-[21%]">
                  <span className="max-w-full text-[10px] uppercase font-bold text-slate-400 tracking-wider max-md:normal-case max-md:tracking-normal hyphens-auto [overflow-wrap:anywhere]">
                    {activeSector ? term('sector', activeSector.name) : t('structure.depot_value')}
                  </span>
                  <span className="text-sm font-black text-white mt-0.5">
                    {activeSector ? formatCurrency(activeSector.value) : formatCurrency(totalValue)}
                  </span>
                  <span className="text-[11px] font-bold text-emerald-400">
                    {activeSector ? percent(String(activeSector.percent)) : t('structure.stocks', { n: portfolio.positions?.length || 0 })}
                  </span>
                </div>
              </div>

              {/* Sector Bars List */}
              <div className="w-full space-y-2.5">
                {sectors.map((sec, idx) => {
                  const isSelected = selectedSectorIndex === idx;
                  const color = SECTOR_COLORS[idx % SECTOR_COLORS.length];

                  return (
                    <div
                      key={idx}
                      onMouseEnter={() => setSelectedSectorIndex(idx)}
                      onMouseLeave={() => setSelectedSectorIndex(null)}
                      className={`p-2.5 rounded-2xl transition cursor-pointer border ${
                        isSelected
                          ? 'bg-slate-800/80 border-slate-700 shadow-md'
                          : 'bg-slate-950/40 border-slate-800/60 hover:bg-slate-800/40'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between text-xs mb-1.5">
                        <div className="flex items-center gap-2">
                          <span
                            className="w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: color }}
                          />
                          <span className="font-bold text-slate-200">{term('sector', sec.name)}</span>
                          {sec.count > 0 && (
                            <span className="text-[10px] text-slate-500 font-medium">
                              ({t('structure.stocks', { n: sec.count })})
                            </span>
                          )}
                        </div>
                        <div className="text-right pl-2 ml-auto">
                          <span className="font-bold text-slate-200">{formatCurrency(sec.value)}</span>
                          <span className="text-slate-400 ml-1.5 text-[11px]">({percent(String(sec.percent))})</span>
                        </div>
                      </div>

                      {/* Progress Bar */}
                      <div className="w-full bg-slate-950 h-1.5 rounded-full overflow-hidden">
                        <div
                          className="h-full rounded-full transition-all duration-500"
                          style={{
                            width: `${sec.percent}%`,
                            backgroundColor: color
                          }}
                        />
                      </div>

                      {/* Sub-stocks under active sector */}
                      {isSelected && sec.stocks && sec.stocks.length > 0 && (
                        <div className="mt-2 pt-2 border-t border-slate-800 flex flex-wrap gap-1.5">
                          {sec.stocks.map((st, sIdx) => (
                            <span
                              key={sIdx}
                              onClick={(e) => {
                                e.stopPropagation();
                                if (openStockAnalysis && st.symbol) openStockAnalysis(st.symbol);
                              }}
                              className="text-[10px] bg-slate-900 hover:bg-slate-800 text-slate-300 px-2 py-0.5 rounded-lg border border-slate-700/80 cursor-pointer transition font-medium"
                            >
                              {st.name}: {formatCurrency(st.value)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        {/* LÄNDER- & REGIONEN-STRUKTUR (5 Cols) */}
        <div className="lg:col-span-5 p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Globe className="w-5 h-5 text-sky-400" />
                <h3 className="font-bold text-base text-white">{t('structure.geo_title')}</h3>
              </div>
              <span className="shrink-0 text-xs text-slate-400 font-semibold">{t('structure.countries', { n: countries.length })}</span>
            </div>
            <p className="text-xs text-slate-400 mb-5">
              {t('structure.geo_hint')}
            </p>

            {/* Regional Overview Cards */}
            {regions.length > 0 && (
              <div className="tiles grid grid-cols-2 gap-2 mb-4">
                {regions.map((reg, idx) => (
                  <div key={idx} className="p-3 bg-slate-950/70 border border-slate-800/80 rounded-2xl odd:last:col-span-2">
                    <span className="text-[10px] text-slate-400 font-semibold uppercase block">{term('region', reg.name)}</span>
                    <span className="text-sm font-bold text-white block mt-0.5">{formatCurrency(reg.value)}</span>
                    <span className="text-[11px] font-bold text-sky-400">{t('structure.of_depot', { share: percent(String(reg.percent)) })}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Country Breakdown Bars */}
            <div className="space-y-3">
              {countries.map((c, idx) => (
                <div key={idx} className="p-3 bg-slate-950/40 border border-slate-800/60 rounded-2xl">
                  <div className="flex flex-wrap items-center justify-between text-xs mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className="text-base">{c.flag || ''}</span>
                      <span className="font-bold text-slate-200">{term('country', c.name)}</span>
                      <span className="text-[10px] text-slate-500 font-medium">({term('region', c.region)})</span>
                    </div>
                    <div className="text-right pl-2 ml-auto">
                      <span className="font-bold text-slate-200">{formatCurrency(c.value)}</span>
                      <span className="text-slate-400 ml-1.5 font-semibold text-[11px]">({percent(String(c.percent))})</span>
                    </div>
                  </div>

                  <div className="w-full bg-slate-950 h-2 rounded-full overflow-hidden">
                    <GrowFill pct={c.percent} className="bg-sky-500 h-full rounded-full" />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-800/60 text-[11px] text-slate-500 flex items-center justify-between">
            <span>{t('structure.currency', { ccy: currency || 'EUR' })}</span>
            <span className="text-sky-400 font-medium">{t('structure.currency_adjusted')}</span>
          </div>
        </div>
      </div>

      {/* 4. RENDITENAUSZAHLUNG & 12-MONATS-DIVIDENDEN-KALENDER */}
      {showDividends && (
      <div className="p-6 md:p-8 rounded-3xl bg-slate-900 border border-slate-800 shadow-2xl space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800/80">
          <div>
            <div className="flex items-center gap-2">
              <Calendar className="w-5 h-5 text-emerald-400" />
              <h3 className="font-bold text-lg text-white">{t('structure.calendar_title')}</h3>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              {t('structure.calendar_hint')}
            </p>
          </div>

          {/* Quick Dividend Summary Cards */}
          <div className="flex flex-wrap items-center gap-2.5 sm:gap-3">
            <div className="px-4 py-2.5 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 text-right">
              <span className="text-[10px] uppercase font-bold text-emerald-400/90 block">{t('structure.total_year')}</span>
              <span className="text-base font-black text-emerald-400">{formatCurrency(annualDividends)}</span>
            </div>
            <div className="px-4 py-2.5 rounded-2xl bg-slate-950 border border-slate-800 text-right">
              <span className="text-[10px] uppercase font-bold text-slate-400 block">{t('structure.avg_month')}</span>
              <span className="text-base font-black text-slate-200">{formatCurrency(monthlyAverage)}</span>
            </div>
            <div className="px-4 py-2.5 rounded-2xl bg-slate-950 border border-slate-800 text-right hidden sm:block">
              <span className="text-[10px] uppercase font-bold text-slate-400 block">{t('structure.yoc')}</span>
              <span className="text-base font-black text-amber-400">{percent(divYieldCost)}</span>
            </div>
          </div>
        </div>

        {/* UPCOMING DIVIDENDS COUNTDOWN */}
        {upcomingDividends.length > 0 && (
          <div className="pt-2 pb-2">
            <div className="flex items-center justify-between max-md:gap-x-3 text-xs text-slate-400 mb-3 font-semibold">
              <span className="flex items-center gap-1.5 text-emerald-400">
                <Sparkles size={14} />
                <span>{t('structure.upcoming')}</span>
              </span>
              <span className="text-slate-500 font-normal">{t('structure.dates', { length: upcomingDividends.length })}</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {upcomingDividends.map((item, i) => (
                <div
                  key={i}
                  onClick={() => openStockAnalysis && openStockAnalysis(item.symbol)}
                  className="p-3.5 rounded-2xl bg-slate-950 border border-slate-800/80 hover:border-emerald-500/40 hover:bg-slate-950/80 transition cursor-pointer flex flex-col justify-between space-y-2"
                >
                  <div className="flex max-md:flex-wrap items-start justify-between gap-2">
                    <div className="max-md:flex-1 max-md:min-w-28">
                      <div className="font-bold text-sm text-white truncate max-w-[170px]">{item.name}</div>
                      <div className="text-[11px] text-slate-400 font-mono">{item.symbol}</div>
                    </div>
                    <div className="text-right max-md:ml-auto">
                      <div className="text-sm font-black text-emerald-400">{formatCurrency(item.estimated_payout_eur)}</div>
                      <div className="text-[10px] text-slate-500">{t('structure.approx_net')}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 pt-1 border-t border-slate-900 text-[11px]">
                    {item.days_until_ex != null && item.days_until_ex >= 0 ? (
                      <span className={`px-2 py-0.5 rounded-md font-semibold border ${
                        item.days_until_ex <= 7
                          ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30'
                          : 'bg-slate-800 text-slate-300 border-slate-700/60'
                      }`}>
                        {t('structure.ex_day', { when: item.days_until_ex === 0 ? t('structure.today') : item.days_until_ex === 1 ? t('structure.tomorrow') : t('structure.in_days', { n: item.days_until_ex }), day: date(item.next_ex_date) })}
                      </span>
                    ) : item.next_pay_date ? (
                      <span className="px-2 py-0.5 rounded-md bg-teal-500/10 text-teal-300 border border-teal-500/30 font-semibold">
                        {t('structure.pay_day', { when: item.days_until_pay != null && item.days_until_pay >= 0 ? t('structure.in_d', { n: item.days_until_pay }) : date(item.next_pay_date) })}
                      </span>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 12-MONTH VISUAL BAR CHART */}
        <div className="pt-2">
          <div className="flex items-center justify-between max-md:gap-x-3 text-xs text-slate-400 mb-3 font-semibold">
            <span className="max-md:pr-2">{t('structure.by_month')}{currency && ` (${currencySign(currency)})`}</span>
            <span className="text-slate-500 font-normal">{t('structure.click_month')}</span>
          </div>

          <div className="grid grid-cols-6 sm:grid-cols-12 gap-2">
            {monthlyCalendar.map((m, idx) => {
              const hasPayout = m.amount > 0;
              const isSelected = selectedMonth === m.month;
              const heightPercent = hasPayout ? Math.max(18, (m.amount / maxMonthlyPayout) * 100) : 6;

              return (
                <div
                  key={idx}
                  onClick={() => setSelectedMonth(isSelected ? null : m.month)}
                  className={`flex flex-col items-center p-2 rounded-2xl transition cursor-pointer border ${
                    isSelected
                      ? 'bg-slate-800 border-emerald-500/60 shadow-lg shadow-emerald-500/10'
                      : hasPayout
                      ? 'bg-slate-950/80 border-slate-800 hover:border-slate-700 hover:bg-slate-950'
                      : 'bg-slate-950/30 border-slate-800/40 opacity-60'
                  }`}
                >
                  <span className="text-[10px] font-bold text-slate-400 uppercase mb-2">{t(`month_short.${m.month}`)}</span>

                  {/* Vertical bar container */}
                  <div className="w-full h-24 flex items-end justify-center py-1">
                    <GrowFill
                      axis="y" pct={heightPercent} delay={idx * 40}
                      className={`w-4 sm:w-5 rounded-t-lg ${
                        hasPayout
                          ? isSelected
                            ? 'bg-emerald-400 shadow-md shadow-emerald-400/50'
                            : 'bg-gradient-to-t from-emerald-600 to-teal-400 hover:brightness-110'
                          : 'bg-slate-800'
                      }`}
                    />
                  </div>

                  <span className={`text-[11px] font-extrabold mt-2 ${
                    hasPayout ? 'text-emerald-400' : 'text-slate-600'
                  }`}>
                    {currency ? num(m.amount || 0, m.amount && m.amount < 100 ? 1 : 0) : hasPayout ? money(m.amount, currency, 1) : money(0, currency, 0)}
                  </span>
                </div>
              );
            })}
          </div>

          {/* Month Inspector Detail Box */}
          {selectedMonth && (
            <div className="mt-4 p-4 rounded-2xl bg-slate-950 border border-slate-800 flex items-center justify-between">
              <div>
                <span className="text-xs font-bold text-emerald-400 block">
                  {t('structure.payouts_in', { month: t(`month.${selectedMonth}`) })}
                </span>
                <span className="text-sm font-black text-white">
                  {formatCurrency(monthlyCalendar[selectedMonth - 1]?.amount || 0)}
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {monthlyCalendar[selectedMonth - 1]?.stocks?.length > 0 ? (
                  monthlyCalendar[selectedMonth - 1].stocks.map((st, i) => (
                    <span key={i} className="text-xs font-semibold bg-slate-900 border border-slate-800 px-3 py-1 rounded-xl text-slate-200">
                      {st.name}: <span className="text-emerald-400 font-bold">{formatCurrency(st.amount)}</span>
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-slate-500">{t('structure.no_payout')}</span>
                )}
              </div>
            </div>
          )}
        </div>

        {/* 5. DETAIL LIST OF DIVIDEND-PAYING STOCKS */}
        <div className="pt-4 border-t border-slate-800/80">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div>
              <h4 className="font-bold text-sm text-white">{t('structure.detail_title')}</h4>
              <p className="text-xs text-slate-400">{t('structure.detail_hint')}</p>
            </div>

            {/* Sort Toggle */}
            <div className="flex flex-wrap items-center gap-1.5 bg-slate-950 p-1 rounded-xl border border-slate-800 text-xs self-start max-w-full">
              <span className="text-slate-500 text-[10px] uppercase font-bold px-2">{t('structure.sort')}</span>
              <button
                onClick={() => setDividendSort('payout')}
                className={`px-2.5 py-1 rounded-lg font-medium transition ${
                  dividendSort === 'payout' ? 'bg-slate-800 text-emerald-400 font-bold' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t('structure.sort_income', { sign: currencySign(currency) })}
              </button>
              <button
                onClick={() => setDividendSort('yield')}
                className={`px-2.5 py-1 rounded-lg font-medium transition ${
                  dividendSort === 'yield' ? 'bg-slate-800 text-emerald-400 font-bold' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t('structure.sort_yield')}
              </button>
              <button
                onClick={() => setDividendSort('name')}
                className={`px-2.5 py-1 rounded-lg font-medium transition ${
                  dividendSort === 'name' ? 'bg-slate-800 text-emerald-400 font-bold' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t('common.name')}
              </button>
            </div>
          </div>

          {dividendStocks.length === 0 ? (
            <div className="p-8 text-center bg-slate-950/40 rounded-2xl border border-slate-800 text-xs text-slate-500">
              {t('structure.no_payers')}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs max-sm:block">
                <thead className="max-sm:hidden">
                  <tr className="border-b border-slate-800 text-slate-400 font-semibold">
                    <th className="pb-3 pl-2">{t('structure.stock')}</th>
                    <th className="pb-3 text-right">{t('structure.position_value')}</th>
                    <th className="pb-3 text-center">{t('structure.payout_months')}</th>
                    <th className="pb-3 text-right">{t('structure.div_yield')}</th>
                    <th className="pb-3 text-right pr-2">{t('structure.per_year_income')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-medium max-sm:block">
                  {dividendStocks.map((stock, idx) => (
                    <tr
                      key={idx}
                      onClick={() => openStockAnalysis && openStockAnalysis(stock.symbol)}
                      className="hover:bg-slate-800/40 transition cursor-pointer group max-sm:grid max-sm:grid-cols-2 max-sm:items-start max-sm:gap-x-3 max-sm:gap-y-2 max-sm:px-2 max-sm:py-3"
                    >
                      <td className="py-3.5 pl-2 max-sm:col-span-2 max-sm:p-0">
                        <div className="font-bold text-white group-hover:text-emerald-400 transition flex items-center gap-1.5">
                          <span>{stock.name}</span>
                          <ChevronRight className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 transition text-emerald-400" />
                        </div>
                        <div className="text-[10px] text-slate-500">
                          {t('structure.shares', { shares: stock.shares })} • {stock.symbol || stock.isin}
                        </div>
                      </td>

                      <td className="py-3.5 text-right font-semibold text-slate-200 max-sm:p-0 max-sm:text-left">
                        <div className="sm:hidden text-[11px] font-normal text-slate-500">{t('structure.position_value')}</div>
                        {formatCurrency(stock.position_value)}
                      </td>

                      <td className="py-3.5 text-center max-sm:order-2 max-sm:col-span-2 max-sm:p-0 max-sm:text-left">
                        <div className="sm:hidden text-[11px] font-normal text-slate-500">{t('structure.payout_months')}</div>
                        <span className="inline-block px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-semibold text-slate-300">
                          {(stock.payout_months || []).map((x) => t(`month_short.${x}`)).join(', ') || t('structure.quarterly')}
                        </span>
                      </td>

                      <td className="py-3.5 text-right font-bold text-emerald-400 max-sm:order-1 max-sm:p-0 max-sm:text-left">
                        <div className="sm:hidden text-[11px] font-normal text-slate-500">{t('structure.div_yield')}</div>
                        {stock.dividend_yield ? percent(stock.dividend_yield) : '-'}
                      </td>

                      <td className="py-3.5 text-right pr-2 max-sm:p-0">
                        <div className="sm:hidden text-[11px] font-normal text-slate-500">{t('structure.per_year_income')}</div>
                        <div className="font-black text-slate-100 text-sm">
                          {formatCurrency(stock.annual_payout)}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          {t('structure.per_month', { amount: formatCurrency(stock.monthly_payout) })}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
      )}
    </div>
  );
}
