import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Wallet, LineChart as LineIcon, PieChart, Flame, CalendarDays, Table2, Receipt, Gauge,
  History, Coins, ShieldAlert, Trophy, Target, BellRing, ListChecks, Rocket, FlaskConical, Compass, Scale, Bot
} from 'lucide-react';
import { SignalsWidget, HoldingsCheckWidget, CandidatesWidget, ModelCheckWidget } from './Signals';
import { LineChart, BarChart, Donut, HBars, Ring } from './charts';
import { eur, num, signedEur, pct, share, tone, compactEur, shortDate, calcMonthlyPerformance, GAIN, LOSS, PALETTE } from './utils';
import { EarningsBadge, DividendBadge } from './Earnings';
import { CountUp, GrowBar, Reveal } from './anim';
import { analyzeStrategy } from './local/strategy';
import { useMaxWeight } from './useMaxWeight';
import { compareReturns } from './local/compare';
import { comparePositions, PERIODS } from './local/positionCompare';
import { askedDepots, compareDepots, kindOf } from './depots';
import { KindTag, useDepotMarks } from './depotKind';
import { useKiTarget } from './kiPoint';
import { load, useData, useMany } from './cache';
import { t, tx, term, preset, date, fmtDate, getLang } from './i18n';
import { benchmarkKey, chosenLines, drawable, indexName, itemHint, itemName, lineRequest, shownItems, useComparisons } from './comparisonList';
import { ManageComparisons } from './Comparisons';
import { current, offered } from './cardChoices';
import { Placeholder } from './Placeholder';
import { PositionsGlance, Upcoming, LatestWidget } from './Glance';

/** [value, text key] pairs as options of a card. */
const choices = (pairs) => pairs.map(([v, key]) => ({ v, get l() { return t(key); } }));

const DAYS_BACK = { '1D': 1, '1W': 7, '2W': 14 };
const MONTHS_BACK = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12, '2Y': 24, '3Y': 36, '5Y': 60 };

export const sliceRange = (points, opts) => {
  const range = opts.range;
  if (!points?.length) return [];
  if (range === 'CUSTOM') {
    const from = opts.from ? new Date(opts.from) : null, to = opts.to ? new Date(opts.to + 'T23:59:59') : null;
    return points.filter((p) => (!from || new Date(p.date) >= from) && (!to || new Date(p.date) <= to));
  }
  if (range === 'MAX') return points;
  const last = new Date(points[points.length - 1].date);
  const from = new Date(last);
  if (range === 'YTD') from.setMonth(0, 1);
  else if (DAYS_BACK[range]) from.setDate(from.getDate() - DAYS_BACK[range]);
  else from.setMonth(from.getMonth() - MONTHS_BACK[range]);
  return points.filter((p) => new Date(p.date) >= from);
};

const Stat = ({ label, value, sub, className = '' }) => (
  <div className={className}>
    <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
    <div className="text-xl font-semibold tabular-nums mt-0.5">{value}</div>
    {sub != null && <div className="text-xs mt-0.5">{sub}</div>}
  </div>
);

/** Explanations stay one click away instead of filling the card. */
const Explain = ({ children }) => (
  <details className="mt-3 text-[11px] text-slate-500"><summary className="cursor-pointer select-none hover:text-slate-300">{t('widget.explain')}</summary><div className="mt-1 leading-relaxed">{children}</div></details>
);

const Empty = ({ children }) => <div className="text-sm text-slate-500 py-8 text-center">{children}</div>;

/* ---------- widget renderers ---------- */

export function kpiItems(ctx) {
  const s = ctx.summary;
  const sim = ctx.account === 'sim';
  const last = ctx.history?.[ctx.history.length - 1];
  const invested = last?.net_invested > 0 ? last.net_invested : null; // paid in minus paid out
  const onMoney = invested ? (s.all_time_profit / invested) * 100 : null;
  const grey = (x) => <span className="text-slate-500">{x}</span>;
  const day = { id: 'day', label: t('earn.today'), value: signedEur(s.day_change_amount), sub: <span className={tone(s.day_change_percent)}>{pct(s.day_change_percent)}</span>, t: s.day_change_amount };
  const open = { id: 'open', label: t('kpi.open'), value: signedEur(s.total_profit_loss), sub: <span className={tone(s.total_profit_loss_percent)}>{pct(s.total_profit_loss_percent)}</span>, t: s.total_profit_loss };
  const short = ctx.sim?.predictions?.short;
  const trades = ctx.tradeHistory?.summary;
  const more = [
    { id: 'count', label: t('kpi.positions'), value: num(ctx.positions?.length || 0, 0), std: false },
    { id: 'fees', label: t('costs.fees'), value: ctx.stats ? eur(ctx.stats.fees_total, 0) : '–', std: false },
    { id: 'taxes', label: t('costs.taxes'), value: ctx.stats ? eur(ctx.stats.taxes_total, 0) : '–', std: false },
  ];
  return sim ? [
    { id: 'value', label: t('kpi.depot_value'), value: eur(s.total_value), sub: grey(t('kpi.start', { start_capital: eur(s.start_capital, 0) })) },
    day,
    { id: 'gain', label: t('kpi.gain'), value: signedEur(s.all_time_profit), sub: <><span className={tone(ctx.totalReturnPct)}>{pct(ctx.totalReturnPct)}</span>{s.benchmark_return_pct != null && grey(` · ${indexName(s.benchmark_name).replace('MSCI World', 'MSCI')} ${pct(s.benchmark_return_pct)}`)}</>, t: s.all_time_profit },
    open,
    { id: 'sold', label: t('kpi.sold'), value: signedEur(s.realized_profit), sub: grey(t('kpi.sales', { n: ctx.stats?.sell_count ?? 0 })), t: s.realized_profit },
    { id: 'cash', label: t('kpi.cash'), value: eur(s.cash), sub: grey(t('kpi.of_depot', { x: num(s.total_value ? (s.cash / s.total_value) * 100 : 0) })) },
    { id: 'hits', label: t('kpi.hit_rate'), value: ctx.sim?.summary?.win_rate == null ? '–' : share(ctx.sim.summary.win_rate),
      sub: grey(t('kpi.stop_outs', { n: ctx.sim?.summary?.stop_outs ?? 0 }) + (short?.evaluated ? ` · ${t('kpi.forecasts', { hits: short.hits, evaluated: short.evaluated })}` : '')) },
    ...more,
  ] : [
    { id: 'value', label: t('kpi.depot_value'), value: eur(s.total_value), sub: grey(t('kpi.cost', { total_cost: eur(s.total_cost, 0) })) },
    day,
    { id: 'gain', label: t('kpi.gain'), value: signedEur(s.all_time_profit), t: s.all_time_profit, sub: onMoney == null ? <span className={tone(ctx.totalReturnPct)}>{pct(ctx.totalReturnPct)}</span>
      : <span title={t('kpi.on_money_hint')}><span className={tone(onMoney)}>{pct(onMoney)}</span>{<> {grey(t('kpi.on_money'))}</>}</span> },
    { id: 'twr', label: t('kpi.stock_return'), value: pct(ctx.totalReturnPct), t: ctx.totalReturnPct, sub: <span title={t('kpi.twr_hint')}>{grey(t('kpi.twr_sub'))}</span> },
    open,
    { id: 'sold', label: t('kpi.sold'), value: signedEur(s.realized_profit), sub: grey(t('kpi.sales', { n: ctx.stats?.sell_count ?? 0 })), t: s.realized_profit },
    { id: 'dividends', label: t('kpi.dividends'), value: eur(s.annual_dividends, 0), sub: grey(t('common.estimated')) },
    { id: 'hits', label: t('kpi.hit_rate'), value: trades?.win_rate == null ? '–' : share(trades.win_rate), std: false },
    ...more,
  ];
}

const MAX_FIGURES = 8;

function Kpis({ ctx, opts }) {
  const all = kpiItems(ctx);
  const ids = offered(all.map((i) => i.id), opts.figures, MAX_FIGURES, all.filter((i) => i.std !== false).map((i) => i.id));
  const items = all.filter((i) => ids.includes(i.id));
  return (
    <div className={`grid gap-x-6 gap-y-5 ${opts.layout === 'large' ? 'grid-cols-2 lg:grid-cols-3' : `grid-cols-2 md:grid-cols-4 ${items.length > 7 ? 'xl:grid-cols-8' : 'xl:grid-cols-7'}`}`}>
      {items.map((it) => (
        <div key={it.id}>
          <div className="text-xs uppercase tracking-wide text-slate-500">{it.label}</div>
          <div className={`${opts.layout === 'large' ? 'text-3xl' : 'text-xl'} font-semibold tabular-nums mt-0.5 ${it.t != null ? tone(it.t) : ''}`}>{it.value}</div>
          <div className="text-xs mt-0.5">{it.sub}</div>
        </div>
      ))}
    </div>
  );
}

const RANGE_BTNS = ['1D', '1W', '2W', '1M', '3M', '6M', 'YTD', '1Y', '2Y', '3Y', '5Y', 'MAX', 'CUSTOM'];
const STANDARD_RANGES = ['1D', '1W', '1M', '3M', '6M', 'YTD', '1Y', 'MAX', 'CUSTOM'];
const MAX_RANGES = 9;
const offeredRanges = (chosen) => offered(RANGE_BTNS, chosen, MAX_RANGES, STANDARD_RANGES);
const MODE_BTNS = [['gain', 'common.gain_eur'], ['twr', 'common.return_pct'], ['value', 'kpi.depot_value'], ['open', 'widget.mode_open']];
const STANDARD_MODES = ['gain', 'twr', 'value'];
const MAX_LINES = 6; // more buttons than this crowd the card

const INTRADAY_RANGES = ['1D', '1W', '1M'];

export const intradayKey = (range) => (INTRADAY_RANGES.includes(range) ? `/api/portfolio/history?range=${range}` : null);

/** Intraday depot history (5 min / 15 min / hourly), reloaded whenever the live depot value changes. */
function useIntradayHistory(range, liveValue) {
  const key = intradayKey(range);
  const { data } = useData(key);
  const last = useRef(liveValue);
  useEffect(() => {
    if (key && last.current !== liveValue) load(key).catch(() => {});
    last.current = liveValue;
  }, [key, liveValue]);
  return data ? data.points || [] : null;
}

/** Lines of the other depots in the value chart; the comparisons come from the user's list. */
const DEPOT_LINES = {
  sim_ki: { color: '#a855f7', book: 'ki' },
  sim_regel: { color: '#14b8a6', book: 'regel' },
  real: { color: '#0ea5e9' },
};
const depotLines = () => Object.fromEntries(Object.entries(DEPOT_LINES).map(([id, l]) => [id, { ...l, label: t(`line.${id}`) }]));

function getAvailableBenchmarks(ctx, list) {
  if (!list) return [];
  const own = ctx.account === 'real' ? 'real' : ctx.book === 'regel' ? 'sim_regel' : 'sim_ki';
  const depots = (ctx.account === 'real' ? ['sim_ki', 'sim_regel'] : [own === 'sim_ki' ? 'sim_regel' : 'sim_ki', 'real'])
    .filter((id) => list.classic || !DEPOT_LINES[id].book || list.books?.[DEPOT_LINES[id].book]);
  return [
    ...shownItems(list).filter(drawable).map((i) => ({ id: i.id, std: i.chart, label: itemName(i), color: i.color, hint: itemHint(i), request: (range) => lineRequest(i, range) })),
    ...depots.map((id) => ({ id, std: true, label: t(`line.${id}_long`), color: DEPOT_LINES[id].color, request: (range) => [benchmarkKey(id, range)] })),
  ];
}

