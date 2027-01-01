import { useEffect, useMemo, useState, useRef } from 'react';
import {
  X, Search, Download, CheckCircle2, AlertCircle, Loader2, FileDown, Info,
  Star, TrendingUp, Target, Award, Sparkles, ChevronRight, Upload, FileText, Check, Calendar,
  History, Flame, Activity
} from 'lucide-react';
import { currencySign, date, getLang, percent, t, term } from './i18n';
import { CostDay, Written } from './CurrencyNotes';
import { marketText } from './market_texts';
import { Rich } from './lang';
import { useData } from './cache';
import { Placeholder } from './Placeholder';
import { useLiveRefresh } from './live';
import { Fold, useNarrow } from './Fold';
import { AddToWatchlist } from './Watchlists';
import { LineChart, BarChart } from './charts';
import { analyzeStrategy } from './local/strategy';
import { useMaxWeight } from './useMaxWeight';
import { WIDGETS } from './widgets';
import { hasSim, useComparisons } from './comparisonList';
import { fillRows } from './cardLayout';
import { TargetLadder, TargetChips } from './Targets';
import { money, num, signedMoney, pct, tone, compactMoney, downloadCsv, calcMonthlyPerformance, formatEarningsInfo } from './utils';
import { isoDay, useKiTarget } from './kiPoint';
import { EarningsBadge, DividendBadge } from './Earnings';
import { TaxTrackerWidget, TaxYearsWidget } from './TaxTracker';
import { TaxSettingsCard } from './TaxSettings';
import { HoldingPeriod } from './HoldingPeriod';
import { StockProChart } from './StockProChart';

const StrategyPanel = ({ result, ccy }) => {
  if (!result) return <Card><div className="text-sm text-slate-400 p-2">{t('views.strategy_min')}</div></Card>;
  const { summary, style, phases, findings, metrics: m } = result;
  const dot = { good: 'bg-emerald-400', warn: 'bg-amber-400', info: 'bg-sky-400' };
  const kpis = [
    [t('views.trading_style'), style],
    [t('views.win_rate'), m.winRate == null ? '–' : percent(num(m.winRate))],
    [t('views.avg_win_loss'), m.closed ? `${pct(m.avgWin)} / ${pct(m.avgLoss)}` : '–'],
    [t('views.median_hold'), m.closed ? t('chart.days', { n: Math.round(m.medHold) }) : '–'],
  ];
  return (
    <div className="space-y-4">
      <div className="tiles grid grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map(([l, v]) => (<Card key={l}><div className="text-xs uppercase tracking-wide text-slate-500">{l}</div><div className="text-lg font-semibold mt-1">{v}</div></Card>))}
      </div>
      <Card title={t('views.summary')}>
        <p className="text-sm text-slate-300 leading-relaxed">{summary}</p>
        <p className="text-[11px] text-slate-500 mt-2">{t('views.auto_note')}</p>
      </Card>
      <Card title={t('views.findings')}>
        <ul className="space-y-2">
          {findings.map((f, i) => (<li key={i} className="flex gap-2 text-sm text-slate-300"><span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${dot[f.tone]}`} />{f.text}</li>))}
        </ul>
      </Card>
      <Card title={t('views.phases')}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-500"><th className="pb-2 font-medium">{t('common.period')}</th><th className="font-medium">{t('views.phase')}</th><th className="font-medium text-right">{t('column.buys')}</th><th className="font-medium text-right">{t('column.sales')}</th><th className="font-medium text-right">{t('views.bought')}</th><th className="font-medium text-right">{t('views.sold')}</th><th className="font-medium text-right">{t('common.realized')}</th></tr></thead>
            <tbody>
              {phases.map((p) => (
                <tr key={p.range} className="border-t border-slate-800">
                  <td className="py-2 whitespace-nowrap">{p.range}</td><td>{p.label}</td>
                  <td className="text-right tabular-nums">{p.buys}</td><td className="text-right tabular-nums">{p.sells}</td>
                  <td className="text-right tabular-nums">{money(p.bought, ccy, 0)}</td><td className="text-right tabular-nums">{money(p.sold, ccy, 0)}</td>
                  <td className={`text-right tabular-nums ${tone(p.realized)}`}>{p.closedCount ? signedMoney(p.realized, ccy) : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-[11px] text-slate-500 mt-2">{t('views.phase_note')}</p>
      </Card>
    </div>
  );
};

export const Card = ({ title, action, children, className = '' }) => (
  <section className={`rounded-2xl border border-slate-800 bg-slate-900/60 p-5 ${className}`}>
    {(title || action) && (
      <header className="flex max-md:flex-wrap max-md:gap-x-2 items-center mb-4">
        {title && <h3 className="text-[13px] font-semibold uppercase tracking-wider text-slate-400">{title}</h3>}
        {action && <div className="ml-auto">{action}</div>}
      </header>
    )}
    {children}
  </section>
);

export const inputCls = 'bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-sky-500';
export function Switch({ on, disabled, label, onClick }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onClick}
      className={`relative shrink-0 w-11 h-6 rounded-full transition disabled:opacity-30 ${on ? 'bg-sky-500' : 'bg-slate-700'}`}>
      <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white transition-transform ${on ? 'translate-x-5' : ''}`} />
    </button>
  );
}

export const btnPrimary = 'px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40';
export const btnGhost = 'px-4 py-2 rounded-xl text-sm border border-slate-700 hover:bg-slate-800 text-slate-300';

import { CompanyLogo } from './CompanyLogo';
import { StockDetailView } from './StockDetailView';

export { StockDetailView };
/** The simulation books under a German name of its own. */
const brokerName = (broker) => (broker === 'Sim-Depot' ? t('common.sim_depot') : broker); // i18n-ok

export function StockModal(props) {
  return <StockDetailView {...props} />;
}

const AMOUNTS = ['cost', 'price', 'value', 'pl', 'amount', 'fees', 'taxes', 'end_value', 'buys', 'sales', 'costs', 'buy_price', 'sell_price', 'gain'];
/** The headings of a CSV file. In another currency than euro (`ccy`) those of the amounts name it. */
const columns = (names, ccy) => names.split(',').map((n) => t(`column.${n}`, { sign: currencySign(ccy) }) + (ccy && AMOUNTS.includes(n) ? ` (${ccy})` : ''));
// bookings come with a German date, trades of the simulation with an ISO one; "before the sync" is an identifier
const tradeDate = (d) => (d === 'Vor Sync-Beginn' ? t('views.before_sync') : d ? date(d) : d); // i18n-ok

/* ---------------- Positions ---------------- */
/** Positions as rows for the small screen, everything visible without scrolling sideways. */
function PositionList({ rows, ctx }) {
  if (!rows.length) return <p className="text-sm text-slate-500 py-10 text-center">{t('common.no_positions')}</p>;
  return (
    <ul className="rounded-2xl border border-slate-800 bg-slate-900/60 divide-y divide-slate-800/70">
      {rows.map((p) => (
        <li key={p.id} onClick={() => ctx.openStock(p)} className="p-4 active:bg-slate-800/50">
          <div className="flex items-start gap-3">
            <div className="min-w-0 flex-1">
              <div className="font-medium truncate">{p.name}</div>
              <div className="text-xs text-slate-500 mt-0.5 tabular-nums">{t('views.shares', { shares: num(p.shares, p.shares % 1 ? 3 : 0) })} · {percent(num(p.weight))}{ctx.account === 'sim' ? '' : ` · ${p.broker}`}</div>
              <CostDay of={p} />
            </div>
            <div className="text-right tabular-nums shrink-0">
              <div className="font-medium">{money(p.total_value, p.currency)}</div>
              <div className={`text-xs ${tone(p.profit_loss_amount)}`}>{signedMoney(p.profit_loss_amount, p.currency)} · {pct(p.profit_loss_percent)}</div>
            </div>
          </div>
          <div className="mt-2 flex justify-between gap-3 text-xs text-slate-500 tabular-nums">
            <span>{money(p.buy_price, p.currency)} → <span className="text-slate-300">{money(p.current_price, p.currency)}</span></span>
            <span>{t('common.today_lc')} <span className={tone(p.day_change_percent)}>{pct(p.day_change_percent)}</span></span>
          </div>
          {(p.earnings_date || p.next_ex_date || p.next_pay_date) && (
            <div className="mt-2 flex flex-wrap gap-1">
              {p.earnings_date && <EarningsBadge dateStr={p.earnings_date} compact />}
              {(p.next_ex_date || p.next_pay_date) && <DividendBadge exDate={p.next_ex_date} payDate={p.next_pay_date} daysEx={p.days_until_ex} daysPay={p.days_until_pay} payout={p.dividend_payout} ccy={p.currency} compact />}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

const PAGE = 500; // rows a table draws at first; thousands at once would make opening the tab slow

/** How many of the rows a table shows, and the button for the next ones. */
function MoreRows({ total, shown, more, label }) {
  if (!total) return null;
  return (
    <div className="flex flex-wrap items-center justify-center gap-3 py-3 text-xs text-slate-500">
      <span>{label}</span>
      {total > shown && <button onClick={more} className="text-sky-300 hover:underline">{t('views.show_more', { n: total - shown })}</button>}
    </div>
  );
}

/** Closed trades or bookings as rows for the small screen. */
function TradeList({ items }) {
  const [shown, setShown] = useState(30);
  if (!items.length) return <p className="text-sm text-slate-500 py-10 text-center">{t('views.no_entries')}</p>;
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/60">
      <ul className="divide-y divide-slate-800/70">
        {items.slice(0, shown).map((tx, i) => (
          <li key={i} className="p-4 flex gap-3">
            <div className="min-w-0 flex-1"><div className="font-medium text-sm truncate">{tx.name}</div><div className="text-xs text-slate-500 mt-0.5">{tx.sub}</div></div>
            <div className="text-right shrink-0 tabular-nums"><div className={`text-sm font-medium ${tx.cls || ''}`}>{tx.value}</div><div className="text-xs text-slate-500 mt-0.5">{tx.right}</div></div>
          </li>
        ))}
      </ul>
      {items.length > shown && <button onClick={() => setShown(shown + 200)} className="w-full py-3 text-xs text-sky-300 border-t border-slate-800">{t('views.show_more', { n: items.length - shown })}</button>}
    </div>
  );
}

export function PositionsView({ ctx }) {
  // Positions are read-only: they come exclusively from the broker sync and PDF statements.
  const narrow = useNarrow();
  const [filter, setFilter] = useState('ALL');
  const [q, setQ] = useState('');
  const kiTarget = useKiTarget();
  useEffect(() => { if (kiTarget?.tab === 'positions') { setFilter('ALL'); setQ(''); } }, [kiTarget?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  const rows = ctx.positions.filter((p) => (filter === 'ALL' || p.broker === filter) && (!q || `${p.name} ${p.isin} ${p.symbol}`.toLowerCase().includes(q.toLowerCase())));
  const brokers = [...new Set(ctx.positions.map((p) => p.broker))];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 items-center">
        <div className="flex gap-1 rounded-xl bg-slate-900/70 border border-slate-800 p-1">
          {['ALL', ...brokers].map((b) => (
            <button key={b} onClick={() => setFilter(b)} className={`px-3 py-1.5 max-md:min-w-11 rounded-lg text-sm ${filter === b ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:text-slate-200'}`}>{b === 'ALL' ? t('common.all') : brokerName(b)}</button>
          ))}
        </div>
        <div className="relative"><Search size={14} className="absolute left-3 top-3 text-slate-500" /><input className={`${inputCls} pl-9`} placeholder={t('views.search')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="ml-auto flex gap-2">
          <button className={btnGhost} onClick={() => downloadCsv(t('views.csv_positions'), [columns('name,isin,broker,earnings,shares,cost,price,value,pl,pl_pct', ctx.currency), ...rows.map((p) => [p.name, p.isin, p.broker, p.earnings_date || '–', p.shares, p.buy_price, p.current_price, p.total_value, p.profit_loss_amount, p.profit_loss_percent])])}><Download size={14} className="inline mr-1.5" />CSV</button>
        </div>
      </div>

      {ctx.account !== 'sim' && <HoldingPeriod />}

      {narrow ? <PositionList rows={rows} ctx={ctx} /> : <Card>
        <div className="overflow-x-auto -mx-2">
          <table className="w-full text-sm [&_th:not(:first-child)]:pl-4 [&_td:not(:first-child)]:pl-4 [&_td:not(:first-child)]:whitespace-nowrap [&_th]:whitespace-nowrap">
            <thead className="text-xs text-slate-500 uppercase tracking-wide">
              <tr className="text-right"><th className="text-left py-2 px-2 font-medium">{t('common.position')}</th><th className="text-left font-medium">{t('views.dates')}</th><th className="font-medium">{t('column.shares')}</th><th className="font-medium">{t('column.cost')}</th><th className="font-medium">{t('column.price')}</th><th className="font-medium">{t('views.today')}</th><th className="font-medium">{t('column.value')}</th><th className="font-medium">{t('views.gain_loss')}</th><th className="font-medium pr-2">{t('common.weight')}</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {rows.map((p) => (
                <tr key={p.id} data-ki={`pos:${p.name}`} className="text-right hover:bg-slate-800/40 cursor-pointer" onClick={() => ctx.openStock(p)}>
                  <td className="text-left py-3 px-2">
                    <div className="font-medium">{p.name}</div>
                    <div className="text-xs text-slate-500 flex flex-wrap items-center gap-1.5 mt-0.5">
                      <span>{brokerName(p.broker)} · {p.isin}</span><CostDay of={p} />
                      <span className="sm:hidden flex flex-wrap items-center gap-1">
                        {p.earnings_date && <EarningsBadge dateStr={p.earnings_date} compact />}
                        {(p.next_ex_date || p.next_pay_date) && (
                          <DividendBadge ccy={p.currency}
                            exDate={p.next_ex_date}
                            payDate={p.next_pay_date}
                            daysEx={p.days_until_ex}
                            daysPay={p.days_until_pay}
                            payout={p.dividend_payout}
                            compact
                          />
                        )}
                      </span>
                    </div>
                  </td>
                  <td className="text-left py-3 whitespace-nowrap">
                    <div className="flex flex-col gap-1 items-start">
                      {p.earnings_date && <EarningsBadge dateStr={p.earnings_date} compact />}
                      {(p.next_ex_date || p.next_pay_date) && (
                        <DividendBadge ccy={p.currency}
                          exDate={p.next_ex_date}
                          payDate={p.next_pay_date}
                          daysEx={p.days_until_ex}
                          daysPay={p.days_until_pay}
                          payout={p.dividend_payout}
                          compact
                        />
                      )}
                      {!p.earnings_date && !p.next_ex_date && !p.next_pay_date && <span className="text-slate-600 text-xs">–</span>}
                    </div>
                  </td>
                  <td className="tabular-nums">{num(p.shares, p.shares % 1 ? 3 : 0)}</td>
                  <td className="tabular-nums">{money(p.buy_price, p.currency)}</td>
                  <td className="tabular-nums">{money(p.current_price, p.currency)}</td>
                  <td className={`tabular-nums ${tone(p.day_change_percent)}`}>{pct(p.day_change_percent)}</td>
                  <td className="tabular-nums font-medium">{money(p.total_value, p.currency)}</td>
                  <td className={`tabular-nums ${tone(p.profit_loss_amount)}`}>{signedMoney(p.profit_loss_amount, p.currency)}<div className="text-xs">{pct(p.profit_loss_percent)}</div></td>
                  <td className="tabular-nums text-slate-400 pr-2">{percent(num(p.weight))}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={9} className="py-10 text-center text-slate-500">{ctx.account === 'sim' ? t(ctx.book === 'regel' ? 'views.rule_holds_none' : 'views.agent_holds_none') : t('views.no_positions_sync')}</td></tr>}
            </tbody>
          </table>
        </div>
        <p className="text-[11px] text-slate-500 mt-3 px-1">{ctx.account === 'sim'
          ? <>{t(ctx.book === 'regel' ? 'views.book_rule' : ctx.book === 'live' ? 'views.book_live' : 'views.book_sim')} {t('views.stops_note', { cash: money(ctx.summary.cash, ctx.currency) })}</>
          : t('views.read_only')}</p>
      </Card>}
    </div>
  );
}

/* ---------------- Trades & transactions ---------------- */
// the cards of "Handel › Überblick"; beside the comparison stands the trading record, and no row keeps a hole
const OVERVIEW = ['depot_compare', 'trade_stats', 'compare', 'position_compare', 'strategy', 'monthly', 'stock_pnl', 'costs', 'activity'];
const overviewWidths = (cards) => fillRows(cards.map((type) => (WIDGETS[type].span === 4 ? 2 : 1)), 2);

export function TradesView({ ctx }) {
  const list = useComparisons();
  // without a simulation the comparison of the depots would only repeat the one with other investments
  const cards = !list || list.classic || hasSim(list) ? OVERVIEW : OVERVIEW.filter((id) => id !== 'depot_compare');
  const OVERVIEW_WIDTHS = overviewWidths(cards);
  const brokers = [...new Set(ctx.transactions.map((tx) => tx.broker).filter(Boolean))];
  const narrow = useNarrow();
  const [tab, setTab] = useState('overview');
  const [q, setQ] = useState('');
  const [type, setType] = useState('ALL');
  const [brokerFilter, setBrokerFilter] = useState('ALL');
  const [monthMetric, setMonthMetric] = useState('twr');
  const [showUpload, setShowUpload] = useState(false);
  const [rows, setRows] = useState(PAGE);
  const [uploading, setUploading] = useState(false);
  const [uploadMsg, setUploadMsg] = useState(null);
  const fileInputRef = useRef(null);
  // "Zeig mir" opens the sub view the row is in, without a filter that would hide it
  const kiTarget = useKiTarget();
  useEffect(() => {
    if (kiTarget?.tab !== 'trades' || !kiTarget.sub) return;
    setTab(kiTarget.sub); setQ(''); setType('ALL'); setBrokerFilter('ALL');
    const [list, kind, day] = kiTarget.sub === 'tx' ? [ctx.transactions, 'tx', 'date'] : [ctx.tradeHistory.closed_trades || [], 'closed', 'sell_date'];
    const at = list.findIndex((x) => `${kind}:${isoDay(x[day])}:${x.name}` === kiTarget.key);
    setRows(Math.max(PAGE, at + 1)); // the row has to be drawn to be shown
  }, [kiTarget?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  const monthly = calcMonthlyPerformance(ctx.history, ctx.stats?.months);
  const maxWeight = useMaxWeight();
  const strategy = useMemo(() => analyzeStrategy(ctx.transactions, ctx.tradeHistory.closed_trades || [], maxWeight), [ctx.transactions, ctx.tradeHistory, maxWeight, getLang()]);
  const lastPt = ctx.history?.[ctx.history.length - 1];
  const bestMonth = [...monthly].sort((a, b) => (b.twr || 0) - (a.twr || 0))[0];
  const positiveMonths = monthly.filter((m) => (m.twr || 0) > 0).length;

  const handleFileUpload = async (e) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    setUploading(true);
    setUploadMsg(null);
    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      formData.append('files', files[i]);
    }
    try {
      const res = await fetch('/api/transactions/upload-pdf', {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      const refused = (data.results || []).filter((r) => !r.success).map((r) => r.message);
      if (data.success && data.imported_count > 0) {
        setUploadMsg({ type: refused.length ? 'error' : 'success', text: [t('views.imported', { count: data.imported_count, files: data.total_files }), ...refused].join(' ') });
        if (ctx.reloadData) ctx.reloadData();
      } else {
        setUploadMsg({ type: 'error', text: refused.join(' ') || t('views.no_bookings') });
      }
    } catch {
      setUploadMsg({ type: 'error', text: t('views.upload_failed') });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const matches = (tx) => {
    const textMatch = !q || (tx.name || '').toLowerCase().includes(q.toLowerCase()) || (tx.isin || '').toLowerCase().includes(q.toLowerCase());
    const brokerMatch = brokerFilter === 'ALL' || tx.broker === brokerFilter;
    return textMatch && brokerMatch;
  };

  const txs = ctx.transactions.filter((tx) => matches(tx) && (type === 'ALL' || tx.type === type));
  const trades = (ctx.tradeHistory.closed_trades || []).filter(matches);
  const sm = ctx.tradeHistory.summary || {};

  const topKpis = tab === 'monthly' ? [
    [t('views.total_return'), <span className={tone(lastPt?.twr)}>{pct(lastPt?.twr)}</span>],
    [t('views.total_gain'), <span className={tone(lastPt?.profit)}>{signedMoney(lastPt?.profit, ctx.currency)}</span>],
    [t('views.best_month'), bestMonth ? <span className="text-emerald-400">{pct(bestMonth.twr)} <span className="text-xs text-slate-400 font-normal">({bestMonth.label})</span></span> : '–'],
    [t('views.gain_months'), t('views.positive_months', { some: positiveMonths, all: monthly.length })]
  ] : [
    [t('views.realized_gain'), <span className={tone(sm.total_realized_profit)}>{signedMoney(sm.total_realized_profit, ctx.currency)}</span>],
    [t('views.closed_trades'), sm.closed_trades_count ?? 0],
    [t('views.win_rate'), percent(num(sm.win_rate))],
    ctx.account === 'sim' ? [t('views.costs_spread'), money(ctx.stats?.costs_total, ctx.currency)] : [t('views.costs_taxes'), money(ctx.stats?.costs_total, ctx.currency)]
  ];
  const sim = ctx.account === 'sim';
  const tradeTabs = sim
    ? [['overview', t('views.tab_overview')], ['simtrades', t('views.closed_trades')], ...(ctx.simTabs?.forecast ? [['forecast', t('views.tab_forecast')]] : []), ['monthly', t('views.tab_monthly')], ['strategy', t('views.tab_strategy')], ['tx', t('views.tab_tx')]]
    : [['overview', t('views.tab_overview')], ['trades', t('views.closed_trades')], ['tax', t('views.tab_tax')], ['monthly', t('views.tab_monthly')], ['strategy', t('views.tab_strategy')], ['tx', t('views.tab_tx')]];
  const simContent = sim && ctx.simTabs?.[tab];

  return (
    <div className="space-y-4">
      <div className="tiles grid grid-cols-2 lg:grid-cols-4 gap-2 md:gap-4">
        {topKpis.map(([l, v]) => (
          <Card key={l} className="max-md:!p-3"><div className="text-xs md:uppercase md:tracking-wide text-slate-500">{l}</div><div className="text-lg md:text-2xl font-semibold mt-1 tabular-nums">{v}</div></Card>
        ))}
      </div>
      <div className="flex flex-wrap gap-2 items-center">
        <div className="flex gap-1 rounded-xl bg-slate-900/70 border border-slate-800 p-1 max-w-full overflow-x-auto [scrollbar-width:none]">
          {tradeTabs.map(([k, l]) => (
            <button key={k} onClick={() => setTab(k)} className={`px-3 py-1.5 rounded-lg text-sm font-medium whitespace-nowrap transition ${tab === k ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:text-slate-200'}`}>{l}</button>
          ))}
        </div>
        {!['monthly', 'tax', 'strategy', 'overview', 'simtrades', 'forecast'].includes(tab) && (
          <>
            {!sim && <select className={inputCls} value={brokerFilter} onChange={(e) => setBrokerFilter(e.target.value)}>
              <option value="ALL">{t('views.all_depots')}</option>
              {brokers.map((b) => <option key={b} value={b}>{b}</option>)}
            </select>}
            <div className="relative"><Search size={14} className="absolute left-3 top-3 text-slate-500" /><input className={`${inputCls} pl-9`} placeholder={t('views.search')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
            {tab === 'tx' && (
              <select className={inputCls} value={type} onChange={(e) => setType(e.target.value)}><option value="ALL">{t('views.all_types')}</option><option value="BUY">{t('column.buys')}</option><option value="SELL">{t('column.sales')}</option></select>
            )}
          </>
        )}
        <div className="ml-auto flex gap-2">
          {!sim && !['monthly', 'tax', 'overview'].includes(tab) && (
            <button
              className={`${btnGhost} text-sky-300 border-sky-500/30 hover:bg-sky-500/10`}
              onClick={() => setShowUpload(!showUpload)}
            >
              <Upload size={14} className="inline mr-1.5" />{t('views.import_pdf')}
            </button>
          )}
          {!['tax', 'overview', 'simtrades', 'forecast'].includes(tab) && (
            <button className={btnGhost} onClick={() => {
              if (tab === 'tx') {
                downloadCsv(t('views.csv_tx'), [columns('date,broker,type,name,isin,shares,price,amount,fees,taxes,order', ctx.currency), ...txs.map((tx) => [tx.date, tx.broker, tx.type, tx.name, tx.isin, tx.shares, tx.price, tx.total_amount, tx.fees, tx.taxes, tx.order_no])]);
              } else if (tab === 'monthly') {
                downloadCsv(t('views.csv_monthly'), [columns('month,return_pct,gain_eur,realized_eur,end_value,buys,sales,costs,days', ctx.currency), ...monthly.map((m) => [m.fullLabel || m.label, m.twr, m.gain, m.realized, m.endValue, m.bought, m.sold, m.fees + m.taxes, m.days])]);
              } else {
                downloadCsv('trades.csv', [columns('name,broker,buy,sell,shares,buy_price,sell_price,gain,gain_pct,days', ctx.currency), ...trades.map((tx) => [tx.name, tx.broker, tx.buy_date, tx.sell_date, tx.shares, tx.buy_price, tx.sell_price, tx.realized_profit, tx.realized_profit_percent, tx.holding_days])]);
              }
            }}>
              <Download size={14} className="inline mr-1.5" />CSV
            </button>
          )}
        </div>
      </div>

      {showUpload && !sim && tab !== 'monthly' && (
        <div className="rounded-2xl border-2 border-dashed border-slate-700 hover:border-sky-500/50 bg-slate-900/60 p-6 text-center transition-colors">
          <input
            type="file"
            ref={fileInputRef}
            onChange={handleFileUpload}
            multiple
            accept=".pdf,application/pdf"
            className="hidden"
            id="pdf-upload-input"
          />
          <label htmlFor="pdf-upload-input" className="cursor-pointer flex flex-col items-center">
            <div className="w-12 h-12 rounded-2xl bg-sky-500/10 border border-sky-500/20 flex items-center justify-center text-sky-400 mb-3">
              {uploading ? <Loader2 size={24} className="animate-spin" /> : <Upload size={24} />}
            </div>
            <div className="text-sm font-semibold text-slate-200">
              {uploading ? t('views.processing') : t('views.choose_pdfs')}
            </div>
            <div className="text-xs text-slate-400 mt-1 max-w-md">
              {t('views.pdf_hint')}
            </div>
            <span className="mt-3.5 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-xs font-semibold text-slate-950 transition-colors shadow">
              {t('views.pick_files')}
            </span>
          </label>

          {uploadMsg && (
            <div className={`mt-4 p-3 rounded-xl text-xs flex items-center justify-center gap-2 ${
              uploadMsg.type === 'success' ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30' : 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
            }`}>
              {uploadMsg.type === 'success' ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
              <span>{uploadMsg.text}</span>
            </div>
          )}
        </div>
      )}

      {simContent ? simContent : tab === 'tax' ? (
        <div className="space-y-4"><HoldingPeriod /><TaxSettingsCard /><TaxYearsWidget /><TaxTrackerWidget positions={ctx.positions} /></div>
      ) : tab === 'overview' ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {cards.map((type, i) => {
            const d = WIDGETS[type];
            const Comp = d.Comp;
            if (narrow) return <Fold key={type} title={(sim && d.simTitle) || d.title} defaultOpen={i === 0}><Comp ctx={ctx} opts={i === 0 ? { ...d.defaults, compact: true } : d.defaults} /></Fold>;
            return <Card key={type} title={(sim && d.simTitle) || d.title} className={OVERVIEW_WIDTHS[i] === 2 ? '@container min-w-0 lg:col-span-2' : '@container min-w-0'}><Comp ctx={ctx} opts={d.defaults} /></Card>;
          })}
        </div>
      ) : tab === 'strategy' ? (
        <StrategyPanel result={strategy} ccy={ctx.currency} />
      ) : narrow && (tab === 'tx' || tab === 'trades') ? (
        <>
        <p className="text-xs text-slate-500">{t(tab === 'tx' ? 'views.tx_count' : 'views.closed_count', { n: tab === 'tx' ? txs.length : trades.length })}</p>
        <TradeList key={tab} items={tab === 'tx'
          ? txs.map((tx) => ({ name: tx.name, sub: `${tx.type === 'BUY' ? t('column.buy') : tx.type === 'SELL' ? t('column.sell') : tx.type} · ${tradeDate(tx.date)}`, value: money(Math.abs(tx.total_amount), ctx.currency), right: <>{`${num(tx.shares, tx.shares % 1 ? 3 : 0)} × ${money(tx.price, ctx.currency)}`}<Written tx={tx} ccy={ctx.currency} /></> }))
          : trades.map((tx) => ({ name: tx.name, sub: `${t('views.sold_on', { day: tradeDate(tx.sell_date) })} · ${t('chart.days', { n: tx.holding_days ?? 0 })}`, value: signedMoney(tx.realized_profit, ctx.currency), cls: tone(tx.realized_profit), right: pct(tx.realized_profit_percent) }))} />
        </>
      ) : (
        <Card>
          <div className="overflow-x-auto -mx-2">
          {tab === 'monthly' ? (
            <div className="space-y-6 p-2">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
                <div className="text-xs text-slate-400">
                  {t('views.monthly_intro', { first: monthly[0]?.fullLabel || 'Start' })}
                </div>
                <div className="flex gap-1">
                  {[
                    ['twr', t('column.return_pct')],
                    ['gain', t('views.month_gain_eur', { sign: currencySign(ctx.currency) })],
                    ['realized', t('column.realized_eur', { sign: currencySign(ctx.currency) })],
                  ].map(([k, l]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setMonthMetric(k)}
                      className={`px-3 py-1 rounded-lg text-xs font-medium transition ${
                        monthMetric === k
                          ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30'
                          : 'text-slate-400 hover:bg-slate-800'
                      }`}
                    >
                      {l}
                    </button>
                  ))}
                </div>
              </div>

              <BarChart
                ccy={ctx.currency}
                data={monthly.map((m) => ({
                  label: m.label,
                  value: m[monthMetric] ?? 0,
                }))}
                colorByTone={true}
                format={monthMetric === 'twr' ? (v) => percent(num(v, 1)) : (v) => compactMoney(v, ctx.currency)}
                tipFormat={monthMetric === 'twr' ? (v) => pct(v) : (v) => signedMoney(v, ctx.currency)}
                height={200}
              />

              <table className="w-full text-sm [&_td+td]:pl-3 [&_th+th]:pl-3">
                <thead className="text-xs text-slate-500 uppercase tracking-wide">
                  <tr className="text-right">
                    <th className="text-left py-2 px-2 font-medium">{t('column.month')}</th>
                    <th className="font-medium">{t('common.return')}</th>
                    <th className="font-medium">{t('views.month_gain')}</th>
                    <th className="font-medium">{t('common.realized')}</th>
                    <th className="font-medium">{t('column.end_value')}</th>
                    <th className="font-medium">{t('column.buys')}</th>
                    <th className="font-medium">{t('column.sales')}</th>
                    <th className="font-medium">{t('column.costs')}</th>
                    <th className="font-medium pr-2">{t('views.trading_days')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {monthly.map((m) => (
                    <tr key={m.month} data-ki={`month:${m.month}`} className="text-right hover:bg-slate-800/30">
                      <td className="text-left py-2.5 px-2 font-medium text-slate-200">
                        {m.fullLabel || m.label}
                      </td>
                      <td className={`tabular-nums font-bold ${tone(m.twr)}`}>{pct(m.twr)}</td>
                      <td className={`tabular-nums font-semibold ${tone(m.gain)}`}>{signedMoney(m.gain, ctx.currency)}</td>
                      <td className={`tabular-nums ${tone(m.realized)}`}>{signedMoney(m.realized, ctx.currency)}</td>
                      <td className="tabular-nums font-medium text-slate-100">{money(m.endValue, ctx.currency)}</td>
                      <td className="tabular-nums text-slate-400">{money(m.bought, ctx.currency, 0)}</td>
                      <td className="tabular-nums text-slate-400">{money(m.sold, ctx.currency, 0)}</td>
                      <td className="tabular-nums text-slate-400">{money(m.fees + m.taxes, ctx.currency)}</td>
                      <td className="tabular-nums text-slate-500 pr-2">{m.days}</td>
                    </tr>
                  ))}
                  {monthly.length > 0 && (() => {
                    const totTwr = lastPt?.twr ?? 0;
                    const totGain = lastPt?.profit ?? 0;
                    const totRealized = monthly.reduce((s, m) => s + (m.realized || 0), 0);
                    const totBought = monthly.reduce((s, m) => s + (m.bought || 0), 0);
                    const totSold = monthly.reduce((s, m) => s + (m.sold || 0), 0);
                    const totCosts = monthly.reduce((s, m) => s + (m.fees + m.taxes || 0), 0);
                    const totDays = monthly.reduce((s, m) => s + (m.days || 0), 0);
                    return (
                      <tr className="text-right font-bold border-t-2 border-slate-700 bg-slate-950/40">
                        <td className="text-left py-3 px-2 text-slate-100">{t('views.total_months', { n: monthly.length })}</td>
                        <td className={`tabular-nums ${tone(totTwr)}`}>{pct(totTwr)}</td>
                        <td className={`tabular-nums ${tone(totGain)}`}>{signedMoney(totGain, ctx.currency)}</td>
                        <td className={`tabular-nums ${tone(totRealized)}`}>{signedMoney(totRealized, ctx.currency)}</td>
                        <td className="tabular-nums text-slate-100">{money(lastPt?.value, ctx.currency)}</td>
                        <td className="tabular-nums text-slate-300">{money(totBought, ctx.currency, 0)}</td>
                        <td className="tabular-nums text-slate-300">{money(totSold, ctx.currency, 0)}</td>
                        <td className="tabular-nums text-slate-300">{money(totCosts, ctx.currency)}</td>
                        <td className="tabular-nums text-slate-400 pr-2">{totDays}</td>
                      </tr>
                    );
                  })()}
                  {!monthly.length && (
                    <tr>
                      <td colSpan={9} className="py-10 text-center text-slate-500">
                        {t('views.no_monthly')}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          ) : tab === 'tx' ? (
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 uppercase tracking-wide"><tr className="text-right"><th className="text-left py-2 px-2 font-medium">{t('column.date')}</th><th className="text-left font-medium">{t('views.security')}</th><th className="font-medium">{t('column.shares')}</th><th className="font-medium">{t('column.price')}</th><th className="font-medium">{t('column.fees')}</th><th className="font-medium">{t('column.taxes')}</th><th className="font-medium pr-2">{t('column.amount')}</th></tr></thead>
              <tbody className="divide-y divide-slate-800/70">
                {txs.slice(0, rows).map((tx) => (
                  <tr key={tx.id} data-ki={`tx:${isoDay(tx.date)}:${tx.name}`} className="text-right">
                    <td className="text-left py-2.5 px-2 tabular-nums text-slate-400">{tradeDate(tx.date)}</td>
                    <td className="text-left">
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded mr-1.5 ${tx.type === 'BUY' ? 'bg-sky-500/15 text-sky-300' : 'bg-violet-500/15 text-violet-300'}`}>{t(tx.type === 'BUY' ? 'views.buy_letter' : 'views.sell_letter')}</span>
                      <span className="text-[10px] font-medium px-1.5 py-0.5 rounded mr-2 bg-slate-800 text-slate-400 border border-slate-700">{brokerName(tx.broker) || t('common.depot')}</span>
                      <span className="font-medium">{tx.name}</span>
                    </td>
                    <td className="tabular-nums">{num(tx.shares, tx.shares % 1 ? 3 : 0)}</td><td className="tabular-nums">{money(tx.price, ctx.currency)}</td>
                    <td className="tabular-nums text-slate-400">{tx.fees ? money(tx.fees, ctx.currency) : '–'}</td><td className="tabular-nums text-slate-400">{tx.taxes ? money(tx.taxes, ctx.currency) : '–'}</td>
                    <td className="tabular-nums font-medium pr-2">{money(tx.total_amount, ctx.currency)}<Written tx={tx} ccy={ctx.currency} /></td>
                  </tr>
                ))}
                {!txs.length && <tr><td colSpan={7} className="py-10 text-center text-slate-500">{t('views.no_tx')}</td></tr>}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 uppercase tracking-wide"><tr className="text-right"><th className="text-left py-2 px-2 font-medium">{t('views.security')}</th><th className="font-medium">{t('views.bought')}</th><th className="font-medium">{t('views.sold')}</th><th className="font-medium">{t('column.shares')}</th><th className="font-medium">{t('column.days')}</th><th className="font-medium pr-2">{t('column.gain')}</th></tr></thead>
              <tbody className="divide-y divide-slate-800/70">
                {trades.slice(0, rows).map((tx, i) => (
                  <tr key={i} data-ki={`closed:${isoDay(tx.sell_date)}:${tx.name}`} className="text-right">
                    <td className="text-left py-2.5 px-2">
                      <span className="text-[10px] font-medium px-1.5 py-0.5 rounded mr-2 bg-slate-800 text-slate-400 border border-slate-700">{brokerName(tx.broker) || t('common.depot')}</span>
                      <span className="font-medium">{tx.name}</span>
                    </td>
                    <td className="tabular-nums text-slate-400">{tradeDate(tx.buy_date)}<div className="text-xs">{money(tx.buy_price, ctx.currency)}</div></td>
                    <td className="tabular-nums text-slate-400">{tradeDate(tx.sell_date)}<div className="text-xs">{money(tx.sell_price, ctx.currency)}</div></td>
                    <td className="tabular-nums">{num(tx.shares, tx.shares % 1 ? 3 : 0)}</td><td className="tabular-nums text-slate-400">{tx.holding_days ?? '–'}</td>
                    <td className={`tabular-nums font-medium pr-2 ${tone(tx.realized_profit)}`}>{tx.realized_profit == null ? t('views.unknown') : signedMoney(tx.realized_profit, ctx.currency)}<div className="text-xs">{tx.realized_profit_percent != null && pct(tx.realized_profit_percent)}</div></td>
                  </tr>
                ))}
                {!trades.length && (
                  <tr>
                    <td colSpan={6} className="py-10 text-center text-slate-500">
                      {t('views.no_closed')}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
          {tab === 'tx' && <MoreRows total={txs.length} shown={rows} more={() => setRows(rows + PAGE)} label={t('views.tx_count', { n: txs.length })} />}
          {tab === 'trades' && <MoreRows total={trades.length} shown={rows} more={() => setRows(rows + PAGE)} label={t('views.closed_count', { n: trades.length })} />}
        </div>
      </Card>
      )}
    </div>
  );
}

/* ---------------- Research ---------------- */
export function ResearchView({ ctx }) {
  const narrow = useNarrow();
  const [q, setQ] = useState('');
  const [suggestions, setSuggestions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [researchTab, setResearchTab] = useState('swings');
  const swingData = useData('/api/swing-trades');
  const swings = swingData.data?.swings || [];
  const loadingSwings = !swingData.data && !swingData.error;
  const [swingFilter, setSwingFilter] = useState('all');
  const radarData = useData('/api/analysts/radar');
  const radar = radarData.data?.radar || [];
  const loadingRadar = !radarData.data && !radarData.error;
  const hotData = useData('/api/market/hot-stocks');
  const hotStocks = hotData.data || { global: [], dax: [] };
  const loadingHot = !hotData.data && !hotData.error;
  const [hotTab, setHotTab] = useState('global');
  const searchTimeout = useRef(null);

  // Search History (persisted in localStorage, max 10 items)
  const [searchHistory, setSearchHistory] = useState(() => {
    try {
      const saved = localStorage.getItem('depotlive_search_history');
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  const addToHistory = (item) => {
    if (!item || !item.symbol) return;
    setSearchHistory((prev) => {
      const filtered = prev.filter((h) => h.symbol !== item.symbol);
      const updated = [
        {
          symbol: item.symbol,
          name: item.name || item.symbol,
          isin: item.isin,
          exchange: item.exchange,
          price: item.price,
          currency: item.currency,
          day_change_percent: item.day_change_percent,
          timestamp: Date.now(),
        },
        ...filtered,
      ].slice(0, 10);
      try {
        localStorage.setItem('depotlive_search_history', JSON.stringify(updated));
      } catch {}
      return updated;
    });
  };

  const removeFromHistory = (symbol, e) => {
    if (e) e.stopPropagation();
    setSearchHistory((prev) => {
      const updated = prev.filter((h) => h.symbol !== symbol);
      try {
        localStorage.setItem('depotlive_search_history', JSON.stringify(updated));
      } catch {}
      return updated;
    });
  };

  const clearHistory = (e) => {
    if (e) e.stopPropagation();
    setSearchHistory([]);
    try {
      localStorage.removeItem('depotlive_search_history');
    } catch {}
  };

  useEffect(() => {
    if (searchTimeout.current) clearTimeout(searchTimeout.current);
    const query = q.trim();
    if (!query || query.length < 2) {
      setSuggestions([]);
      setSearching(false);
      return;
    }
    setSearching(true);
    searchTimeout.current = setTimeout(() => {
      fetch(`/api/search?q=${encodeURIComponent(query)}&limit=8`)
        .then((r) => r.json())
        .then((d) => {
          setSuggestions(d.results || []);
          setSearching(false);
        })
        .catch(() => setSearching(false));
    }, 220);
    return () => clearTimeout(searchTimeout.current);
  }, [q]);

  const selectItem = (item) => {
    addToHistory(item);
    setQ('');
    setSuggestions([]);
    ctx.openStock({ symbol: item.symbol, name: item.name, isin: item.isin });
  };

  const submit = (e) => {
    e.preventDefault();
    if (suggestions.length > 0) {
      selectItem(suggestions[0]);
    } else if (q.trim()) {
      const itm = { symbol: q.trim(), name: q.trim().toUpperCase() };
      addToHistory(itm);
      ctx.openStock(itm);
      setQ('');
      setSuggestions([]);
    }
  };

  const daxTop = [
    { symbol: 'SAP.DE', name: 'SAP' },
    { symbol: 'RHM.DE', name: 'Rheinmetall' }, // i18n-ok
    { symbol: 'ALV.DE', name: 'Allianz' }, // i18n-ok
    { symbol: 'SIE.DE', name: 'Siemens' }, // i18n-ok
    { symbol: 'MBG.DE', name: 'Mercedes-Benz' }, // i18n-ok
  ];

  return (
    <div className="space-y-6">
      {/* Search Bar Card */}
      <Card title={t('views.research_title')}>
        <form onSubmit={submit} className="relative">
          <div className="relative flex items-center">
            <Search size={18} className="absolute left-3.5 text-slate-400" />
            <input
              className={`${inputCls} w-full pl-11 pr-24 py-3 text-base rounded-xl border-slate-700 focus:border-sky-500`}
              placeholder={narrow ? t('views.search') : t('views.research_search')}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <div className="absolute right-2 flex items-center gap-1.5">
              {searching && <Loader2 size={16} className="animate-spin text-sky-400 mr-1" />}
              <button type="submit" className={btnPrimary}>
                {t('views.search_button')}
              </button>
            </div>
          </div>

          {/* Autocomplete Dropdown */}
          {suggestions.length > 0 && (
            <div className="absolute z-30 left-0 right-0 mt-2 bg-slate-900/95 backdrop-blur-xl border border-slate-700/80 rounded-2xl shadow-2xl overflow-hidden divide-y divide-slate-800">
              {suggestions.map((item) => (
                <div
                  key={item.symbol}
                  onClick={() => selectItem(item)}
                  className="p-3.5 hover:bg-slate-800/60 cursor-pointer flex items-center justify-between transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <CompanyLogo symbol={item.symbol} isin={item.isin} name={item.name} size={32} />
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/20">
                          {item.symbol}
                        </span>
                        <span className="font-semibold text-slate-100 text-sm">{item.name}</span>
                      </div>
                      <div className="text-xs text-slate-400 flex items-center gap-2 mt-0.5">
                        <span className="px-1.5 py-0.2 rounded bg-slate-800 text-[10px] text-slate-300 font-medium">
                          {marketText(item.type)}
                        </span>
                        <span>{marketText(item.exchange)}</span>
                        {item.isin && <span>· {item.isin}</span>}
                      </div>
                    </div>
                  </div>
                  {item.price != null && (
                    <div className="text-right">
                      <div className="text-sm font-semibold tabular-nums text-slate-200">{money(item.price, item.currency)}</div>
                      {item.day_change_percent != null && (
                        <div className={`text-xs tabular-nums ${tone(item.day_change_percent)}`}>
                          {pct(item.day_change_percent)}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </form>

        {/* Suchverlauf (History mit X zum Löschen, max 10 Einträge) */}
        {searchHistory.length > 0 && (
          <div className="mt-4 pt-3 border-t border-slate-800/80">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <History size={13} className="text-sky-400" />
                {t('views.recent', { length: searchHistory.length })}
              </span>
              <button
                type="button"
                onClick={clearHistory}
                className="text-[11px] text-slate-500 hover:text-slate-300 transition"
              >
                {t('views.clear_history')}
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {searchHistory.map((item) => (
                <div
                  key={item.symbol}
                  onClick={() => selectItem(item)}
                  className="group flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700/70 text-xs cursor-pointer transition shadow-sm"
                >
                  <CompanyLogo symbol={item.symbol} isin={item.isin} name={item.name} size={18} className="rounded-md" />
                  <span className="font-mono font-bold text-sky-300 text-[11px]">{item.symbol}</span>
                  <span className="text-slate-200 max-w-[130px] truncate">{item.name}</span>
                  {item.day_change_percent != null && (
                    <span className={`text-[10px] tabular-nums font-semibold ${tone(item.day_change_percent)}`}>
                      {pct(item.day_change_percent)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={(e) => removeFromHistory(item.symbol, e)}
                    className="text-slate-500 hover:text-rose-400 p-0.5 rounded-md hover:bg-slate-600/80 transition ml-1"
                    title={t('views.remove_entry')}
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Die heißesten & meistgehandelten Aktien (Reales Volumen & gehandelte Anteile) */}
        <div className="mt-5 pt-4 border-t border-slate-800">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <Flame size={16} className="text-amber-400" />
              <span className="text-sm font-bold text-slate-100">
                {t('views.hot')}
              </span>
              <span className="text-[11px] text-slate-400 hidden sm:inline">
                {t('views.hot_hint')}
              </span>
            </div>
            <div className="flex items-center gap-1 bg-slate-800/80 p-0.5 rounded-lg border border-slate-700 text-xs">
              <button
                type="button"
                onClick={() => setHotTab('global')}
                className={`px-2.5 py-1 rounded-md font-semibold transition ${
                  hotTab === 'global' ? 'bg-amber-500 text-slate-950 shadow' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Global
              </button>
              <button
                type="button"
                onClick={() => setHotTab('dax')}
                className={`px-2.5 py-1 rounded-md font-semibold transition ${
                  hotTab === 'dax' ? 'bg-amber-500 text-slate-950 shadow' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                🇩🇪 DAX
              </button>
            </div>
          </div>

          {loadingHot ? (
            <Placeholder h={222}><Loader2 size={20} className="animate-spin text-amber-400" /></Placeholder>
          ) : !hotStocks[hotTab]?.length ? (
            <p className="text-sm text-slate-500 py-8 text-center">{t('views.hot_none')}</p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {(hotStocks[hotTab] || []).map((s) => (
                <div
                  key={s.symbol}
                  onClick={() => selectItem(s)}
                  className="group p-3 rounded-xl bg-slate-800/60 hover:bg-slate-800 border border-slate-700/60 hover:border-amber-500/40 cursor-pointer transition shadow-sm flex flex-col justify-between"
                >
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <CompanyLogo symbol={s.symbol} isin={s.isin} name={s.name} size={30} className="rounded-lg shadow-sm" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-xs font-bold px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/20">
                            {s.symbol}
                          </span>
                        </div>
                        <div className="text-sm font-semibold text-slate-100 group-hover:text-amber-300 transition truncate max-w-[130px] mt-0.5">
                          {s.name}
                        </div>
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="text-sm font-bold tabular-nums text-slate-100">
                        {s.currency === 'USD' ? `${num(s.price, 2)} $` : money(s.price, s.currency)}
                      </div>
                      <div className={`text-xs font-semibold tabular-nums ${tone(s.day_change_percent)}`}>
                        {pct(s.day_change_percent)}
                      </div>
                    </div>
                  </div>

                  {/* Volume & Shares traded row - KLAR HERVORGEHOBEN */}
                  <div className="mt-2.5 pt-2 border-t border-slate-700/40 flex items-center justify-between text-[11px]">
                    <div className="flex items-center gap-1 text-amber-300 font-medium">
                      <Activity size={12} className="text-amber-400 shrink-0" />
                      <span><Rich k="views.traded" vars={{ volume: marketText(s.volume_fmt) }} /></span>
                    </div>
                    <div className="text-slate-400 tabular-nums">
                      {t('views.turnover')}{' '}<span className="text-slate-300 font-medium">{s.turnover_fmt ? marketText(s.turnover_fmt) : compactMoney(s.turnover, s.currency)}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Quick Selection Pills (Depot & DAX) */}
        <div className="mt-4 pt-3 border-t border-slate-800/80 space-y-2">
          {ctx.positions.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-slate-500 font-medium mr-1">{t('views.from_depot')}</span>
              {ctx.positions.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="px-2.5 py-1 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300 border border-emerald-500/25 transition-colors"
                  onClick={() => selectItem(p)}
                >
                  {p.name}
                </button>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-500 font-medium mr-1">{t('views.dax_top')}</span>
            {daxTop.map((s) => (
              <button
                key={s.symbol}
                type="button"
                className="px-2.5 py-1 rounded-lg bg-slate-800/60 hover:bg-slate-800 text-slate-300 hover:text-sky-300 border border-slate-700/60 transition-colors"
                onClick={() => selectItem(s)}
              >
                {s.name}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {/* Research Mode Switcher */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3">
        <button
          onClick={() => setResearchTab('swings')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
            researchTab === 'swings'
              ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/35 shadow-sm'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
          }`}
        >
          <Target size={15} className="text-emerald-400" />
          <span>{t('views.swing_tab')}</span>
          {swings.length > 0 && (
            <span className="text-[10px] px-2 py-0.5 rounded-full font-bold bg-emerald-500/25 text-emerald-300">
              {t('views.in_zone', { n: swings.filter((s) => s.swing?.status === 'IN_BUY_ZONE').length })}
            </span>
          )}
        </button>

        <button
          onClick={() => setResearchTab('analysts')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all ${
            researchTab === 'analysts'
              ? 'bg-amber-500/20 text-amber-200 border border-amber-500/35 shadow-sm'
              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
          }`}
        >
          <Award size={15} className="text-amber-400" />
          <span>{t('views.radar_tab')}</span>
          <span className="text-[10px] px-2 py-0.5 rounded-full font-bold bg-amber-500/25 text-amber-300">
            {t('views.top_wallst')}
          </span>
        </button>
      </div>

      {/* SWINGS VIEW */}
      {researchTab === 'swings' && (
        <Card
          title={
            <div className="flex items-center gap-2">
              <TrendingUp className="text-emerald-400" size={18} />
              <span>{t('views.swing_title')}</span>
            </div>
          }
          action={
            <div className="flex items-center gap-1.5 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1 rounded-lg">
              <Sparkles size={13} />
              <span>{t('views.channel_analysis')}</span>
            </div>
          }
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <p className="text-xs text-slate-400 leading-relaxed max-w-2xl">
              {t('views.swing_intro')}
              {swings.length > 0 && !swings.some((x) => x.swing?.has_edge) && (
                <span className="block mt-2 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200">
                  <Rich k="views.no_edge" vars={{ n: swings.length }} />
                </span>
              )}
            </p>
            {/* Filter pills */}
            <div className="flex flex-wrap gap-1.5 shrink-0">
              {[
                ['top_crv', t('views.top_only', { count: swings.filter((s) => s.is_top_swing).length })],
                ['all', t('views.all_trades', { count: swings.length })],
                ['buy_zone', t('views.zone', { count: swings.filter((s) => s.swing?.status === 'IN_BUY_ZONE').length })],
                ['near', t('views.near', { count: swings.filter((s) => s.swing?.status === 'NEAR_BUY_ZONE').length })],
              ].map(([k, l]) => (
                <button
                  key={k}
                  onClick={() => setSwingFilter(k)}
                  className={`text-[11px] px-2.5 py-1 rounded-lg border transition-colors ${
                    swingFilter === k
                      ? 'bg-emerald-500/20 text-emerald-200 border-emerald-500/40 font-semibold'
                      : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:text-slate-200 hover:bg-slate-800'
                  }`}
                >
                  {l}
                </button>
              ))}
            </div>
          </div>

          {loadingSwings ? (
            <Placeholder h={600} className="gap-2">
              <Loader2 className="animate-spin text-emerald-400" size={20} />
              {t('views.swing_loading')}
            </Placeholder>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {swings
                .filter((item) => {
                  if (!item.swing) return false;
                  if (swingFilter === 'top_crv') return item.is_top_swing;
                  if (swingFilter === 'buy_zone') return item.swing.status === 'IN_BUY_ZONE';
                  if (swingFilter === 'near') return item.swing.status === 'NEAR_BUY_ZONE';
                  return true;
                })
                .sort((a, b) => (a.rank || a.swing?.rank || 999) - (b.rank || b.swing?.rank || 999))
                .map((item) => {
                  const s = item.swing;
                  const rank = item.rank || s.rank;
                  return (
                    <div
                      key={item.symbol}
                      onClick={() => ctx.openStock({ symbol: item.symbol, name: item.name })}
                      className={`group p-4 rounded-xl cursor-pointer transition-all flex flex-col justify-between ${
                        item.is_exceptional
                          ? 'bg-amber-500/10 hover:bg-slate-800/50 border border-amber-500/50 hover:border-amber-400 shadow-md'
                          : item.is_top_swing
                          ? 'bg-emerald-500/5 hover:bg-slate-800/40 border border-emerald-500/40 hover:border-emerald-400'
                          : item.is_high_risk
                          ? 'bg-rose-500/5 hover:bg-slate-800/40 border border-rose-500/30 opacity-75'
                          : 'bg-slate-950/40 hover:bg-slate-800/40 border border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div>
                        {/* Recommendation Rank & Diff Tag */}
                        <div className="flex items-center justify-between gap-2 mb-2.5 pb-2 border-b border-slate-800/70">
                          <div className="flex items-center gap-1.5">
                            <span className={`text-[11px] font-bold px-2 py-0.5 rounded-md flex items-center gap-1 ${
                              item.is_exceptional
                                ? 'bg-amber-500/25 text-amber-300 border border-amber-500/50'
                                : item.is_top_swing
                                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                                : item.is_high_risk
                                ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30'
                                : 'bg-slate-900/80 text-slate-400 border border-slate-800'
                            }`}>
                              {item.is_exceptional
                                ? t('views.rank_top', { rank, crv: s.crv })
                                : item.is_top_swing
                                ? t('views.rank_strong', { rank, crv: s.crv })
                                : item.is_high_risk
                                ? t('views.rank_risk', { rank, crv: s.crv })
                                : `#${rank} · ${t('views.neutral')}`}
                            </span>
                          </div>
                          <div className="text-[10.5px] font-medium text-slate-300 flex items-center gap-1">
                            <span className="text-slate-400 font-normal">{t('views.risk_target')}</span>
                            <span className="font-bold tabular-nums text-rose-400">-{percent(String(s.stop_loss_percent))}</span>
                            <span className="text-slate-500">/</span>
                            <span className="font-bold tabular-nums text-emerald-400">+{percent(String(s.target_1_percent))}</span>
                          </div>
                        </div>

                        {/* Header */}
                        <div className="flex items-start justify-between gap-2 mb-2">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <CompanyLogo symbol={item.symbol} isin={item.isin} name={item.name} size={34} className="rounded-xl shadow-sm" />
                            <div className="min-w-0">
                              <div className="font-semibold text-sm text-slate-100 group-hover:text-emerald-300 transition-colors truncate">
                                {item.name}
                              </div>
                              <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-1.5 mt-0.5">
                                <span className="font-mono text-slate-400 font-semibold">{item.symbol}</span>
                                <span>·</span>
                                <span>{marketText(item.sector)}</span>
                                {item.earnings_date && <EarningsBadge dateStr={item.earnings_date} compact />}
                              </div>
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="text-sm font-semibold tabular-nums text-slate-100">{money(item.price, item.currency)}</div>
                            <div className={`text-[11px] tabular-nums ${tone(item.day_change_percent)}`}>
                              {pct(item.day_change_percent)}
                            </div>
                          </div>
                        </div>

                        {/* Status & Signal Badge */}
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-2.5">
                          <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full border ${
                            s.status === 'IN_BUY_ZONE'
                              ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35'
                              : s.status === 'NEAR_BUY_ZONE'
                              ? 'bg-sky-500/20 text-sky-300 border-sky-500/35'
                              : s.status === 'WAIT_FOR_DIP'
                              ? 'bg-amber-500/20 text-amber-300 border-amber-500/35'
                              : 'bg-purple-500/20 text-purple-300 border-purple-500/35'
                          }`}>
                            {marketText(s.status_label)}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {s.win_probability_percent != null && (
                              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/25">
                                {t('views.odds', { target: Math.round(s.win_probability_percent / 10), stop: Math.round((s.stop_info?.probability ?? 0) / 10) })}
                              </span>
                            )}
                            <span className="text-[10px] text-slate-400 font-medium px-2 py-0.5 rounded bg-slate-900 border border-slate-800">
                              {t('views.crv', { crv: s.crv })}
                            </span>
                          </div>
                        </div>

                        {/* Visual Channel & Range Bar */}
                        <div className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800/80 mb-3">
                          <div className="flex justify-between items-center text-[11px] mb-1.5">
                            <span className="text-slate-400">{t('views.channel')}</span>
                            <span className="font-semibold text-slate-200">{percent(String(s.channel_position_percent))}</span>
                          </div>
                          <div className="relative h-2 rounded-full bg-slate-800 overflow-hidden flex">
                            <div className="h-full bg-rose-500/40" style={{ width: '15%' }} />
                            <div className="h-full bg-emerald-500/60" style={{ width: '25%' }} />
                            <div className="h-full bg-slate-700/50" style={{ width: '35%' }} />
                            <div className="h-full bg-sky-500/50" style={{ width: '25%' }} />
                          </div>
                          <div className="flex max-md:flex-wrap gap-x-2 justify-between items-center text-[10px] text-slate-500 mt-1.5">
                            <span>S1: {money(s.support, item.currency)}</span>
                            <span className="text-emerald-400 font-medium">{t('views.buy_zone')}</span>
                            <span>R1: {money(s.resistance, item.currency)}</span>
                          </div>
                        </div>

                        {/* 4 Stats Grid */}
                        <div className="tiles grid grid-cols-2 gap-2 text-xs mb-3">
                          <div className="p-2 rounded-lg bg-slate-900/50 border border-emerald-500/25">
                            <div className="text-[10px] text-emerald-400 font-semibold">{t('views.buy_range')}</div>
                            <div className="font-bold text-slate-100 tabular-nums text-xs mt-0.5">
                              {money(s.buy_range_min, item.currency)} – {money(s.buy_range_max, item.currency)}
                            </div>
                          </div>
                          <div className="p-2 rounded-lg bg-slate-900/50 border border-rose-500/20">
                            <div className="text-[10px] text-rose-400 font-semibold">{t('targets.stop_loss')}</div>
                            <div className="font-bold text-rose-300 tabular-nums text-xs mt-0.5">
                              {money(s.stop_loss, item.currency)} (-{percent(num(s.stop_loss_percent))})
                            </div>
                          </div>
                          <div className="col-span-2">
                            {s.targets ? <TargetChips setup={s} ccy={item.currency} /> : (
                              <div className="text-xs text-sky-300 tabular-nums">{t('views.first_target', { price: money(s.target_1, item.currency), gain: percent(num(s.target_1_percent)) })}</div>
                            )}
                          </div>
                          <div className="col-span-2 p-2 rounded-lg bg-slate-900/50 border border-slate-800">
                            <div className="text-[10px] text-slate-400 font-semibold">{t('views.rsi')}</div>
                            <div className="font-bold text-slate-200 tabular-nums text-xs mt-0.5">
                              {s.rsi} <span className="text-[10px] font-normal text-slate-400">({t(s.rsi < 36 ? 'views.oversold' : s.rsi > 68 ? 'views.overbought' : 'views.neutral')})</span>
                            </div>
                          </div>
                        </div>

                        {/* Action Hint */}
                        <div className="p-2.5 rounded-lg bg-slate-900/90 border border-slate-800 text-[11px] text-slate-300 leading-relaxed mb-2.5">
                          {marketText(s.action_hint, item)}
                        </div>

                        {s.model && (
                          <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800/80 text-[11px] tiles grid grid-cols-2 gap-1">
                            <div><span className="text-slate-500 block">{t('views.avg_trade')}</span><span className={`font-semibold tabular-nums ${s.model.edge_vs_hold_pct > 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{percent(num(s.model.expected_return_pct, 2))}</span></div>
                            <div><span className="text-slate-500 block">{t('views.holding')}</span><span className="font-semibold tabular-nums text-slate-200">{percent(num(s.model.hold_return_pct, 2))}</span></div>
                          </div>
                        )}
                      </div>

                      {/* Footer */}
                      <div className="mt-3 pt-2 border-t border-slate-800/60 flex items-center justify-between text-[11px] text-slate-500 group-hover:text-emerald-400 transition-colors">
                        <span>{marketText(s.setup_type)}</span>
                        <span className="flex items-center gap-1 font-medium">
                          {t('views.analyse_trade')}{' '}<ChevronRight size={13} />
                        </span>
                      </div>
                    </div>
                  );
                })}
            </div>
          )}
        </Card>
      )}

      {/* ANALYSTS VIEW */}
      {researchTab === 'analysts' && (
        <Card
          title={
            <div className="flex items-center gap-2">
              <Award className="text-amber-400" size={18} />
              <span>{t('views.radar_title')}</span>
            </div>
          }
          action={
            <div className="flex items-center gap-1.5 text-xs text-amber-300 bg-amber-500/10 border border-amber-500/20 px-2.5 py-1 rounded-lg">
              <Sparkles size={13} />
              <span>{t('views.radar_badge')}</span>
            </div>
          }
        >
          <p className="text-xs text-slate-400 mb-4 leading-relaxed">
            {t('views.radar_intro')}
          </p>

          {loadingRadar ? (
            <Placeholder h={600} className="gap-2">
              <Loader2 className="animate-spin text-sky-400" size={20} />
              {t('views.radar_loading')}
            </Placeholder>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {radar.map((item) => (
                <div
                  key={item.symbol}
                  onClick={() => ctx.openStock({ symbol: item.symbol, name: item.name })}
                  className="group p-4 rounded-xl bg-slate-950/40 hover:bg-slate-800/40 border border-slate-800 hover:border-slate-700 cursor-pointer transition-all flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2 mb-2">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <CompanyLogo symbol={item.symbol} isin={item.isin} name={item.name} size={34} className="rounded-xl shadow-sm" />
                        <div className="min-w-0">
                          <div className="font-semibold text-sm text-slate-100 group-hover:text-sky-300 transition-colors truncate">
                            {item.name}
                          </div>
                          <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-1.5 mt-0.5">
                            <span className="font-mono text-slate-400 font-semibold">{item.symbol}</span>
                            <span>·</span>
                            <span>{marketText(item.sector)}</span>
                            {item.earnings_date && <EarningsBadge dateStr={item.earnings_date} compact />}
                          </div>
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="text-sm font-semibold tabular-nums text-slate-200">{money(item.price, item.currency)}</div>
                        <div className={`text-[11px] tabular-nums ${tone(item.day_change_percent)}`}>
                          {pct(item.day_change_percent)}
                        </div>
                      </div>
                    </div>

                    {/* Consensus Target & Upside */}
                    {item.mean_target != null && (
                      <div className="mt-3 p-2.5 rounded-lg bg-slate-900/80 border border-slate-800">
                        <div className="flex justify-between items-center text-xs mb-1">
                          <span className="text-slate-400">{t('views.avg_target', { count: item.total_ratings || t('views.many') })}</span>
                          <span className="font-semibold text-slate-200">{money(item.mean_target, item.currency)}</span>
                        </div>
                        <div className="flex justify-between items-center text-xs">
                          <span className="text-slate-400">{t('views.potential')}</span>
                          <span className={`font-bold tabular-nums ${item.upside_percent >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {item.upside_percent >= 0 ? '+' : ''}{percent(num(item.upside_percent))}
                          </span>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Top Analyst Badge */}
                  {item.top_analyst && (
                    <div className="mt-3 pt-2.5 border-t border-slate-800/80 flex items-center justify-between text-[11px]">
                      <div className="truncate text-slate-300">
                        <span className="text-slate-500 mr-1">{date(item.top_analyst.date)}</span>
                        <span className="font-medium">{item.top_analyst.firm}</span>
                      </div>
                      {item.top_analyst.target_price != null && (
                        <span className="shrink-0 font-semibold text-emerald-400 tabular-nums ml-2">
                          {money(item.top_analyst.target_price, item.currency)} ({item.top_analyst.upside_percent >= 0 ? '+' : ''}{percent(num(item.top_analyst.upside_percent))})
                        </span>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