/** { ids: data } of the chosen lines that are there and have prices; `gone` are those that can't be fetched. */
function useMultipleBenchmarkPoints(lines, range) {
  const requests = lines.map((l) => l.request(range));
  const got = useMany(requests.map((r) => r[0]), requests.map((r) => r[1]));
  return {
    points: Object.fromEntries(lines.map((l, i) => [l.id, got[i].data]).filter(([, d]) => d?.points?.length)),
    gone: new Set(lines.filter((l, i) => got[i].error || (got[i].data && !got[i].data.points?.length)).map((l) => l.id)),
  };
}

function ValueChart({ ctx, opts: saved, onOpts }) {
  // "Zeig mir" on a single day: show the whole course with that day marked, without changing the saved settings
  const kiTarget = useKiTarget();
  const [markDay, setMarkDay] = useState(null);
  useEffect(() => { setMarkDay(kiTarget?.key.startsWith('day:') ? kiTarget.key.slice(4) : null); }, [kiTarget?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  const ranges = offeredRanges(saved.ranges);
  const modeIds = offered(MODE_BTNS.map(([v]) => v), saved.modes, MODE_BTNS.length, STANDARD_MODES);
  const opts = useMemo(() => ({
    ...saved,
    range: markDay ? 'MAX' : current(saved.range, offeredRanges(saved.ranges), saved.ranges),
    mode: current(saved.mode, offered(MODE_BTNS.map(([v]) => v), saved.modes, MODE_BTNS.length, STANDARD_MODES), saved.modes),
  }), [saved, markDay]);
  const set = (patch) => { if (patch.range) setMarkDay(null); onOpts?.({ ...saved, ...patch }); };
  const intraday = useIntradayHistory(ctx.account === 'sim' ? null : opts.range, ctx.summary?.total_value);
  const isIntraday = INTRADAY_RANGES.includes(opts.range);
  const useIntraday = isIntraday && !!intraday?.length;

  const list = useComparisons();
  const candidates = useMemo(() => getAvailableBenchmarks(ctx, list), [ctx.account, ctx.book, list]); // eslint-disable-line react-hooks/exhaustive-deps
  const availableBenchmarks = useMemo(() => {
    const ids = offered(candidates.map((b) => b.id), saved.lines, MAX_LINES, candidates.filter((b) => b.std).map((b) => b.id));
    return candidates.filter((b) => ids.includes(b.id));
  }, [candidates, saved.lines]);
  const bmLookup = useMemo(() => ({
    ...depotLines(), ...Object.fromEntries((list?.items || []).map((i) => [i.id, { label: itemName(i), color: i.color }])),
  }), [list]);

  // the saved choice keeps lines that are hidden or gone for now
  const chosen = useMemo(() => chosenLines(opts, list), [opts, list]);
  const activeBenchmarks = useMemo(() => chosen.filter((id) => availableBenchmarks.some((b) => b.id === id)), [chosen, availableBenchmarks]);

  const toggleBenchmark = (id) => {
    const next = chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id];
    set({ benchmarks: next, benchmark: next[0] || 'none' });
  };

  const { points: bmDataMap, gone } = useMultipleBenchmarkPoints(
    activeBenchmarks.map((id) => availableBenchmarks.find((b) => b.id === id)), useIntraday ? opts.range : '');

  const data = useMemo(() => {
    const pts = useIntraday ? intraday : sliceRange(ctx.history, opts);
    if (!pts.length) return [];
    const isBeginning = pts[0] === ctx.history[0];
    const base = isBeginning ? { date: pts[0].date, profit: 0, twr: 0, net_invested: 0 } : pts[0];

    const bmTrackers = {};
    for (const id of activeBenchmarks) {
      const bm = bmDataMap[id];
      const bmSorted = (bm && bm.points?.length) ? bm.points : null;
      if (!bmSorted) continue;

      const firstDate = pts[0].date;
      const firstDay = firstDate.slice(0, 10);
      const isIsoTime = firstDate.includes('T');
      let baseClose = null;

      for (const bp of bmSorted) {
        const bpMatch = isIsoTime && bp.date.includes('T') ? bp.date <= firstDate : bp.date.slice(0, 10) <= firstDay;
        if (bpMatch) {
          baseClose = bp.close;
        } else {
          if (baseClose === null) baseClose = bp.close;
          break;
        }
      }
      if (baseClose === null && bmSorted.length) {
        baseClose = bmSorted[0].close;
      }

      bmTrackers[id] = {
        sorted: bmSorted,
        baseClose,
        runningClose: null,
        idx: 0,
        units: 0,
        prevCapital: 0,
        startDate: bmSorted[0]?.date ? bmSorted[0].date.slice(0, 10) : null,
      };
    }

    const baseVal = isBeginning ? 0 : (pts[0].value || 0);
    const baseNet = isBeginning ? 0 : (pts[0].net_invested ?? pts[0].cost ?? 0);

    return pts.map((p) => {
      const pGain = p.profit - base.profit;
      const curNet = p.net_invested != null ? p.net_invested : (p.cost || p.value || 0);
      const capital = isBeginning ? curNet : Math.max(0, baseVal + (curNet - baseNet));

      const bmFields = {};
      for (const [id, tr] of Object.entries(bmTrackers)) {
        const pIsIso = p.date.includes('T');
        const pDay = p.date.slice(0, 10);

        while (tr.idx < tr.sorted.length) {
          const bp = tr.sorted[tr.idx];
          const match = pIsIso && bp.date.includes('T') ? bp.date <= p.date : bp.date.slice(0, 10) <= pDay;
          if (match) {
            tr.runningClose = bp.close;
            tr.idx++;
          } else {
            break;
          }
        }

        if (tr.startDate && pDay < tr.startDate) {
          bmFields[`bmPct_${id}`] = 0;
          bmFields[`bmGain_${id}`] = 0;
          bmFields[`bmValue_${id}`] = 0;
          continue;
        }

        const bPct = tr.baseClose && tr.runningClose
          ? ((tr.runningClose - tr.baseClose) / tr.baseClose) * 100
          : null;

        let bGain = null;
        let bValue = null;
        if (bPct != null && tr.runningClose) {
          tr.units += (capital - tr.prevCapital) / tr.runningClose;
          tr.prevCapital = capital;
          bValue = Math.round(tr.units * tr.runningClose * 100) / 100;
          bGain = Math.round((bValue - capital) * 100) / 100;
        }

        bmFields[`bmPct_${id}`] = bPct != null ? Math.round(bPct * 100) / 100 : null;
        bmFields[`bmGain_${id}`] = bGain;
        bmFields[`bmValue_${id}`] = bValue;
      }

      return {
        ...p,
        gain: pGain,
        gainPct: ((1 + p.twr / 100) / (1 + base.twr / 100) - 1) * 100,
        openPct: p.cost > 0 ? ((p.value - p.cost) / p.cost) * 100 : 0,
        capital,
        ...bmFields,
      };
    });
  }, [ctx.history, opts, intraday, useIntraday, bmDataMap, activeBenchmarks]);

  const first = data[0];
  const last = data[data.length - 1];
  const days = last ? (new Date(last.date) - new Date(first.date)) / 864e5 : 0;
  const perYear = days >= 365 ? (Math.pow(1 + last.gainPct / 100, 365 / days) - 1) * 100 : null;

  const modes = {
    value: { key: 'value', label: t('kpi.depot_value'), color: '#38bdf8', area: true },
    gain: { key: 'gain', label: t('chart.gain_no_deposits'), color: '#34d399', area: true },
    twr: { key: 'gainPct', label: t('chart.twr'), color: '#a78bfa', area: true, pct: true },
    open: { key: 'openPct', label: t('chart.open_return'), color: '#fb923c', area: true, pct: true },
  };
  const m = modes[opts.mode === 'growth' ? 'twr' : opts.mode] || modes.gain;
  const isPct = !!m.pct;

  let bmLabelSuffix = '';
  let bmTipFormat = pct;
  let bmPctFlag = true;

  if (opts.mode === 'value') {
    bmLabelSuffix = ` ${t('chart.simulated_paren')}`;
    bmTipFormat = eur;
    bmPctFlag = false;
  } else if (opts.mode === 'gain') {
    bmLabelSuffix = ` ${t('chart.gain_paren')}`;
    bmTipFormat = signedEur;
    bmPctFlag = false;
  } else {
    bmLabelSuffix = '';
    bmTipFormat = pct;
    bmPctFlag = true;
  }

  const bmSeries = activeBenchmarks
    .filter((id) => bmDataMap[id])
    .map((id) => {
      const bm = bmDataMap[id];
      const opt = bmLookup[id] || { label: bm?.label || id, color: '#f59e0b' };
      const key = opts.mode === 'value' ? `bmValue_${id}` : opts.mode === 'gain' ? `bmGain_${id}` : `bmPct_${id}`;
      return {
        key,
        label: `${opt.label}${bmLabelSuffix}`,
        color: opt.color,
        dashed: true,
        pct: bmPctFlag,
        tipFormat: bmTipFormat,
      };
    });

  const series = [
    m,
    ...bmSeries,
    ...(opts.mode === 'value' && opts.showCost ? [{ key: 'net_invested', label: t('chart.paid_in'), color: '#94a3b8', dashed: true }] : []),
  ];

  const ownPct = last && last.capital > 0 ? (last.gain / last.capital) * 100 : null;
  const gainStat = last && {
    label: t('phone.gain_period'), value: <span className={tone(last.gain)}>{signedEur(last.gain)}</span>,
    sub: <span className="text-slate-500">{opts.mode === 'value' ? t('chart.value_minus') : t('kpi.no_deposits')}</span>,
  };
  const moneyStat = last && {
    label: ownPct != null ? t('chart.on_money') : t('chart.return_period'),
    value: <span className={tone(ownPct ?? last.gainPct)}>{ownPct != null ? pct(ownPct) : pct(last.gainPct)}</span>,
    sub: <span className="text-slate-500">{t('chart.gain_on', { gain: signedEur(last.gain, 0), capital: eur(last.capital, 0) })}</span>,
  };
  const twrStat = last && {
    label: t('chart.twr'), value: <span className={tone(last.gainPct)}>{pct(last.gainPct)}</span>,
    sub: <span className="text-slate-500">{t('chart.twr_hint')}{perYear != null && <> ⌀ {pct(perYear)} p. a.</>}</span>,
  };
  const openStat = last && {
    label: t('chart.open_return'), value: <span className={tone(last.openPct)}>{pct(last.openPct)}</span>,
    sub: <span className="text-slate-500">{t('chart.open_hint')}</span>,
  };
  const statPair = !last ? [] : [gainStat, opts.mode === 'twr' || opts.mode === 'growth' ? twrStat : opts.mode === 'open' ? openStat : moneyStat];

  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-xs text-slate-100';

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-2">
        <div className="flex gap-1 flex-wrap">{MODE_BTNS.filter(([v]) => modeIds.includes(v)).map(([v, l]) => <button key={v} className={chip(opts.mode === v)} onClick={() => set({ mode: v })}>{t(l)}</button>)}</div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{ranges.map((v) => <button key={v} className={chip(opts.range === v)} onClick={() => set({ range: v })}>{t(`range_btn.${v}`)}</button>)}</div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 mb-3 text-xs">
        <span className="text-slate-500 text-[11px] font-semibold mr-1">{t('chart.benchmark')}</span>
        {availableBenchmarks.map(({ id, label, color, hint }) => {
          const active = activeBenchmarks.includes(id);
          return (
            <button
              key={id}
              title={gone.has(id) ? t('chart.gone') : hint}
              onClick={() => toggleBenchmark(id)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs transition border ${
                active
                  ? 'bg-slate-800 text-white font-medium border-slate-600 shadow-sm'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border-transparent'
              }`}
            >
              <span
                className="w-2 h-2 rounded-full shrink-0 transition-opacity"
                style={{ backgroundColor: color, opacity: active ? 1 : 0.4 }}
              />
              <span className={gone.has(id) ? 'line-through opacity-60' : ''}>{label}</span>
            </button>
          );
        })}
        {activeBenchmarks.length > 0 && (
          <button
            onClick={() => set({ benchmarks: [], benchmark: 'none' })}
            className="px-2 py-1 rounded-lg text-xs text-slate-500 hover:text-slate-300 hover:bg-slate-800/40 ml-1 transition"
            title={t('chart.clear_benchmarks')}
          >
            {t('common.reset')}
          </button>
        )}
      </div>
      {opts.range === 'CUSTOM' && (
        <div className="flex flex-wrap items-center gap-2 mb-3 text-xs text-slate-400">
          {t('chart.from_lc')}{' '}<input type="date" className={inp} value={opts.from || ''} onChange={(e) => set({ from: e.target.value })} />
          {t('chart.to_lc')}{' '}<input type="date" className={inp} value={opts.to || ''} onChange={(e) => set({ to: e.target.value })} />
        </div>
      )}
      {!last ? <Empty>{t('chart.no_range_data')}</Empty> : (
        <>
          <div className="flex flex-wrap gap-3 mb-3">
            {statPair.map((st) => (
              <div key={st.label} className="min-w-[140px] flex-1">
                <Stat {...st} />
              </div>
            ))}
            {activeBenchmarks.map((id) => {
              const bm = bmDataMap[id];
              if (!bm) return null;
              const opt = bmLookup[id] || { label: bm.label };
              const bPct = last[`bmPct_${id}`];
              const bGain = last[`bmGain_${id}`];
              const bVal = last[`bmValue_${id}`];
              if (bPct == null && bGain == null && bVal == null) return null;
              if (opts.mode === 'value') {
                const diff = last.value - (bVal ?? last.value);
                return (
                  <div key={id} className="min-w-[140px] flex-1">
                    <Stat
                      label={`vs. ${opt.label}`}
                      value={<span className={tone(diff)}>{signedEur(diff)}</span>}
                      sub={<span className="text-slate-400">{opt.label}: {eur(bVal)}</span>}
                    />
                  </div>
                );
              }
              if (opts.mode === 'gain') {
                const diff = last.gain - (bGain ?? 0);
                return (
                  <div key={id} className="min-w-[140px] flex-1">
                    <Stat
                      label={t('chart.more_gain', { label: opt.label })}
                      value={<span className={tone(diff)}>{signedEur(diff)}</span>}
                      sub={<span className="text-slate-400">{opt.label}: {signedEur(bGain)}</span>}
                    />
                  </div>
                );
              }
              const diff = last.gainPct - (bPct ?? 0);
              return (
                <div key={id} className="min-w-[140px] flex-1">
                  <Stat
                    label={t('chart.alpha', { label: opt.label })}
                    value={<span className={tone(diff)}>{pct(diff)}</span>}
                    sub={<span className="text-slate-400">{opt.label}: {pct(bPct)}</span>}
                  />
                </div>
              );
            })}
            <div className="min-w-[140px] flex-1">
              <Stat label={t('chart.value_now')} value={eur(last.value)} sub={<span className="text-slate-500">{t('chart.at_start', { value: eur(first.value) })}</span>} />
            </div>
          </div>
          <LineChart data={data} series={series} height={300} zeroLine={opts.mode !== 'value'} mark={markDay}
            xFormat={(d, full) => (d.length > 10
              ? date(d, opts.range === '1D' && !full ? 'time' : 'moment')
              : full ? date(d) : shortDate(d))}
            yFormat={isPct ? (v) => share(v, 1) : compactEur}
            tipFormat={opts.mode === 'gain' ? signedEur : isPct ? (v) => pct(v) : eur} />
          <Explain>
            {t('chart.explain')}
          </Explain>
        </>
      )}
    </div>
  );
}

function Allocation({ ctx, opts }) {
  const slices = useMemo(() => {
    const g = opts.groupBy;
    if (g === 'sector') return (ctx.analysis?.sectors || []).map((s) => ({ label: term('sector', s.name), value: s.value }));
    if (g === 'country') return (ctx.analysis?.countries || []).map((c) => ({ label: `${c.flag} ${term('country', c.name)}`, value: c.value }));
    const cash = ctx.summary?.cash > 0 ? [{ label: t('kpi.cash'), value: ctx.summary.cash }] : []; // Sim-Depot only
    if (g === 'broker') {
      const m = {};
      ctx.positions.forEach((p) => { m[p.broker] = (m[p.broker] || 0) + p.total_value; });
      return [...Object.entries(m).map(([label, value]) => ({ label, value })), ...cash];
    }
    return [...ctx.positions.map((p) => ({ label: p.name, value: p.total_value })), ...cash];
  }, [ctx, opts.groupBy]).sort((a, b) => b.value - a.value);
  if (!slices.length) return <Empty>{t('common.no_positions')}</Empty>;
  return opts.style === 'bars'
    ? <HBars rows={slices.map((s) => ({ ...s, sub: share((s.value / ctx.summary.total_value) * 100) }))} colorByTone={false} />
    : <Donut slices={slices} centerTop={t('common.depot')} centerBottom={compactEur(ctx.summary.total_value)} />;
}

function Movers({ ctx, opts }) {
  const key = opts.metric === 'day' ? 'day_change_percent' : 'profit_loss_percent';
  const rows = [...ctx.positions].sort((a, b) => (b[key] || 0) - (a[key] || 0));
  if (!rows.length) return <Empty>{t('common.no_positions')}</Empty>;
  return (
    <ul className="divide-y divide-slate-800/70">
      {rows.map((p) => (
        <li key={p.id} className="py-2.5 flex items-center gap-3 cursor-pointer hover:bg-slate-800/40 -mx-2 px-2 rounded-lg" onClick={() => ctx.openStock(p)}>
          <div className="min-w-0">
            <div className="truncate text-sm font-medium">{p.name}</div>
            <div className="text-xs text-slate-500">{eur(p.current_price)}</div>
          </div>
          <div className="ml-auto text-right">
            <div className={`text-sm font-semibold tabular-nums ${tone(p[key])}`}>{pct(p[key])}</div>
            <div className={`text-xs tabular-nums ${tone(opts.metric === 'day' ? p.day_change_total : p.profit_loss_amount)}`}>
              {signedEur(opts.metric === 'day' ? p.day_change_total : p.profit_loss_amount)}
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

const MONTH_TABS = [['twr', 'common.return_pct'], ['gain', 'common.gain_eur'], ['realized', 'common.realized'], ['bought', 'costs.BUY'],
  ['sold', 'costs.SELL'], ['taxes', 'costs.taxes'], ['fees', 'costs.fees'], ['table', 'common.table']];
const STANDARD_TABS = ['twr', 'gain', 'realized', 'bought', 'sold', 'table'];
const MAX_TABS = 6;

function MonthlyBars({ ctx, opts, onOpts }) {
  const [activeTab, setActiveTab] = useState(opts.metric || 'twr');
  const months = useMemo(() => calcMonthlyPerformance(ctx.history, ctx.stats?.months), [ctx.history, ctx.stats?.months]);

  if (!months.length) return <Empty>{t('monthly.none')}</Empty>;

  const setMetric = (m) => {
    setActiveTab(m);
    if (m !== 'table' && onOpts) onOpts({ ...opts, metric: m });
  };

  const tabIds = offered(MONTH_TABS.map(([v]) => v), opts.tabs, MAX_TABS, STANDARD_TABS);
  const tab = current(activeTab, tabIds, opts.tabs);
  const metric = tab === 'table' ? current(opts.metric || 'twr', tabIds, opts.tabs) : tab;
  const isTwr = metric === 'twr';
  const isGain = metric === 'gain';
  const isRealized = metric === 'realized';
  const costs = metric === 'fees' || metric === 'taxes';

  const data = months.map((m) => ({
    label: m.label,
    value: m[metric] ?? 0,
  }));

  const chip = (active) =>
    `px-2 py-0.5 rounded-lg text-xs font-medium transition ${
      active ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:bg-slate-800'
    }`;

  return (
    <div>
      <div className="flex flex-wrap items-center gap-1 mb-3">
        {MONTH_TABS.filter(([v]) => tabIds.includes(v)).map(([v, key]) => (
          <button key={v} type="button" className={chip(tab === v)} onClick={() => setMetric(v)}>
            {t(key)}
          </button>
        ))}
      </div>

      {tab === 'table' ? (
        <div className="overflow-x-auto -mx-2 max-h-72 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="text-[10px] text-slate-500 uppercase tracking-wide border-b border-slate-800">
              <tr>
                <th className="py-1.5 px-2 text-left">{t('common.month')}</th>
                <th className="py-1.5 px-2 text-right">{t('common.return')}</th>
                <th className="py-1.5 px-2 text-right">{t('common.gain')}</th>
                <th className="py-1.5 px-2 text-right">{t('common.realized')}</th>
                <th className="py-1.5 px-2 text-right">{t('kpi.depot_value')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {months.map((m) => (
                <tr key={m.month} className="hover:bg-slate-800/40">
                  <td className="py-2 px-2 font-medium text-slate-300">{m.fullLabel || m.label}</td>
                  <td className={`py-2 px-2 text-right tabular-nums font-semibold ${tone(m.twr)}`}>{pct(m.twr)}</td>
                  <td className={`py-2 px-2 text-right tabular-nums ${tone(m.gain)}`}>{signedEur(m.gain)}</td>
                  <td className={`py-2 px-2 text-right tabular-nums ${tone(m.realized)}`}>{signedEur(m.realized)}</td>
                  <td className="py-2 px-2 text-right tabular-nums text-slate-200">{eur(m.endValue)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <BarChart
          data={data}
          colorByTone={isTwr || isGain || isRealized}
          color={costs ? '#fb923c' : metric === 'sold' ? '#a78bfa' : '#38bdf8'}
          format={isTwr ? (v) => share(v, 1) : compactEur}
          tipFormat={isTwr ? (v) => pct(v) : (isGain || isRealized ? signedEur : eur)}
        />
      )}
    </div>
  );
}

const MONTH_COLUMNS = [['return', 'common.return'], ['gain', 'monthly.gain_short'], ['realized', 'common.realized'], ['end_value', 'monthly.end_value'],
  ['bought', 'costs.BUY'], ['sold', 'costs.SELL'], ['days', 'common.days']];

function MonthlyReturnsWidget({ ctx, opts, onOpts }) {
  const [metric, setMetric] = useState(opts.metric || 'twr');
  const months = useMemo(() => calcMonthlyPerformance(ctx.history, ctx.stats?.months), [ctx.history, ctx.stats?.months]);

  if (!months.length) return <Empty>{t('monthly.no_records')}</Empty>;

  const lastPt = ctx.history?.[ctx.history.length - 1];
  const totalReturn = lastPt?.twr ?? 0;
  const totalGain = lastPt?.profit ?? 0;
  const bestMonth = [...months].sort((a, b) => (b.twr || 0) - (a.twr || 0))[0];
  const positiveMonths = months.filter((m) => (m.twr || 0) > 0).length;

  const chartData = months.map((m) => ({
    label: m.label,
    value: metric === 'twr' ? m.twr : m.gain,
  }));

  const isTwr = metric === 'twr';
  const columns = offered(MONTH_COLUMNS.map(([v]) => v), opts.columns);
  const has = (v) => columns.includes(v);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">{t('monthly.total_return')}</div>
          <div className={`text-xl font-bold tabular-nums mt-0.5 ${tone(totalReturn)}`}>{pct(totalReturn)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{months[0]?.label ? t('monthly.since', { month: months[0].label }) : t('monthly.since_start')}</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">{t('kpi.gain')}</div>
          <div className={`text-xl font-bold tabular-nums mt-0.5 ${tone(totalGain)}`}>{signedEur(totalGain)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{t('kpi.no_deposits')}</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">{t('monthly.best')}</div>
          <div className="text-xl font-bold tabular-nums text-emerald-400 mt-0.5">{bestMonth ? pct(bestMonth.twr) : '–'}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{bestMonth?.fullLabel} ({signedEur(bestMonth?.gain)})</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">{t('monthly.winning')}</div>
          <div className="text-xl font-bold tabular-nums text-slate-200 mt-0.5">{positiveMonths} / {months.length}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{t('monthly.positive', { pct: num((positiveMonths / months.length) * 100) })}</div>
        </div>
      </div>

      <div className="p-4 rounded-xl bg-slate-950/40 border border-slate-800">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {isTwr ? t('monthly.return') : t('monthly.gain')}
          </h4>
          <div className="flex gap-1">
            <button
              type="button"
              onClick={() => { setMetric('twr'); if (onOpts) onOpts({ ...opts, metric: 'twr' }); }}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${isTwr ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:bg-slate-800'}`}
            >
              {t('common.return_pct')}
            </button>
            <button
              type="button"
              onClick={() => { setMetric('gain'); if (onOpts) onOpts({ ...opts, metric: 'gain' }); }}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${!isTwr ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:bg-slate-800'}`}
            >
              {t('common.gain_eur')}
            </button>
          </div>
        </div>
        <BarChart
          data={chartData}
          colorByTone={true}
          format={isTwr ? (v) => share(v, 1) : compactEur}
          tipFormat={isTwr ? (v) => pct(v) : signedEur}
          height={180}
        />
      </div>

      <div className="overflow-x-auto -mx-2">
        <table className="w-full text-xs">
          <thead className="text-[10px] text-slate-500 uppercase tracking-wide border-b border-slate-800">
            <tr>
              <th className="py-2 px-2 text-left">{t('common.month')}</th>
              {has('return') && <th className="py-2 px-2 text-right">{t('common.return')}</th>}
              {has('gain') && <th className="py-2 px-2 text-right">{t('monthly.gain_short')}</th>}
              {has('realized') && <th className="py-2 px-2 text-right">{t('common.realized')}</th>}
              {has('end_value') && <th className="py-2 px-2 text-right">{t('monthly.end_value')}</th>}
              {has('bought') && <th className="py-2 px-2 text-right">{t('costs.BUY')}</th>}
              {has('sold') && <th className="py-2 px-2 text-right">{t('costs.SELL')}</th>}
              {has('days') && <th className="py-2 px-2 text-right">{t('common.days')}</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {months.map((m) => (
              <tr key={m.month} className="hover:bg-slate-800/40">
                <td className="py-2.5 px-2 font-medium text-slate-200">{m.fullLabel || m.label}</td>
                {has('return') && <td className={`py-2.5 px-2 text-right tabular-nums font-bold ${tone(m.twr)}`}>{pct(m.twr)}</td>}
                {has('gain') && <td className={`py-2.5 px-2 text-right tabular-nums font-semibold ${tone(m.gain)}`}>{signedEur(m.gain)}</td>}
                {has('realized') && <td className={`py-2.5 px-2 text-right tabular-nums ${tone(m.realized)}`}>{signedEur(m.realized)}</td>}
                {has('end_value') && <td className="py-2.5 px-2 text-right tabular-nums font-medium text-slate-100">{eur(m.endValue)}</td>}
                {has('bought') && <td className="py-2.5 px-2 text-right tabular-nums text-slate-400">{eur(m.bought, 0)}</td>}
                {has('sold') && <td className="py-2.5 px-2 text-right tabular-nums text-slate-400">{eur(m.sold, 0)}</td>}
                {has('days') && <td className="py-2.5 px-2 text-right tabular-nums text-slate-500">{m.days}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const POSITION_COLUMNS = [['shares', 'common.shares'], ['price', 'common.price'], ['day', 'earn.today'], ['value', 'common.value'],
  ['profit', 'widget.col_profit'], ['weight', 'common.weight']];

function PositionsTable({ ctx, opts }) {
  const [sort, setSort] = useState({ key: opts.sort, dir: -1 });
  const rows = useMemo(() => [...ctx.positions].sort((a, b) => ((a[sort.key] > b[sort.key]) - (a[sort.key] < b[sort.key])) * sort.dir || 0), [ctx.positions, sort]);
  const th = (key, label, right = true) => (
    <th className={`py-2 font-medium cursor-pointer hover:text-slate-200 ${right ? 'text-right' : 'text-left'}`} onClick={() => setSort((s) => ({ key, dir: s.key === key ? -s.dir : -1 }))}>
      {label}{sort.key === key ? (sort.dir < 0 ? ' ↓' : ' ↑') : ''}
    </th>
  );
  if (!rows.length) return <Empty>{t('common.no_positions')}</Empty>;
  const columns = offered(POSITION_COLUMNS.map(([v]) => v), opts.columns);
  const has = (v) => columns.includes(v);
  return (
    <div className="overflow-x-auto -mx-2">
      <table className="w-full text-sm">
        <thead className="text-xs text-slate-500 uppercase tracking-wide">
          <tr>{th('name', t('common.position'), false)}{has('shares') && th('shares', t('common.shares'))}{has('price') && th('current_price', t('common.price'))}{has('day') && th('day_change_percent', t('earn.today'))}{has('value') && th('total_value', t('common.value'))}{has('profit') && th('profit_loss_amount', t('widget.col_profit'))}{has('weight') && th('weight', t('common.weight'))}</tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {rows.map((p) => (
            <tr key={p.id} className="hover:bg-slate-800/40 cursor-pointer" onClick={() => ctx.openStock(p)}>
              <td className="py-2.5 px-2">
                <div className="font-medium flex flex-wrap items-center gap-1.5">
                  <span>{p.name}</span>
                  {p.earnings_date && <EarningsBadge dateStr={p.earnings_date} compact />}
                  {(p.next_ex_date || p.next_pay_date) && (
                    <DividendBadge
                      exDate={p.next_ex_date}
                      payDate={p.next_pay_date}
                      daysEx={p.days_until_ex}
                      daysPay={p.days_until_pay}
                      payout={p.dividend_payout}
                      compact
                    />
                  )}
                </div>
                <div className="text-xs text-slate-500">{p.broker}</div>
              </td>
              {has('shares') && <td className="text-right tabular-nums">{num(p.shares, p.shares % 1 ? 3 : 0)}</td>}
              {has('price') && <td className="text-right tabular-nums">{eur(p.current_price)}</td>}
              {has('day') && <td className={`text-right tabular-nums ${tone(p.day_change_percent)}`}>{pct(p.day_change_percent)}</td>}
              {has('value') && <td className="text-right tabular-nums font-medium">{eur(p.total_value)}</td>}
              {has('profit') && <td className={`text-right tabular-nums ${tone(p.profit_loss_amount)}`}>{signedEur(p.profit_loss_amount)}<div className="text-xs">{pct(p.profit_loss_percent)}</div></td>}
              {has('weight') && <td className="text-right tabular-nums pr-2 text-slate-400">{share(p.weight)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TYPES = ['BUY', 'SELL', 'DIVIDEND', 'SPARPLAN'];
const typeLabel = (k) => (TYPES.includes(k) ? t(`costs.${k}`) : k);

function Costs({ ctx }) {
  const st = ctx.stats;
  const sim = ctx.account === 'sim';
  const { data, error } = useData(sim ? null : '/api/costs/yearly');
  const [sel, setSel] = useState('ALL');
  if (!st && ctx.pending?.stats) return <Placeholder h={460}>{t('costs.loading')}</Placeholder>;
  if (!st) return <Empty>{t('common.no_data')}</Empty>;
  if (!sim && !data && !error) return <Placeholder h={460}>{t('costs.loading')}</Placeholder>;
  const perf = ctx.summary.all_time_profit || 0;
  const years = data?.years || [];
  const cur = sel === 'ALL' ? null : years.find((y) => y.year === sel);
  const fees = cur ? cur.fees : st.fees_total, taxes = cur ? cur.taxes : st.taxes_total, total = fees + taxes;
  const byType = cur ? cur.by_type : years.reduce((acc, y) => {
    Object.entries(y.by_type).forEach(([k, v]) => { const a = (acc[k] ||= { fees: 0, taxes: 0, count: 0 }); a.fees += v.fees; a.taxes += v.taxes; a.count += v.count; });
    return acc;
  }, {});
  const maxYear = Math.max(1, ...years.map((y) => y.total));
  return (
    <div className="space-y-4">
      {years.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {['ALL', ...years.map((y) => y.year)].map((k) => (
            <button key={k} onClick={() => setSel(k)}
              className={`px-2.5 py-1 rounded-lg text-xs border ${sel === k ? 'bg-sky-500/20 border-sky-500/50 text-sky-200' : 'border-slate-800 text-slate-400 hover:text-slate-200'}`}>
              {k === 'ALL' ? t('common.total') : k}
            </button>
          ))}
        </div>
      )}
      <div className="grid grid-cols-3 gap-4">
        <Stat label={t('costs.taxes')} value={eur(taxes)} />
        <Stat label={t('costs.fees')} value={eur(fees)} />
        <Stat label={t('common.total')} value={eur(total)} />
      </div>
      {Object.keys(byType).length > 0 && (
        <table className="w-full text-sm">
          <thead><tr className="text-xs text-slate-500 text-right"><th className="text-left font-medium">{t('costs.what_for')}</th><th className="font-medium">{t('common.count')}</th><th className="font-medium">{t('costs.fees')}</th><th className="font-medium">{t('costs.taxes')}</th></tr></thead>
          <tbody>
            {Object.entries(byType).map(([k, v]) => (
              <tr key={k} className="border-t border-slate-800/60 text-right tabular-nums">
                <td className="text-left py-1.5 text-slate-300">{typeLabel(k)}</td>
                <td className="text-slate-400">{v.count}</td><td>{eur(v.fees)}</td><td>{eur(v.taxes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {years.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-xs uppercase tracking-wide text-slate-500">{t('costs.per_year')}</div>
          {years.map((y) => (
            <button key={y.year} onClick={() => setSel(sel === y.year ? 'ALL' : y.year)} className="w-full text-left">
              <div className="flex justify-between gap-2 text-xs text-slate-400"><span>{y.year}</span><span className="tabular-nums text-right">{eur(y.total)} <span className="text-slate-500">{t('costs.split', { taxes: eur(y.taxes), fees: eur(y.fees) })}</span></span></div>
              <div className="flex h-2 rounded bg-slate-800/60 overflow-hidden mt-0.5">
                <div className="bg-rose-400/80" style={{ width: `${(y.taxes / maxYear) * 100}%` }} />
                <div className="bg-amber-400/80" style={{ width: `${(y.fees / maxYear) * 100}%` }} />
              </div>
            </button>
          ))}
          <div className="text-[11px] text-slate-500 flex gap-3"><span><span className="inline-block w-2 h-2 rounded-sm bg-rose-400/80 mr-1" />{t('costs.taxes')}</span><span><span className="inline-block w-2 h-2 rounded-sm bg-amber-400/80 mr-1" />{t('costs.fees')}</span></div>
        </div>
      )}
      {!cur && data?.top?.length > 0 && (
        <div>
          <div className="text-xs uppercase tracking-wide text-slate-500 mb-1">{t('costs.largest')}</div>
          {data.top.slice(0, 5).map((x, i) => (
            <div key={i} className="flex justify-between text-xs py-1 border-t border-slate-800/60">
              <span className="text-slate-300 truncate pr-2">{date(x.date)} · {x.name} <span className="text-slate-500">({typeLabel(String(x.type).toUpperCase())})</span></span>
              <span className="tabular-nums text-slate-400 shrink-0">{x.taxes > 0 ? t('costs.tax_item', { taxes: eur(x.taxes) }) : ''}{x.taxes > 0 && x.fees > 0 ? ' · ' : ''}{x.fees > 0 ? t('costs.fee_item', { fees: eur(x.fees) }) : ''}</span>
            </div>
          ))}
        </div>
      )}
      <p className="text-xs text-slate-500">
        {perf > 0 ? t('costs.of_gain', { turnover: eur(st.turnover, 0), share: share((st.costs_total / (perf + st.costs_total)) * 100) }) : t('costs.no_gain', { turnover: eur(st.turnover, 0) })}
      </p>
    </div>
  );
}

function TradeStats({ ctx }) {
  const st = ctx.stats, sm = ctx.tradeHistory?.summary;
  if (!st && ctx.pending?.stats) return <Placeholder h={448}>{t('stats.loading')}</Placeholder>;
  if (!st || !sm) return <Empty>{t('common.no_data')}</Empty>;
  const win = Math.abs(st.avg_win || 0), loss = Math.abs(st.avg_loss || 0), big = Math.max(win, loss) || 1;
  const pf = Number(st.profit_factor);
  const pfOk = Number.isFinite(pf);
  const tiles = [
    [t('stats.holding'), st.avg_holding_days != null ? <CountUp value={st.avg_holding_days} format={(v) => t('chart.days', { n: Math.round(v) })} /> : '–', null],
    [t('stats.buys_sells'), `${st.buy_count} / ${st.sell_count}`, null],
    [t('stats.best'), st.best_trade ? <span className="text-emerald-400"><CountUp value={st.best_trade.profit} format={(v) => signedEur(v, 0)} /></span> : '–', st.best_trade?.name],
    [t('stats.worst'), st.worst_trade ? <span className="text-rose-400"><CountUp value={st.worst_trade.profit} format={(v) => signedEur(v, 0)} /></span> : '–', st.worst_trade?.name],
  ];
  return (
    <div className="space-y-6">
      <div className="grid gap-6 @md:grid-cols-[auto_1fr] items-center">
        <div className="flex flex-col items-center gap-1.5">
          <Ring value={sm.win_rate || 0} max={100} size={150}
            label={<span className="text-2xl font-semibold tabular-nums"><CountUp value={sm.win_rate || 0} format={(v) => share(v)} /></span>}
            sub={t('kpi.hit_rate')} />
          <div className="text-xs text-slate-500">{t('stats.won_lost', { winning_trades_count: sm.winning_trades_count, losing_trades_count: sm.losing_trades_count })}</div>
        </div>
        <div className="space-y-5 min-w-0">
          <div>
            <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">{t('stats.average')}</div>
            <div className="space-y-2.5">
              {[[t('common.gain'), win, GAIN, st.avg_win], [t('common.loss'), loss, LOSS, st.avg_loss]].map(([l, v, c, raw], i) => (
                <div key={l} className="flex items-center gap-3">
                  <span className="w-14 text-xs text-slate-400">{l}</span>
                  <GrowBar pct={(v / big) * 100} color={c} height={10} delay={200 + i * 150} className="flex-1" />
                  <span className="w-24 text-right text-sm tabular-nums" style={{ color: c }}><CountUp value={raw || 0} format={(x) => signedEur(x, 0)} /></span>
                </div>
              ))}
            </div>
          </div>
          <div>
            <div className="flex items-baseline justify-between mb-1.5">
              <span className="text-xs uppercase tracking-wide text-slate-500">{t('stats.profit_factor')}{' '}<span className="normal-case text-slate-600">{t('stats.profit_factor_note')}</span></span>
              <span className={`text-lg font-semibold tabular-nums ${pfOk ? (pf >= 1 ? 'text-emerald-400' : 'text-rose-400') : 'text-slate-400'}`}>{pfOk ? <CountUp value={pf} format={(v) => num(v, 2)} /> : (st.profit_factor ?? '–')}</span>
            </div>
            <div className="relative">
              <GrowBar pct={pfOk ? Math.min(pf / 3, 1) * 100 : 0} color={pfOk && pf >= 1 ? 'linear-gradient(90deg,#10b981,#34d399)' : 'linear-gradient(90deg,#e11d48,#fb7185)'} height={10} delay={500} />
              <div className="absolute top-[-3px] bottom-[-3px] w-px bg-slate-400/70" style={{ left: '33.3%' }} title={t('stats.break_even_title', { x: num(1, 1) })} />
            </div>
            <div className="flex justify-between text-[10px] text-slate-600 mt-1"><span>0</span><span style={{ marginLeft: '-6%' }}>{t('stats.break_even', { x: num(1, 1) })}</span><span>3+</span></div>
          </div>
        </div>
      </div>
      <div className="grid grid-cols-2 @lg:grid-cols-4 gap-3">
        {tiles.map(([l, v, sub], i) => (
          <Reveal key={l} delay={i * 90} className="rounded-xl border border-slate-800 bg-slate-950/40 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-500">{l}</div>
            <div className="text-lg font-semibold tabular-nums mt-1">{v}</div>
            {sub && <div className="text-[11px] text-slate-500 truncate mt-0.5">{sub}</div>}
          </Reveal>
        ))}
      </div>
    </div>
  );
}

function StrategyWidget({ ctx }) {
  const maxWeight = useMaxWeight();
  const r = useMemo(() => analyzeStrategy(ctx.transactions, ctx.tradeHistory?.closed_trades || [], maxWeight), [ctx.transactions, ctx.tradeHistory, maxWeight, getLang()]);
  if (!r) return <Empty>{t('strategy.too_few')}</Empty>;
  const dot = { good: 'bg-emerald-400', warn: 'bg-amber-400', info: 'bg-sky-400' };
  return (
    <div className="space-y-4">
      <div>
        <span className="inline-block text-xs font-semibold px-2.5 py-1 rounded-full border border-sky-500/30 bg-sky-500/10 text-sky-200">{r.style}</span>
        <p className="text-sm text-slate-300 leading-relaxed mt-2.5">{r.summary}</p>
      </div>
      <ul className="space-y-2">
        {r.findings.map((f, i) => (
          <Reveal as="li" key={i} delay={i * 80} className="flex gap-2 text-sm text-slate-300"><span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${dot[f.tone]}`} />{f.text}</Reveal>
        ))}
      </ul>
      <div>
        <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">{t('strategy.phases')}</div>
        <ul className="space-y-1.5">
          {r.phases.map((p, i) => (
            <Reveal as="li" key={p.range} delay={i * 80} className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2 text-sm">
              <div className="min-w-0 flex-1"><div className="text-slate-200">{p.label}</div><div className="text-[11px] text-slate-500">{p.range} · {t('strategy.buys', { n: p.buys })}, {t('kpi.sales', { n: p.sells })}</div></div>
              {p.closedCount > 0 && <span className={`tabular-nums text-sm ${tone(p.realized)}`}>{signedEur(p.realized, 0)}</span>}
            </Reveal>
          ))}
        </ul>
      </div>
      <p className="text-[11px] text-slate-500">{t('strategy.note')}</p>
    </div>
  );
}

function Activity({ ctx, opts }) {
  const rows = ctx.transactions.slice(0, Number(opts.count));
  if (!rows.length) return <Empty>{t('activity.none')}</Empty>;
  return (
    <ul className="divide-y divide-slate-800/70">
      {rows.map((x) => (
        <li key={x.id} className="py-2.5 flex items-center gap-3">
          <span className={`text-[10px] font-bold px-2 py-1 rounded-md ${x.type === 'BUY' ? 'bg-sky-500/15 text-sky-300' : 'bg-violet-500/15 text-violet-300'}`}>{x.type === 'BUY' ? t('activity.buy') : t('activity.sell')}</span>
          <div className="min-w-0">
            <div className="truncate text-sm">{x.name}</div>
            <div className="text-xs text-slate-500">{t('activity.line', { date: date(x.date), shares: num(x.shares, x.shares % 1 ? 3 : 0), price: eur(x.price) })}</div>
          </div>
          <div className="ml-auto text-sm tabular-nums">{eur(x.total_amount)}</div>
        </li>
      ))}
    </ul>
  );
}

function Dividends({ ctx }) {
  const d = ctx.analytics?.dividends;
  if (!d) return <Empty>{t('common.no_data')}</Empty>;
  const data = (d.monthly_distribution || []).map((m) => ({ label: fmtDate(new Date(2026, m.month - 1, 1), { month: 'short' }), value: m.amount }));
  return (
    <div>
      <div className="grid grid-cols-2 gap-4 mb-3">
        <Stat label={t('div.per_year')} value={eur(d.annual_dividend_income)} />
        <Stat label={t('common.return')} value={share(d.portfolio_dividend_yield)} />
      </div>
      <BarChart data={data} colorByTone={false} color="#fbbf24" height={170} />
    </div>
  );
}

function Risk({ ctx }) {
  const pos = ctx.positions, total = ctx.summary.total_value;
  if (!pos.length || !total) return <Empty>{t('common.no_positions')}</Empty>;
  const w = pos.map((p) => p.total_value / total).sort((a, b) => b - a);
  const hhi = w.reduce((s, x) => s + x * x, 0);
  const eff = 1 / hhi;
  const top1 = w[0] * 100, top3 = w.slice(0, 3).reduce((s, x) => s + x, 0) * 100;
  const usa = (ctx.analysis?.countries || []).find((c) => c.name === 'USA');
  const level = top1 > 40 || eff < 3 ? [t('risk.high'), 'text-rose-400'] : top1 > 25 || eff < 5 ? [t('risk.medium'), 'text-amber-400'] : [t('risk.low'), 'text-emerald-400'];
  const topSector = ctx.analysis?.sectors?.[0];
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <Ring value={Math.min(eff, 10)} max={10} label={num(eff, 1)} sub={t('risk.effective')} size={110} />
        <div>
          <div className="text-xs uppercase tracking-wide text-slate-500">{t('risk.concentration')}</div>
          <div className={`text-2xl font-semibold ${level[1]}`}>{level[0]}</div>
        </div>
      </div>
      <HBars colorByTone={false} format={(v) => share(v)} max={100} rows={[
        { label: t('risk.largest'), value: top1 },
        { label: t('risk.top3'), value: top3 },
        ...(topSector ? [{ label: t('risk.top_sector', { x: term('sector', topSector.name) }), value: topSector.percent }] : []),
        ...(usa ? [{ label: t('risk.usa'), value: usa.value / total * 100 }] : []),
      ]} />
    </div>
  );
}

function StockPnl({ ctx }) {
  const rows = (ctx.stats?.stocks || []).map((s) => ({ label: s.name, value: s.profit, sub: `${s.trades}×` }));
  return <HBars rows={rows} />;
}

function Goal({ ctx, opts }) {
  const target = Number(opts.target) || 0;
  const v = ctx.summary.total_value;
  const missing = Math.max(0, target - v);
  return (
    <div className="flex items-center gap-6">
      <Ring value={v} max={target} label={share(target ? Math.min(100, (v / target) * 100) : 0)} sub={t('goal.of')} />
      <div className="space-y-2">
        <Stat label={t('goal.goal')} value={eur(target, 0)} />
        <Stat label={t('goal.missing')} value={eur(missing, 0)} />
      </div>
    </div>
  );
}

/* ---------- comparison with other investments ---------- */

const CMP_RANGES = [['1M', 'range_btn.1M'], ['3M', 'range_btn.3M'], ['6M', 'range_btn.6M'], ['YTD', 'range_btn.YTD'], ['1Y', 'period.1Y'],
  ['2Y', 'range_btn.2Y'], ['3Y', 'range_btn.3Y'], ['5Y', 'range_btn.5Y'], ['MAX', 'period.start']];
const CMP_STANDARD = ['3M', '6M', 'YTD', '1Y', 'MAX'];
const MAX_CMP = 7;

/** What the own depot made in the range, from its history; null if there is too little of it. */
function ownWindow(history, range) {
  const pts = sliceRange(history || [], { range });
  if (pts.length < 2) return null;
  const first = pts[0], last = pts[pts.length - 1];
  const begin = first === history[0];
  const baseTwr = begin ? 0 : first.twr, baseProfit = begin ? 0 : first.profit;
  const net = (p) => (p.net_invested != null ? p.net_invested : (p.cost || p.value || 0));
  const capital = begin ? net(last) : Math.max(0, (first.value || 0) + (net(last) - net(first)));
  return {
    from: first.date.slice(0, 10), to: last.date.slice(0, 10),
    ret: ((1 + last.twr / 100) / (1 + baseTwr / 100) - 1) * 100,
    gain: last.profit - baseProfit, capital,
  };
}

/** [key, loader] of the alternatives over the same period, for the cache. */
export function compareRequest(history, range, list) {
  const own = ownWindow(history, CMP_RANGES.some(([v]) => v === range) ? range : 'MAX');
  if (!own || !list) return null;
  const items = shownItems(list);
  const which = JSON.stringify(items.map((i) => [i.id, i.name, i.hint, i.group, i.source]));
  return [`cmp:${own.from}:${own.to}:${which}`, () => compareReturns(own.from, own.to, items)];
}

function CompareWidget({ ctx, opts, onOpts }) {
  const [localRange, setLocalRange] = useState(opts.range); // the phone view renders this card without onOpts
  const set = (patch) => { if (patch.range) setLocalRange(patch.range); if (onOpts) onOpts({ ...opts, ...patch }); };
  const ids = offered(CMP_RANGES.map(([v]) => v), opts.ranges, MAX_CMP, CMP_STANDARD);
  const wanted = current(onOpts ? opts.range : localRange, ids, opts.ranges);
  const range = CMP_RANGES.some(([v]) => v === wanted) ? wanted : 'MAX';
  const own = useMemo(() => ownWindow(ctx.history, range), [ctx.history, range]);
  const list = useComparisons();
  const request = compareRequest(ctx.history, range, list);
  const { data: rows, error } = useData(request?.[0], request?.[1]);
  const failed = !!error && !rows;

  if (!own && ctx.pending?.history) return <Placeholder h={512}>{t('compare.loading_history')}</Placeholder>;
  if (!own) return <Empty>{t('compare.too_little')}</Empty>;
  const ok = (rows || []).filter((r) => r.ret != null);
  const all = [...ok.map((r) => ({ ...r, eur: own.capital * r.ret / 100 })), { id: 'me', label: ctx.book === 'live' ? t('compare.my_live') : ctx.account === 'sim' ? t('compare.my_sim') : t('account.your_depot'), me: true, ret: own.ret, eur: own.gain }]
    .sort((a, b) => b.ret - a.ret);
  const rank = all.findIndex((r) => r.me) + 1;
  const maxAbs = Math.max(1, ...all.map((r) => Math.abs(r.ret)));
  const beaten = all.length - rank;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex gap-6 flex-wrap">
          <Stat label={range === 'MAX' ? t('compare.gain_total') : t('compare.gain_period')} value={<span className={tone(own.gain)}>{signedEur(own.gain)}</span>}
            sub={<span className="text-slate-500">{own.capital > 0 && <><span className={tone(own.gain)}>{pct((own.gain / own.capital) * 100)}</span> {t('compare.on_capital', { capital: eur(own.capital, 0) })} · </>}{t('kpi.no_deposits')} · {date(own.from)} – {date(own.to)}</span>} />
          <Stat label={t('compare.rank')} value={rows ? t('compare.rank_of', { rank, length: all.length }) : '–'} sub={<span className="text-slate-500">{rows ? t('compare.beaten', { n: beaten }) : t('compare.calculating')}</span>} />
        </div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{CMP_RANGES.filter(([v]) => ids.includes(v)).map(([v, l]) => <button key={v} className={chip(range === v)} onClick={() => set({ range: v })}>{t(l)}</button>)}<ManageComparisons /></div>
      </div>
      {!rows && !failed && <Placeholder h={384}>{t('compare.loading')}</Placeholder>}
      {failed && <Placeholder h={384} pending={false}>{t('compare.failed')}</Placeholder>}
      {rows && (
        <div className="space-y-1.5 max-h-96 overflow-y-auto pr-1">
          {all.map((r) => (
            <div key={r.id} className={`rounded-lg px-2.5 py-1.5 ${r.me ? 'bg-sky-500/10 ring-1 ring-sky-500/40' : ''}`}>
              <div className="flex items-baseline gap-2 text-sm">
                <span className={`font-medium ${r.me ? 'text-sky-200' : 'text-slate-200'}`}>{r.me ? r.label : preset(`cmp.${r.id}`, r.label)}</span>
                <span className="text-[11px] text-slate-500 truncate hidden @xl:inline">{r.me ? t('compare.me_note') : [t(`cmp_group.${r.group}`), tx(r.note)].filter(Boolean).join(' · ')}</span>
                <span className={`ml-auto tabular-nums font-semibold ${tone(r.ret)}`}>{pct(r.ret)}</span>
                <span className="tabular-nums text-xs text-slate-400 w-24 text-right">{signedEur(r.eur, 0)}</span>
              </div>
              <div className="h-1.5 rounded bg-slate-800 mt-1 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Math.max(2, (Math.abs(r.ret) / maxAbs) * 100)}%`, background: r.me ? '#38bdf8' : r.ret >= 0 ? GAIN : LOSS, opacity: r.me ? 1 : 0.6 }} />
              </div>
            </div>
          ))}
          {rows.filter((r) => r.ret == null).length > 0 && (
            <p className="text-[11px] text-slate-500">{t('compare.unavailable', { x: rows.filter((r) => r.ret == null).map((r) => preset(`cmp.${r.id}`, r.label)).join(', ') })}</p>
          )}
        </div>
      )}
      <Explain>
        <b className="text-slate-400">{t('compare.explain_title')}</b>{' '}{t('compare.explain_pct')}<br />
        {t('compare.explain_eur', { capital: eur(own.capital, 0) })}
      </Explain>
    </div>
  );
}

/* ---------- positions compared with each other (equal weighting) ---------- */

const securityOf = (p) => (p.isin && !p.isin.includes('_') ? p.isin : p.symbol || p.name);

/** [key, loader] of the comparison of the positions, for the cache. */
export function positionRequest(positions, range) {
  if (!positions?.length) return null;
  const r = PERIODS.some((x) => x.v === range) ? range : '1W';
  return [`pos:${r}:${positions.map((p) => `${securityOf(p)}@${p.broker}`).join(',')}`, () => comparePositions(positions, r)];
}

const POS_STANDARD = ['1D', '1W', '2W', '1M', '3M', '6M', 'YTD', '1Y'];
const MAX_POS = 8;

function PositionCompareWidget({ ctx, opts, onOpts }) {
  const [localRange, setLocalRange] = useState(opts.range);
  const ids = offered(PERIODS.map((x) => x.v), opts.ranges, MAX_POS, POS_STANDARD);
  const wanted = current(onOpts ? opts.range : localRange, ids, opts.ranges);
  const range = PERIODS.some((x) => x.v === wanted) ? wanted : '1W';
  const set = (r) => { setLocalRange(r); if (onOpts) onOpts({ ...opts, range: r }); };
  const request = positionRequest(ctx.positions, range);
  const { data: rows, error } = useData(request?.[0], request?.[1]);
  const failed = !!error && !rows;
  const height = new Set(ctx.positions.map(securityOf)).size * 48 - 6; // one row per security

  if (!ctx.positions.length) return <Empty>{t('common.no_positions')}</Empty>;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const ok = (rows || []).filter((r) => r.ret != null);
  const maxAbs = Math.max(1, ...ok.map((r) => Math.abs(r.ret)));
  const avg = ok.length ? ok.reduce((s, r) => s + r.ret, 0) / ok.length : null;
  const best = ok[0], worst = ok[ok.length - 1];
  const period = ok.length ? `${date(ok[0].from)} – ${date(ok[0].to)}` : '';

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex gap-6 flex-wrap">
          <Stat label={t('poscmp.average')} value={<span className={tone(avg)}>{avg != null ? pct(avg) : '–'}</span>} sub={<span className="text-slate-500">{period || (failed ? t('poscmp.no_prices') : t('compare.calculating'))}</span>} />
          {(!rows ? ctx.positions.length > 1 : ok.length > 1) && <Stat label={t('poscmp.best_worst')} value={best ? <><span className={tone(best.ret)}>{pct(best.ret)}</span> <span className="text-slate-600">/</span> <span className={tone(worst.ret)}>{pct(worst.ret)}</span></> : '–'} sub={<span className="text-slate-500 truncate">{best ? best.name : '\u00a0'}</span>} />}
        </div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{ids.map((v) => <button key={v} className={chip(range === v)} onClick={() => set(v)}>{t(`period.${v}`)}</button>)}</div>
      </div>
      {!rows && !failed && <Placeholder h={height}>{t('poscmp.loading')}</Placeholder>}
      {failed && <Placeholder h={height} pending={false}>{t('poscmp.failed')}</Placeholder>}
      {rows && (
        <div className="space-y-1.5">
          {ok.map((r, i) => (
            <div key={r.key} className="rounded-lg px-2.5 py-1.5 cursor-pointer hover:bg-slate-800/40" onClick={() => ctx.openStock(r.p)}>
              <div className="flex items-baseline gap-2 text-sm">
                <span className="text-xs text-slate-600 tabular-nums w-5">{i + 1}.</span>
                <span className="font-medium text-slate-200 truncate">{r.name}</span>
                {r.partial && <span className="text-[11px] text-slate-500 hidden sm:inline">{t('cmp.data_from', { from: date(r.from) })}</span>}
                <span className={`ml-auto tabular-nums font-semibold ${tone(r.ret)}`}>{pct(r.ret)}</span>
              </div>
              <div className="h-1.5 rounded bg-slate-800 mt-1 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Math.max(2, (Math.abs(r.ret) / maxAbs) * 100)}%`, background: r.ret >= 0 ? GAIN : LOSS, opacity: 0.7 }} />
              </div>
            </div>
          ))}
          {rows.some((r) => r.ret == null) && <p className="text-[11px] text-slate-500">{t('compare.unavailable', { x: rows.filter((r) => r.ret == null).map((r) => r.name).join(', ') })}</p>}
        </div>
      )}
      <Explain>
        {t('poscmp.explain')}
      </Explain>
    </div>
  );
}

/* ---------- real money vs. AI agent vs. rule depot ---------- */

const DEPOT_STANDARD = ['1W', '2W', '1M', '3M', 'SIM'];
const MAX_DEPOT = 5; // one row on the phone
const DEPOT_RANGES = ['1W', '2W', '1M', '3M', '6M', '1Y', 'SIM'].map((v) => [v, `period.${v}`]);   // short ones for the phone: period_short.<v>

/** One card for all comparisons: against the AI agent, the rules and the index, or against other investments. */
function DepotCompareWidget({ ctx, opts, onOpts }) {
  const [localView, setLocalView] = useState(opts.view);
  const list = useComparisons();
  const view = (onOpts ? opts.view : localView) === 'assets' ? 'assets' : 'depots';
  const set = (v) => { setLocalView(v); if (onOpts) onOpts({ ...opts, view: v }); };
  if (!list) return <Placeholder h={opts.compact ? 170 : 516}>{t('depots.loading')}</Placeholder>;
  // without a simulation there are no other depots: only the comparisons with other investments
  const assets = <CompareWidget ctx={ctx} opts={{ range: opts.assetRange || 'MAX' }} onOpts={onOpts && ((o) => onOpts({ ...opts, assetRange: o.range }))} />;
  if (!list.classic && !Object.values(list.books || {}).some(Boolean)) return assets;
  if (opts.compact) return <DepotsCompared ctx={ctx} opts={opts} onOpts={onOpts} />;
  return (
    <div>
      <div className="flex gap-1 p-1 mb-3 rounded-xl bg-slate-950/50 border border-slate-800 w-fit">
        {[['depots', t('depots.depots')], ['assets', t('depots.assets')]].map(([v, l]) => (
          <button key={v} onClick={() => set(v)} className={`px-3 py-1 rounded-lg text-xs transition ${view === v ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'}`}>{l}</button>
        ))}
      </div>
      {view === 'assets' ? assets : <DepotsCompared ctx={ctx} opts={opts} onOpts={onOpts} />}
    </div>
  );
}

/** The depots every start asks for (the live one is added once it has a run). */
export const DEPOT_KEYS = askedDepots().map((d) => d.url);
const NO_POINTS = [];

function DepotsCompared({ ctx, opts, onOpts }) {
  const [localRange, setLocalRange] = useState(opts.range);
  const cur = onOpts ? opts.range : localRange;
  const ids = offered(DEPOT_RANGES.map(([v]) => v), opts.ranges, MAX_DEPOT, DEPOT_STANDARD);
  const wanted = current(cur, ids, opts.ranges);
  const range = DEPOT_RANGES.some(([v]) => v === wanted) ? wanted : 'SIM';
  const buttons = DEPOT_RANGES.filter(([v]) => ids.includes(v));
  const set = (r) => { setLocalRange(r); if (onOpts) onOpts({ ...opts, range: r }); };
  const list = useComparisons();
  const marks = useDepotMarks();
  const asked = askedDepots(list?.books);
  const answers = useMany(asked.map((d) => d.url));
  const own = ctx.account === 'real' && ctx.history?.length ? ctx.history : null;
  // shown once every depot has answered (a failed one stays out), so the common period does not jump
  const ready = asked.every((d, i) => (d.id === 'real' && own) || answers[i].data !== undefined || answers[i].error);
  const loaded = answers.map((a) => a.data);

  const series = useMemo(() => {
    if (!ready) return null;
    const entries = asked.map((d, i) => ({ id: d.id, points: d.id === 'real' ? own || loaded[i]?.points || NO_POINTS : loaded[i]?.history?.points || NO_POINTS }));
    const res = compareDepots(entries, range);
    if (!res) return { empty: true };
    const items = res.rows.map((row) => {
      const d = asked.find((x) => x.id === row.id);
      return { ...d, label: t(d.label), sub: t(d.sub), r: row.r };
    });
    if (res.index) {
      const name = indexName(loaded[asked.findIndex((d) => d.id === res.index.source)]?.compare?.benchmark?.name);
      items.push({ id: 'msci', label: name, sub: t('depots.index_sub'), r: res.index.r, cls: 'border-slate-700 bg-slate-800/40', text: 'text-slate-200', barColor: '#94a3b8' });
    }
    return { from: res.from, items };
  }, [ready, own, range, ...loaded]); // eslint-disable-line react-hooks/exhaustive-deps
  const tag = (id) => id !== 'msci' && <KindTag kind={kindOf(marks, id)} />;

  const BASE_CAPITAL = 10000;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const vals = (series?.items || []).map((i) => i.r?.ret).filter((v) => v != null);
  const best = vals.length > 1 ? Math.max(...vals) : null;
  const showBest = best != null && vals.filter((v) => Math.abs(v - best) < 0.005).length === 1;
  const maxAbs = Math.max(1, ...vals.map((v) => Math.abs(v)));

  const realItem = series?.items?.find((i) => i.id === 'real');
  const kiItem = series?.items?.find((i) => i.id === 'ki');
  const realRet = realItem?.r?.ret;
  const kiRet = kiItem?.r?.ret;
  const hasHeadToHead = realRet != null && kiRet != null;
  const headDiff = hasHeadToHead ? kiRet - realRet : null;
  const headEur = headDiff != null ? (BASE_CAPITAL * headDiff) / 100 : null;

  // small screen: one line per depot instead of the cards
  if (opts.compact) {
    return (
      <div>
        <p className="text-xs text-slate-500">{series?.from ? t('depots.return_from', { date: date(series.from) }) : t('common.return')}</p>
        <div className="flex gap-1 my-2 -mx-1">{buttons.map(([v]) => <button key={v} aria-pressed={range === v} className={`${chip(range === v)} flex-1 py-2 !px-1 whitespace-nowrap`} onClick={() => set(v)}>{t(`period_short.${v}`)}</button>)}</div>
        {!series && <Placeholder h={170}>{t('depots.loading')}</Placeholder>}
        {series?.empty && <Empty>{t('compare.too_little')}</Empty>}
        <ul className="space-y-2.5">
          {(series?.items || []).map((i) => {
            const ret = i.r?.ret;
            return (
              <li key={i.id}>
                <div className="flex justify-between gap-2 text-sm"><span className="flex items-center gap-1.5 min-w-0"><span className={`truncate ${i.text}`}>{i.label}</span>{tag(i.id)}</span><span className={`tabular-nums font-medium ${tone(ret)}`}>{ret != null ? pct(ret) : t('depots.too_little')}</span></div>
                <div className="h-1.5 rounded-full bg-slate-800/80 mt-1 overflow-hidden"><div className="h-full rounded-full" style={{ width: ret == null ? 0 : `${Math.max(2, (Math.abs(ret) / maxAbs) * 100)}%`, backgroundColor: ret < 0 ? '#fb7185' : i.barColor }} /></div>
              </li>
            );
          })}
        </ul>
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <p className="text-xs text-slate-500">{t('depots.return_note')}{series?.from ? ` · ${t('depots.from', { date: date(series.from) })}` : ''}</p>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{buttons.map(([v, l]) => <button key={v} className={chip(range === v)} onClick={() => set(v)}>{t(l)}</button>)}</div>
      </div>
      {!series && <Placeholder h={467}>{t('depots.loading')}</Placeholder>}
      {series?.empty && <Empty>{t('compare.too_little')}</Empty>}

      {hasHeadToHead && (
        <div className={`mb-3 p-3 rounded-xl border flex flex-col @2xl:flex-row @2xl:items-center justify-between gap-2 ${
          headDiff > 0.05
            ? 'border-amber-500/30 bg-amber-500/[0.08] text-amber-200'
            : headDiff < -0.05
            ? 'border-sky-500/30 bg-sky-500/[0.08] text-sky-200'
            : 'border-slate-700 bg-slate-800/40 text-slate-300'
        }`}>
          <div className="flex items-center gap-2.5 min-w-0">
            {headDiff > 0.05 ? <Bot size={18} className="shrink-0 text-amber-300" /> : headDiff < -0.05 ? <Trophy size={18} className="shrink-0 text-sky-300" /> : <Scale size={18} className="shrink-0 text-slate-400" />}
            <div>
              <span className="font-semibold text-sm">
                {headDiff > 0.05
                  ? t('depots.ai_ahead', { headDiff: pct(headDiff) })
                  : headDiff < -0.05
                  ? t('depots.you_ahead', { x: pct(-headDiff) })
                  : t('depots.level', { headDiff: num(Math.abs(headDiff), 2) })}
              </span>
              <span className="block text-xs opacity-80">
                {t('depots.each', { eur: eur(BASE_CAPITAL, 0) })} {headDiff > 0.05 ? t('depots.ai_more', { headEur: signedEur(headEur, 0) }) : headDiff < -0.05 ? t('depots.you_more', { x: signedEur(-headEur, 0) }) : t('depots.same')}
              </span>
            </div>
          </div>
          <div className="hidden @2xl:block text-xs text-right shrink-0 font-medium tabular-nums opacity-90">
            {pct(kiRet)} <span className="opacity-60">{t('depots.ai_paren')}</span>{' '}{t('depots.vs', { realRet: pct(realRet) })} <span className="opacity-60">{t('depots.you_paren')}</span>
          </div>
        </div>
      )}

      {series?.items && (
        <div className="grid grid-cols-2 @2xl:grid-cols-[repeat(auto-fit,minmax(9.5rem,1fr))] gap-2">
          {series.items.map((i) => {
            const ret = i.r?.ret;
            const normProfit = ret != null ? (BASE_CAPITAL * ret) / 100 : null;
            const normEnd = ret != null ? BASE_CAPITAL + normProfit : null;
            return (
              <div key={i.id} className={`rounded-xl border p-3 flex flex-col justify-between ${i.cls} ${(ctx.account === 'real' ? 'real' : ctx.book) === i.id ? 'ring-1 ring-white/20' : ''}`}>
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className={`text-xs font-semibold ${i.text}`}>{i.label}</span>
                    {tag(i.id)}
                    {showBest && ret === best && <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-white font-medium">{t('depots.leading')}</span>}
                  </div>
                  <div className={`text-2xl font-bold tabular-nums mt-1 ${tone(ret)}`}>{ret != null ? pct(ret) : '–'}</div>
                  <div className="text-[11px] text-slate-400 truncate mt-0.5">{i.r ? i.sub : t('depots.period_too_little')}</div>
                </div>

                {normEnd != null && (
                  <div className="mt-3 pt-2 border-t border-white/5">
                    <div className="text-[11px] text-slate-400 flex items-center justify-between">
                      <span>{t('depots.out_of', { BASE_CAPITAL: eur(BASE_CAPITAL, 0) })}</span>
                      <span className={`font-semibold tabular-nums ${tone(normProfit)}`}>
                        {eur(normEnd, 0)} <span className="font-normal text-[10px]">({signedEur(normProfit, 0)})</span>
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-800/80 mt-1.5 overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${Math.max(4, (Math.abs(ret) / maxAbs) * 100)}%`,
                          backgroundColor: i.barColor,
                          opacity: ret < 0 ? 0.6 : 1,
                        }}
                      />
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <Explain>{t('depots.explain')}</Explain>
    </div>
  );
}

const BROKER_MODES = [['eur', 'brokers.eur'], ['pct', 'brokers.pct']];

/** Profit of each broker since its first booking, in euros or as return without deposits. */
function BrokerCompare({ opts, onOpts }) {
  const { data, error } = useData('/api/portfolio/history/brokers');
  const [localMode, setLocalMode] = useState(opts.mode);
  const mode = (onOpts ? opts.mode : localMode) === 'pct' ? 'pct' : 'eur';
  const set = (v) => { setLocalMode(v); onOpts?.({ ...opts, mode: v }); };
  const brokers = data?.brokers;
  const rows = useMemo(() => {
    const byDate = {};
    (brokers || []).forEach((b, i) => b.points.forEach((p) => {
      (byDate[p.date] ||= { date: p.date })[`b${i}`] = mode === 'pct' ? p.twr : p.profit;
    }));
    return Object.values(byDate).sort((a, b) => a.date.localeCompare(b.date));
  }, [brokers, mode]);
  if (!brokers) return error ? <Empty>{t('brokers.unavailable')}</Empty> : <Placeholder h={330}>{t('depots.loading')}</Placeholder>;
  if (!brokers.length) return <Empty>{t('chart.too_little')}</Empty>;
  const fmt = mode === 'pct' ? pct : signedEur;
  const color = (i) => PALETTE[i % PALETTE.length];
  return (
    <div>
      <div className="flex gap-1 mb-3">
        {BROKER_MODES.map(([v, key]) => <button key={v} aria-pressed={mode === v} onClick={() => set(v)} className={`px-2.5 py-1 rounded-lg text-xs transition ${mode === v ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`}>{t(key)}</button>)}
      </div>
      <div className="flex flex-wrap gap-x-8 gap-y-2 mb-3">
        {brokers.map((b, i) => {
          const last = b.points[b.points.length - 1];
          return (
            <div key={b.broker}>
              <div className="flex items-center gap-1.5 text-xs uppercase tracking-wide text-slate-500"><span className="w-2 h-2 rounded-full" style={{ backgroundColor: color(i) }} />{b.broker}</div>
              <div className={`text-xl font-semibold tabular-nums mt-0.5 ${tone(last.profit)}`}>{signedEur(last.profit)}</div>
              <div className="text-xs mt-0.5"><span className={tone(last.twr)}>{pct(last.twr)}</span> <span className="text-slate-500">{t('depots.from', { date: date(b.points[0].date) })}</span></div>
            </div>
          );
        })}
      </div>
      <LineChart data={rows} series={brokers.map((b, i) => ({ key: `b${i}`, label: b.broker, color: color(i), pct: mode === 'pct', tipFormat: fmt }))}
        xFormat={shortDate} yFormat={mode === 'pct' ? (v) => pct(v) : compactEur} tipFormat={fmt} zeroLine rangeMeasure={false} />
      <Explain>{t('brokers.explain')}</Explain>
    </div>
  );
}

/* ---------- registry ---------- */

const sel = (key, label, options) => ({ key, get label() { return t(label); }, type: 'select', options });   // label: text key

const standardOf = (items, standard) => items.map((x) => ({ v: x.v, l: x.l, std: standard.includes(x.v) }));

/** A setting that chooses what the card offers, see cardChoices.js. `items` give { v, l, std }, std: false = not offered at first. */
const multi = (key, label, items, more) => ({ key, type: 'multi', get label() { return t(label); }, items, ...more });

export const WIDGETS = {
  kpis: { get title() { return t('widget.kpis'); }, get desc() { return t('widget.kpis_desc'); }, icon: Wallet, span: 4, Comp: Kpis, bare: true,
    options: [sel('layout', 'widget.look', [{ v: 'compact', get l() { return t('widget.compact'); } }, { v: 'large', get l() { return t('widget.large'); } }]), multi('figures', 'widget.figures', (ctx) => kpiItems(ctx).map((i) => ({ v: i.id, l: i.label, std: i.std })), { max: MAX_FIGURES })], defaults: { layout: 'compact' } },
  value_chart: { get title() { return t('widget.value_chart'); }, get desc() { return t('widget.value_chart_desc'); }, icon: LineIcon, span: 4, Comp: ValueChart,
    options: [multi('lines', 'chart.benchmark', (ctx, list) => getAvailableBenchmarks(ctx, list).map((b) => ({ v: b.id, l: b.label, std: b.std })), { max: MAX_LINES, comparisons: true }),
      multi('ranges', 'widget.periods', () => RANGE_BTNS.map((v) => ({ v, l: t(`range_btn.${v}`), std: STANDARD_RANGES.includes(v) })), { max: MAX_RANGES, active: 'range' }),
      multi('modes', 'widget.views', () => MODE_BTNS.map(([v, key]) => ({ v, l: t(key), std: STANDARD_MODES.includes(v) })), { active: 'mode' }),
      { key: 'showCost', get label() { return t('widget.show_cost'); }, type: 'toggle' }],
    defaults: { range: '3M', mode: 'gain', showCost: true, from: '', to: '' } },
  compare: { get title() { return t('widget.compare'); }, get desc() { return t('widget.compare_desc'); }, icon: Scale, span: 4, Comp: CompareWidget,
    options: [multi('ranges', 'widget.periods', () => standardOf(choices(CMP_RANGES), CMP_STANDARD), { max: MAX_CMP, active: 'range' })], defaults: { range: 'MAX' } },
  depot_compare: { get title() { return t('phone.compare'); }, get desc() { return t('widget.depot_compare_desc'); }, icon: Scale, span: 1, Comp: DepotCompareWidget,
    options: [multi('ranges', 'widget.periods', () => standardOf(choices(DEPOT_RANGES), DEPOT_STANDARD), { max: MAX_DEPOT, active: 'range' })], defaults: { range: 'SIM', view: 'depots' } },
  broker_compare: { get title() { return t('widget.broker_compare'); }, get desc() { return t('widget.broker_compare_desc'); }, icon: Scale, span: 4, Comp: BrokerCompare,
    options: [sel('mode', 'widget.look', BROKER_MODES.map(([v, key]) => ({ v, get l() { return t(key); } })))], defaults: { mode: 'eur' }, realOnly: true },
  positions_glance: { get title() { return t('widget.positions_glance'); }, get desc() { return t('widget.positions_glance_desc'); }, icon: Table2, span: 2, Comp: PositionsGlance, options: [], defaults: {} },
  upcoming: { get title() { return t('widget.upcoming'); }, get desc() { return t('widget.upcoming_desc'); }, icon: CalendarDays, span: 1, Comp: Upcoming, options: [], defaults: {} },
  latest: { get title() { return t('widget.latest'); }, get simTitle() { return t('widget.latest_round'); }, get liveTitle() { return t('widget.latest_round'); }, get desc() { return t('widget.latest_desc'); }, icon: History, span: 1, Comp: LatestWidget, options: [], defaults: {} },
  position_compare: { get title() { return t('widget.position_compare'); }, get desc() { return t('widget.position_compare_desc'); }, icon: Scale, span: 4, Comp: PositionCompareWidget,
    options: [multi('ranges', 'widget.periods', () => standardOf(choices(PERIODS.map(({ v }) => [v, `period.${v}`])), POS_STANDARD), { max: MAX_POS, active: 'range' })], defaults: { range: '1W' } },
  allocation: { get title() { return t('widget.allocation'); }, get desc() { return t('widget.allocation_desc'); }, icon: PieChart, span: 2, Comp: Allocation,
    options: [sel('groupBy', 'widget.group_by', [{ v: 'position', get l() { return t('common.position'); } }, { v: 'sector', get l() { return t('common.sector'); } }, { v: 'country', get l() { return t('common.country'); } }, { v: 'broker', get l() { return t('common.broker'); } }]), sel('style', 'widget.chart', [{ v: 'donut', get l() { return t('widget.donut'); } }, { v: 'bars', get l() { return t('widget.bars'); } }])],
    defaults: { groupBy: 'position', style: 'donut' } },
  movers: { get title() { return t('widget.movers'); }, get desc() { return t('widget.movers_desc'); }, icon: Flame, span: 2, Comp: Movers,
    options: [sel('metric', 'widget.sorting', [{ v: 'day', get l() { return t('earn.today'); } }, { v: 'total', get l() { return t('widget.since_buy'); } }])], defaults: { metric: 'day' } },
  monthly: { get title() { return t('widget.monthly'); }, get desc() { return t('widget.monthly_desc'); }, icon: CalendarDays, span: 2, Comp: MonthlyBars,
    options: [multi('tabs', 'widget.views', () => choices(MONTH_TABS).map((x) => ({ v: x.v, l: x.l, std: STANDARD_TABS.includes(x.v) })), { max: MAX_TABS, active: 'metric' })], defaults: { metric: 'twr' } },
  monthly_returns: { get title() { return t('widget.monthly_returns'); }, get desc() { return t('widget.monthly_returns_desc'); }, icon: CalendarDays, span: 4, Comp: MonthlyReturnsWidget,
    options: [multi('columns', 'widget.columns', () => choices(MONTH_COLUMNS))], defaults: { metric: 'twr' } },
  positions: { get title() { return t('tab.positions'); }, get desc() { return t('widget.positions_desc'); }, icon: Table2, span: 4, Comp: PositionsTable,
    options: [sel('sort', 'widget.default_sort', [{ v: 'total_value', get l() { return t('common.value'); } }, { v: 'profit_loss_percent', get l() { return t('common.return'); } }, { v: 'day_change_percent', get l() { return t('earn.today'); } }, { v: 'earnings_date', get l() { return t('widget.earnings_short'); } }, { v: 'name', get l() { return t('common.name'); } }]), multi('columns', 'widget.columns', () => choices(POSITION_COLUMNS))], defaults: { sort: 'total_value' } },
  stock_pnl: { get title() { return t('widget.stock_pnl'); }, get desc() { return t('widget.stock_pnl_desc'); }, icon: Trophy, span: 2, Comp: StockPnl, options: [], defaults: {} },
  trade_stats: { get title() { return t('widget.trade_stats'); }, get desc() { return t('widget.trade_stats_desc'); }, icon: Gauge, span: 2, Comp: TradeStats, options: [], defaults: {} },
  costs: { get title() { return t('widget.costs'); }, get desc() { return t('widget.costs_desc'); }, icon: Receipt, span: 2, Comp: Costs, options: [], defaults: {} },
  dividends: { get title() { return t('costs.DIVIDEND'); }, get desc() { return t('widget.dividends_desc'); }, icon: Coins, span: 2, Comp: Dividends, options: [], defaults: {}, realOnly: true },
  risk: { get title() { return t('widget.risk'); }, get desc() { return t('widget.risk_desc'); }, icon: ShieldAlert, span: 2, Comp: Risk, options: [], defaults: {} },
  activity: { get title() { return t('widget.latest'); }, get desc() { return t('widget.activity_desc'); }, icon: History, span: 2, Comp: Activity,
    options: [sel('count', 'common.count', [{ v: '5', l: '5' }, { v: '8', l: '8' }, { v: '15', l: '15' }])], defaults: { count: '8' } },
  signals: { get title() { return t('widget.signals'); }, get desc() { return t('widget.signals_desc'); }, icon: BellRing, span: 2, Comp: SignalsWidget,
    options: [sel('filter', 'widget.filter', [{ v: 'all', get l() { return t('common.all'); } }, { v: 'action', get l() { return t('widget.only_actions'); } }, { v: 'buy', get l() { return t('widget.only_buy'); } }, { v: 'sell', get l() { return t('widget.only_sell'); } }]), sel('count', 'common.count', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '10', l: '10' }])],
    defaults: { filter: 'all', count: '5' }, realOnly: true },
  holdings_check: { get title() { return t('widget.holdings'); }, get desc() { return t('widget.holdings_desc'); }, icon: ListChecks, span: 2, Comp: HoldingsCheckWidget, options: [], defaults: {}, realOnly: true },
  candidates: { get title() { return t('widget.candidates'); }, get desc() { return t('widget.candidates_desc'); }, icon: Rocket, span: 2, Comp: CandidatesWidget,
    options: [sel('count', 'common.count', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '8', l: '8' }])], defaults: { count: '5' }, realOnly: true },
  model_check: { get title() { return t('widget.model'); }, get desc() { return t('widget.model_desc'); }, icon: FlaskConical, span: 2, Comp: ModelCheckWidget, options: [], defaults: {}, realOnly: true },
  strategy: { get title() { return t('widget.strategy'); }, get simTitle() { return t('widget.strategy_sim'); }, get liveTitle() { return t('widget.strategy_live'); }, get desc() { return t('widget.strategy_desc'); }, icon: Compass, span: 2, Comp: StrategyWidget, options: [], defaults: {} },
  goal: { get title() { return t('widget.goal'); }, get desc() { return t('widget.goal_desc'); }, icon: Target, span: 2, Comp: Goal,
    options: [{ key: 'target', get label() { return t('widget.goal_target'); }, type: 'number' }], defaults: { target: 20000 }, realOnly: true },
};

let _id = 0;
export const newWidget = (type) => ({ id: `${type}-${Date.now().toString(36)}${_id++}`, type, span: WIDGETS[type].span, opts: { ...WIDGETS[type].defaults } });
