import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Wallet, LineChart as LineIcon, PieChart, Flame, CalendarDays, Table2, Receipt, Gauge,
  History, Coins, ShieldAlert, Trophy, Target, BellRing, ListChecks, Rocket, FlaskConical, Compass, Scale, Bot
} from 'lucide-react';
import { SignalsWidget, HoldingsCheckWidget, CandidatesWidget, ModelCheckWidget } from './Signals';
import { LineChart, BarChart, Donut, HBars, Ring } from './charts';
import { eur, num, signed, signedEur, pct, tone, compactEur, shortDate, monthLabel, monthFullLabel, calcMonthlyPerformance, GAIN, LOSS } from './utils';
import { EarningsBadge, DividendBadge } from './Earnings';
import { CountUp, GrowBar, Reveal } from './anim';
import { analyzeStrategy } from './local/strategy';
import { useMaxWeight } from './useMaxWeight';
import { compareReturns, GROUPS } from './local/compare';
import { comparePositions, PERIODS } from './local/positionCompare';
import { useKiTarget } from './kiPoint';
import { load, useData, useMany } from './cache';
import { benchmarkKey, chartItems, chosenLines, hasSim, indexName, lineRequest, shownItems, useComparisons } from './comparisonList';
import { ManageComparisons } from './Comparisons';
import COMPARISON_DATA from './comparisons.json';
import { Placeholder } from './Placeholder';
import { PositionsGlance, Upcoming, LatestWidget } from './Glance';

const RANGES = [
  { v: '1M', l: '1 Monat' }, { v: '3M', l: '3 Monate' }, { v: '6M', l: '6 Monate' },
  { v: 'YTD', l: 'Seit Jahresbeginn' }, { v: '1Y', l: '1 Jahr' }, { v: 'MAX', l: 'Alles' }, { v: 'CUSTOM', l: 'Eigener Zeitraum' },
];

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
  else if (range === '1D' || range === '1W') from.setDate(from.getDate() - (range === '1D' ? 1 : 7));
  else from.setMonth(from.getMonth() - { '1M': 1, '3M': 3, '6M': 6, '1Y': 12 }[range]);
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
  <details className="mt-3 text-[11px] text-slate-500"><summary className="cursor-pointer select-none hover:text-slate-300">Was bedeuten die Zahlen?</summary><div className="mt-1 leading-relaxed">{children}</div></details>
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
  const day = { label: 'Heute', value: signedEur(s.day_change_amount), sub: <span className={tone(s.day_change_percent)}>{pct(s.day_change_percent)}</span>, t: s.day_change_amount };
  const open = { label: 'Offene Positionen', value: signedEur(s.total_profit_loss), sub: <span className={tone(s.total_profit_loss_percent)}>{pct(s.total_profit_loss_percent)}</span>, t: s.total_profit_loss };
  const short = ctx.sim?.predictions?.short;
  return sim ? [
    { label: 'Depotwert', value: eur(s.total_value), sub: grey(`Start ${eur(s.start_capital, 0)}`) },
    day,
    { label: 'Gesamtgewinn', value: signedEur(s.all_time_profit), sub: <><span className={tone(ctx.totalReturnPct)}>{pct(ctx.totalReturnPct)}</span>{s.benchmark_return_pct != null && grey(` · ${indexName(s.benchmark_name).replace('MSCI World', 'MSCI')} ${pct(s.benchmark_return_pct)}`)}</>, t: s.all_time_profit },
    open,
    { label: 'Verkauft', value: signedEur(s.realized_profit), sub: grey(`${ctx.stats?.sell_count ?? 0} Verkäufe`), t: s.realized_profit },
    { label: 'Freies Geld', value: eur(s.cash), sub: grey(`${num(s.total_value ? (s.cash / s.total_value) * 100 : 0, 0)} % des Depots`) },
    { label: 'Trefferquote', value: ctx.sim?.summary?.win_rate == null ? '–' : `${num(ctx.sim.summary.win_rate, 0)} %`,
      sub: grey(`${ctx.sim?.summary?.stop_outs ?? 0} Stop-Loss${short?.evaluated ? ` · Prognosen ${short.hits}/${short.evaluated}` : ''}`) },
  ] : [
    { label: 'Depotwert', value: eur(s.total_value), sub: grey(`Einstand ${eur(s.total_cost, 0)}`) },
    day,
    { label: 'Gesamtgewinn', value: signedEur(s.all_time_profit), t: s.all_time_profit, sub: onMoney == null ? <span className={tone(ctx.totalReturnPct)}>{pct(ctx.totalReturnPct)}</span>
      : <span title="Gewinn geteilt durch das Geld, das du eingezahlt hast"><span className={tone(onMoney)}>{pct(onMoney, 1)}</span>{grey(' auf dein Geld')}</span> },
    { label: 'Rendite der Aktien', value: pct(ctx.totalReturnPct, 1), t: ctx.totalReturnPct, sub: <span title="Zeitgewichtet: wie sich deine Aktien entwickelt haben, unabhängig davon, wann wie viel Geld darin steckte. Nur diese Zahl ist mit einem Index vergleichbar.">{grey('zeitgewichtet, ohne Einzahlungen')}</span> },
    open,
    { label: 'Verkauft', value: signedEur(s.realized_profit), sub: grey(`${ctx.stats?.sell_count ?? 0} Verkäufe`), t: s.realized_profit },
    { label: 'Dividenden p. a.', value: eur(s.annual_dividends, 0), sub: grey('geschätzt') },
  ];
}

function Kpis({ ctx, opts }) {
  const items = kpiItems(ctx);
  return (
    <div className={`grid gap-x-6 gap-y-5 ${opts.layout === 'large' ? 'grid-cols-2 lg:grid-cols-3' : 'grid-cols-2 md:grid-cols-4 xl:grid-cols-7'}`}>
      {items.map((it) => (
        <div key={it.label}>
          <div className="text-xs uppercase tracking-wide text-slate-500">{it.label}</div>
          <div className={`${opts.layout === 'large' ? 'text-3xl' : 'text-xl'} font-semibold tabular-nums mt-0.5 ${it.t != null ? tone(it.t) : ''}`}>{it.value}</div>
          <div className="text-xs mt-0.5">{it.sub}</div>
        </div>
      ))}
    </div>
  );
}

const RANGE_BTNS = [['1D', '1T'], ['1W', '1W'], ['1M', '1M'], ['3M', '3M'], ['6M', '6M'], ['YTD', 'YTD'], ['1Y', '1J'], ['MAX', 'Alles'], ['CUSTOM', 'Zeitraum']];
const MODE_BTNS = [['gain', 'Gewinn €'], ['twr', 'Rendite %'], ['value', 'Depotwert']];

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

const periodStart = (d) => (d.length > 10
  ? new Date(d).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
  : new Date(d).toLocaleDateString('de-DE'));

/** Lines of the other depots in the value chart; the comparisons come from the user's list. */
const DEPOT_LINES = {
  sim_ki: { label: 'KI-Agent', long: 'KI-Agent (Simulation)', color: '#a855f7', book: 'ki' },
  sim_regel: { label: 'Ohne KI', long: 'Ohne KI (Regel-Depot)', color: '#14b8a6', book: 'regel' },
  real: { label: 'Echtgeld', long: 'Echtgeld', color: '#0ea5e9' },
};

function getAvailableBenchmarks(ctx, list) {
  if (!list) return [];
  const own = ctx.account === 'real' ? 'real' : ctx.book === 'regel' ? 'sim_regel' : 'sim_ki';
  const depots = (ctx.account === 'real' ? ['sim_ki', 'sim_regel'] : [own === 'sim_ki' ? 'sim_regel' : 'sim_ki', 'real'])
    .filter((id) => list.classic || !DEPOT_LINES[id].book || list.books?.[DEPOT_LINES[id].book]);
  return [
    ...chartItems(list).map((i) => ({ id: i.id, label: i.name, color: i.color, hint: i.hint, request: (range) => lineRequest(i, range) })),
    ...depots.map((id) => ({ id, label: DEPOT_LINES[id].long, color: DEPOT_LINES[id].color, request: (range) => [benchmarkKey(id, range)] })),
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
  const opts = useMemo(() => (markDay ? { ...saved, range: 'MAX' } : saved), [saved, markDay]);
  const set = (patch) => { if (patch.range) setMarkDay(null); onOpts?.({ ...saved, ...patch }); };
  const intraday = useIntradayHistory(ctx.account === 'sim' ? null : opts.range, ctx.summary?.total_value);
  const isIntraday = INTRADAY_RANGES.includes(opts.range);
  const useIntraday = isIntraday && !!intraday?.length;

  const list = useComparisons();
  const availableBenchmarks = useMemo(() => getAvailableBenchmarks(ctx, list), [ctx.account, ctx.book, list]); // eslint-disable-line react-hooks/exhaustive-deps
  const bmLookup = useMemo(() => ({
    ...DEPOT_LINES, ...Object.fromEntries((list?.items || []).map((i) => [i.id, { label: i.name, color: i.color }])),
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
    value: { key: 'value', label: 'Depotwert', color: '#38bdf8', area: true },
    gain: { key: 'gain', label: 'Gewinn ohne Einzahlungen', color: '#34d399', area: true },
    twr: { key: 'gainPct', label: 'Rendite (zeitgewichtet)', color: '#a78bfa', area: true, pct: true },
    open: { key: 'openPct', label: 'Rendite offene Positionen', color: '#fb923c', area: true, pct: true },
  };
  const m = modes[opts.mode === 'growth' ? 'twr' : opts.mode] || modes.gain;
  const isPct = !!m.pct;

  let bmLabelSuffix = '';
  let bmTipFormat = pct;
  let bmPctFlag = true;

  if (opts.mode === 'value') {
    bmLabelSuffix = ' (simuliert)';
    bmTipFormat = eur;
    bmPctFlag = false;
  } else if (opts.mode === 'gain') {
    bmLabelSuffix = ' (Gewinn)';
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
    ...(opts.mode === 'value' && opts.showCost ? [{ key: 'net_invested', label: 'Eingezahlt (netto)', color: '#94a3b8', dashed: true }] : []),
  ];

  const ownPct = last && last.capital > 0 ? (last.gain / last.capital) * 100 : null;
  const gainStat = last && {
    label: 'Gewinn im Zeitraum', value: <span className={tone(last.gain)}>{signedEur(last.gain)}</span>,
    sub: <span className="text-slate-500">{opts.mode === 'value' ? 'Depotwert minus eingezahltes Geld' : 'ohne Einzahlungen'}</span>,
  };
  const moneyStat = last && {
    label: ownPct != null ? 'Rendite auf dein Geld' : 'Rendite im Zeitraum',
    value: <span className={tone(ownPct ?? last.gainPct)}>{ownPct != null ? pct(ownPct, 1) : pct(last.gainPct)}</span>,
    sub: <span className="text-slate-500">{signedEur(last.gain, 0)} auf {eur(last.capital, 0)}</span>,
  };
  const twrStat = last && {
    label: 'Rendite (zeitgewichtet)', value: <span className={tone(last.gainPct)}>{pct(last.gainPct, 1)}</span>,
    sub: <span className="text-slate-500">Zeigt die prozentuale Entwicklung deiner Aktien, unabhängig davon, wie viel Geld jeweils darin steckte.{perYear != null && <> ⌀ {pct(perYear, 1)} p. a.</>}</span>,
  };
  const openStat = last && {
    label: 'Rendite offene Positionen', value: <span className={tone(last.openPct)}>{pct(last.openPct, 1)}</span>,
    sub: <span className="text-slate-500">Kursgewinn der jetzt gehaltenen Positionen gegenüber ihrem Einstand, ohne bereits verkaufte.</span>,
  };
  const statPair = !last ? [] : [gainStat, opts.mode === 'twr' || opts.mode === 'growth' ? twrStat : opts.mode === 'open' ? openStat : moneyStat];

  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-xs text-slate-100';

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-2">
        <div className="flex gap-1 flex-wrap">{MODE_BTNS.map(([v, l]) => <button key={v} className={chip(opts.mode === v)} onClick={() => set({ mode: v })}>{l}</button>)}</div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{RANGE_BTNS.map(([v, l]) => <button key={v} className={chip(opts.range === v)} onClick={() => set({ range: v })}>{l}</button>)}</div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 mb-3 text-xs">
        <span className="text-slate-500 text-[11px] font-semibold mr-1">Benchmark:</span>
        {availableBenchmarks.map(({ id, label, color, hint }) => {
          const active = activeBenchmarks.includes(id);
          return (
            <button
              key={id}
              title={gone.has(id) ? 'Gerade nicht abrufbar' : hint}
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
            title="Alle Benchmarks abwählen"
          >
            Zurücksetzen
          </button>
        )}
        <ManageComparisons />
      </div>
      {opts.range === 'CUSTOM' && (
        <div className="flex flex-wrap items-center gap-2 mb-3 text-xs text-slate-400">
          von <input type="date" className={inp} value={opts.from || ''} onChange={(e) => set({ from: e.target.value })} />
          bis <input type="date" className={inp} value={opts.to || ''} onChange={(e) => set({ to: e.target.value })} />
        </div>
      )}
      {!last ? <Empty>Für diesen Zeitraum gibt es keine Daten.</Empty> : (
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
                      label={`Mehrgewinn vs. ${opt.label}`}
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
                    label={`Alpha vs. ${opt.label}`}
                    value={<span className={tone(diff)}>{signed(diff, 1)} %</span>}
                    sub={<span className="text-slate-400">{opt.label}: {signed(bPct, 1)} %</span>}
                  />
                </div>
              );
            })}
            <div className="min-w-[140px] flex-1">
              <Stat label="Depotwert jetzt" value={eur(last.value)} sub={<span className="text-slate-500">am Anfang {eur(first.value)}</span>} />
            </div>
          </div>
          <LineChart data={data} series={series} height={300} zeroLine={opts.mode !== 'value'} mark={markDay}
            xFormat={(d, full) => (d.length > 10
              ? new Date(d).toLocaleString('de-DE', opts.range === '1D' && !full ? { hour: '2-digit', minute: '2-digit' } : { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
              : full ? new Date(d).toLocaleDateString('de-DE') : shortDate(d))}
            yFormat={isPct ? (v) => `${num(v, 1)} %` : compactEur}
            tipFormat={opts.mode === 'gain' ? signedEur : isPct ? (v) => pct(v) : eur} />
          <Explain>
            Alles gilt nur für den gewählten Zeitraum. Einzahlungen zählen nicht als Gewinn: Wenn du 1.000 € einzahlst, steigt der Depotwert, aber nicht Gewinn oder Rendite.
          </Explain>
        </>
      )}
    </div>
  );
}

function Allocation({ ctx, opts }) {
  const slices = useMemo(() => {
    const g = opts.groupBy;
    if (g === 'sector') return (ctx.analysis?.sectors || []).map((s) => ({ label: s.name, value: s.value }));
    if (g === 'country') return (ctx.analysis?.countries || []).map((c) => ({ label: `${c.flag} ${c.name}`, value: c.value }));
    const cash = ctx.summary?.cash > 0 ? [{ label: 'Freies Geld', value: ctx.summary.cash }] : []; // Sim-Depot only
    if (g === 'broker') {
      const m = {};
      ctx.positions.forEach((p) => { m[p.broker] = (m[p.broker] || 0) + p.total_value; });
      return [...Object.entries(m).map(([label, value]) => ({ label, value })), ...cash];
    }
    return [...ctx.positions.map((p) => ({ label: p.name, value: p.total_value })), ...cash];
  }, [ctx, opts.groupBy]).sort((a, b) => b.value - a.value);
  if (!slices.length) return <Empty>Keine Positionen</Empty>;
  return opts.style === 'bars'
    ? <HBars rows={slices.map((s) => ({ ...s, sub: `${((s.value / ctx.summary.total_value) * 100).toFixed(1)} %` }))} colorByTone={false} />
    : <Donut slices={slices} centerTop="Depot" centerBottom={compactEur(ctx.summary.total_value)} />;
}

function Movers({ ctx, opts }) {
  const key = opts.metric === 'day' ? 'day_change_percent' : 'profit_loss_percent';
  const rows = [...ctx.positions].sort((a, b) => (b[key] || 0) - (a[key] || 0));
  if (!rows.length) return <Empty>Keine Positionen</Empty>;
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

function MonthlyBars({ ctx, opts, onOpts }) {
  const [activeTab, setActiveTab] = useState(opts.metric || 'twr');
  const months = useMemo(() => calcMonthlyPerformance(ctx.history, ctx.stats?.months), [ctx.history, ctx.stats?.months]);

  if (!months.length) return <Empty>Keine Monatsdaten vorhanden</Empty>;

  const setMetric = (m) => {
    setActiveTab(m);
    if (m !== 'table' && onOpts) onOpts({ ...opts, metric: m });
  };

  const metric = activeTab === 'table' ? (opts.metric || 'twr') : activeTab;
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
        {[
          ['twr', 'Rendite %'],
          ['gain', 'Gewinn €'],
          ['realized', 'Realisiert'],
          ['bought', 'Käufe'],
          ['sold', 'Verkäufe'],
          ['table', 'Tabelle'],
        ].map(([v, l]) => (
          <button key={v} type="button" className={chip(activeTab === v)} onClick={() => setMetric(v)}>
            {l}
          </button>
        ))}
      </div>

      {activeTab === 'table' ? (
        <div className="overflow-x-auto -mx-2 max-h-72 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="text-[10px] text-slate-500 uppercase tracking-wide border-b border-slate-800">
              <tr>
                <th className="py-1.5 px-2 text-left">Monat</th>
                <th className="py-1.5 px-2 text-right">Rendite</th>
                <th className="py-1.5 px-2 text-right">Gewinn</th>
                <th className="py-1.5 px-2 text-right">Realisiert</th>
                <th className="py-1.5 px-2 text-right">Depotwert</th>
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
          format={isTwr ? (v) => `${num(v, 1)} %` : compactEur}
          tipFormat={isTwr ? (v) => pct(v) : (isGain || isRealized ? signedEur : eur)}
        />
      )}
    </div>
  );
}

function MonthlyReturnsWidget({ ctx, opts, onOpts }) {
  const [metric, setMetric] = useState(opts.metric || 'twr');
  const months = useMemo(() => calcMonthlyPerformance(ctx.history, ctx.stats?.months), [ctx.history, ctx.stats?.months]);

  if (!months.length) return <Empty>Noch keine Aufzeichnungsdaten vorhanden.</Empty>;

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

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">Gesamtrendite</div>
          <div className={`text-xl font-bold tabular-nums mt-0.5 ${tone(totalReturn)}`}>{pct(totalReturn)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">seit {months[0]?.label || 'Start'}</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">Gesamtgewinn</div>
          <div className={`text-xl font-bold tabular-nums mt-0.5 ${tone(totalGain)}`}>{signedEur(totalGain)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">ohne Einzahlungen</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">Bester Monat</div>
          <div className="text-xl font-bold tabular-nums text-emerald-400 mt-0.5">{bestMonth ? pct(bestMonth.twr) : '–'}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{bestMonth?.fullLabel} ({signedEur(bestMonth?.gain)})</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-950/40 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wide text-slate-500 font-semibold">Gewinn-Monate</div>
          <div className="text-xl font-bold tabular-nums text-slate-200 mt-0.5">{positiveMonths} / {months.length}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{((positiveMonths / months.length) * 100).toFixed(0)} % aller Monate positiv</div>
        </div>
      </div>

      <div className="p-4 rounded-xl bg-slate-950/40 border border-slate-800">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {isTwr ? 'Monatliche Rendite (%)' : 'Monatlicher Gewinn (€)'}
          </h4>
          <div className="flex gap-1">
            <button
              type="button"
              onClick={() => { setMetric('twr'); if (onOpts) onOpts({ ...opts, metric: 'twr' }); }}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${isTwr ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:bg-slate-800'}`}
            >
              Rendite %
            </button>
            <button
              type="button"
              onClick={() => { setMetric('gain'); if (onOpts) onOpts({ ...opts, metric: 'gain' }); }}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${!isTwr ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30' : 'text-slate-400 hover:bg-slate-800'}`}
            >
              Gewinn €
            </button>
          </div>
        </div>
        <BarChart
          data={chartData}
          colorByTone={true}
          format={isTwr ? (v) => `${num(v, 1)} %` : compactEur}
          tipFormat={isTwr ? (v) => pct(v) : signedEur}
          height={180}
        />
      </div>

      <div className="overflow-x-auto -mx-2">
        <table className="w-full text-xs">
          <thead className="text-[10px] text-slate-500 uppercase tracking-wide border-b border-slate-800">
            <tr>
              <th className="py-2 px-2 text-left">Monat</th>
              <th className="py-2 px-2 text-right">Rendite</th>
              <th className="py-2 px-2 text-right">Monatsgewinn</th>
              <th className="py-2 px-2 text-right">Realisiert</th>
              <th className="py-2 px-2 text-right">Depotwert Ende</th>
              <th className="py-2 px-2 text-right">Käufe</th>
              <th className="py-2 px-2 text-right">Verkäufe</th>
              <th className="py-2 px-2 text-right">Tage</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {months.map((m) => (
              <tr key={m.month} className="hover:bg-slate-800/40">
                <td className="py-2.5 px-2 font-medium text-slate-200">{m.fullLabel || m.label}</td>
                <td className={`py-2.5 px-2 text-right tabular-nums font-bold ${tone(m.twr)}`}>{pct(m.twr)}</td>
                <td className={`py-2.5 px-2 text-right tabular-nums font-semibold ${tone(m.gain)}`}>{signedEur(m.gain)}</td>
                <td className={`py-2.5 px-2 text-right tabular-nums ${tone(m.realized)}`}>{signedEur(m.realized)}</td>
                <td className="py-2.5 px-2 text-right tabular-nums font-medium text-slate-100">{eur(m.endValue)}</td>
                <td className="py-2.5 px-2 text-right tabular-nums text-slate-400">{eur(m.bought, 0)}</td>
                <td className="py-2.5 px-2 text-right tabular-nums text-slate-400">{eur(m.sold, 0)}</td>
                <td className="py-2.5 px-2 text-right tabular-nums text-slate-500">{m.days}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PositionsTable({ ctx, opts }) {
  const [sort, setSort] = useState({ key: opts.sort, dir: -1 });
  const rows = useMemo(() => [...ctx.positions].sort((a, b) => ((a[sort.key] > b[sort.key]) - (a[sort.key] < b[sort.key])) * sort.dir || 0), [ctx.positions, sort]);
  const th = (key, label, right = true) => (
    <th className={`py-2 font-medium cursor-pointer hover:text-slate-200 ${right ? 'text-right' : 'text-left'}`} onClick={() => setSort((s) => ({ key, dir: s.key === key ? -s.dir : -1 }))}>
      {label}{sort.key === key ? (sort.dir < 0 ? ' ↓' : ' ↑') : ''}
    </th>
  );
  if (!rows.length) return <Empty>Keine Positionen</Empty>;
  return (
    <div className="overflow-x-auto -mx-2">
      <table className="w-full text-sm">
        <thead className="text-xs text-slate-500 uppercase tracking-wide">
          <tr>{th('name', 'Position', false)}{th('shares', 'Stück')}{th('current_price', 'Kurs')}{th('day_change_percent', 'Heute')}{th('total_value', 'Wert')}{th('profit_loss_amount', 'G/V')}{th('weight', 'Anteil')}</tr>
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
              <td className="text-right tabular-nums">{num(p.shares, p.shares % 1 ? 3 : 0)}</td>
              <td className="text-right tabular-nums">{eur(p.current_price)}</td>
              <td className={`text-right tabular-nums ${tone(p.day_change_percent)}`}>{pct(p.day_change_percent)}</td>
              <td className="text-right tabular-nums font-medium">{eur(p.total_value)}</td>
              <td className={`text-right tabular-nums ${tone(p.profit_loss_amount)}`}>{signedEur(p.profit_loss_amount)}<div className="text-xs">{pct(p.profit_loss_percent)}</div></td>
              <td className="text-right tabular-nums pr-2 text-slate-400">{num(p.weight, 1)} %</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const TYPE_LABEL = { BUY: 'Käufe', SELL: 'Verkäufe', DIVIDEND: 'Dividenden', SPARPLAN: 'Sparpläne' };

function Costs({ ctx }) {
  const st = ctx.stats;
  const sim = ctx.account === 'sim';
  const { data, error } = useData(sim ? null : '/api/costs/yearly');
  const [sel, setSel] = useState('ALL');
  if (!st && ctx.pending?.stats) return <Placeholder h={460}>Lade Kosten …</Placeholder>;
  if (!st) return <Empty>Keine Daten</Empty>;
  if (!sim && !data && !error) return <Placeholder h={460}>Lade Kosten …</Placeholder>;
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
              {k === 'ALL' ? 'Gesamt' : k}
            </button>
          ))}
        </div>
      )}
      <div className="grid grid-cols-3 gap-4">
        <Stat label="Steuern" value={eur(taxes)} />
        <Stat label="Spesen" value={eur(fees)} />
        <Stat label="Gesamt" value={eur(total)} />
      </div>
      {Object.keys(byType).length > 0 && (
        <table className="w-full text-sm">
          <thead><tr className="text-xs text-slate-500 text-right"><th className="text-left font-medium">Wofür</th><th className="font-medium">Anzahl</th><th className="font-medium">Spesen</th><th className="font-medium">Steuern</th></tr></thead>
          <tbody>
            {Object.entries(byType).map(([k, v]) => (
              <tr key={k} className="border-t border-slate-800/60 text-right tabular-nums">
                <td className="text-left py-1.5 text-slate-300">{TYPE_LABEL[k] || k}</td>
                <td className="text-slate-400">{v.count}</td><td>{eur(v.fees)}</td><td>{eur(v.taxes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {years.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-xs uppercase tracking-wide text-slate-500">Je Jahr</div>
          {years.map((y) => (
            <button key={y.year} onClick={() => setSel(sel === y.year ? 'ALL' : y.year)} className="w-full text-left">
              <div className="flex justify-between text-xs text-slate-400"><span>{y.year}</span><span className="tabular-nums">{eur(y.total)} <span className="text-slate-500">(Steuern {eur(y.taxes)} · Spesen {eur(y.fees)})</span></span></div>
              <div className="flex h-2 rounded bg-slate-800/60 overflow-hidden mt-0.5">
                <div className="bg-rose-400/80" style={{ width: `${(y.taxes / maxYear) * 100}%` }} />
                <div className="bg-amber-400/80" style={{ width: `${(y.fees / maxYear) * 100}%` }} />
              </div>
            </button>
          ))}
          <div className="text-[11px] text-slate-500 flex gap-3"><span><span className="inline-block w-2 h-2 rounded-sm bg-rose-400/80 mr-1" />Steuern</span><span><span className="inline-block w-2 h-2 rounded-sm bg-amber-400/80 mr-1" />Spesen</span></div>
        </div>
      )}
      {!cur && data?.top?.length > 0 && (
        <div>
          <div className="text-xs uppercase tracking-wide text-slate-500 mb-1">Größte Einzelposten</div>
          {data.top.slice(0, 5).map((t, i) => (
            <div key={i} className="flex justify-between text-xs py-1 border-t border-slate-800/60">
              <span className="text-slate-300 truncate pr-2">{t.date} · {t.name} <span className="text-slate-500">({TYPE_LABEL[String(t.type).toUpperCase()] || t.type})</span></span>
              <span className="tabular-nums text-slate-400 shrink-0">{t.taxes > 0 ? `Steuer ${eur(t.taxes)}` : ''}{t.taxes > 0 && t.fees > 0 ? ' · ' : ''}{t.fees > 0 ? `Spesen ${eur(t.fees)}` : ''}</span>
            </div>
          ))}
        </div>
      )}
      <p className="text-xs text-slate-500">
        Umsatz gesamt {eur(st.turnover, 0)} · Kosten entsprechen {perf > 0 ? `${num((st.costs_total / (perf + st.costs_total)) * 100, 1)} % des Brutto-Gewinns` : 'keinem Gewinn'}.
      </p>
    </div>
  );
}

function TradeStats({ ctx }) {
  const st = ctx.stats, sm = ctx.tradeHistory?.summary;
  if (!st && ctx.pending?.stats) return <Placeholder h={448}>Lade Statistik …</Placeholder>;
  if (!st || !sm) return <Empty>Keine Daten</Empty>;
  const win = Math.abs(st.avg_win || 0), loss = Math.abs(st.avg_loss || 0), big = Math.max(win, loss) || 1;
  const pf = Number(st.profit_factor);
  const pfOk = Number.isFinite(pf);
  const tiles = [
    ['Ø Haltedauer', st.avg_holding_days != null ? <><CountUp value={st.avg_holding_days} /> Tage</> : '–', null],
    ['Käufe / Verkäufe', `${st.buy_count} / ${st.sell_count}`, null],
    ['Bester Trade', st.best_trade ? <span className="text-emerald-400"><CountUp value={st.best_trade.profit} format={(v) => signedEur(v, 0)} /></span> : '–', st.best_trade?.name],
    ['Schlechtester Trade', st.worst_trade ? <span className="text-rose-400"><CountUp value={st.worst_trade.profit} format={(v) => signedEur(v, 0)} /></span> : '–', st.worst_trade?.name],
  ];
  return (
    <div className="space-y-6">
      <div className="grid gap-6 md:grid-cols-[auto_1fr] items-center">
        <div className="flex flex-col items-center gap-1.5">
          <Ring value={sm.win_rate || 0} max={100} size={150}
            label={<span className="text-2xl font-semibold tabular-nums"><CountUp value={sm.win_rate || 0} format={(v) => `${num(v, 0)} %`} /></span>}
            sub="Trefferquote" />
          <div className="text-xs text-slate-500">{sm.winning_trades_count} Gewinn · {sm.losing_trades_count} Verlust</div>
        </div>
        <div className="space-y-5 min-w-0">
          <div>
            <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">Durchschnittlicher Trade</div>
            <div className="space-y-2.5">
              {[['Gewinn', win, GAIN, st.avg_win], ['Verlust', loss, LOSS, st.avg_loss]].map(([l, v, c, raw], i) => (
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
              <span className="text-xs uppercase tracking-wide text-slate-500">Profit-Faktor <span className="normal-case text-slate-600">(Gewinne ÷ Verluste)</span></span>
              <span className={`text-lg font-semibold tabular-nums ${pfOk ? (pf >= 1 ? 'text-emerald-400' : 'text-rose-400') : 'text-slate-400'}`}>{pfOk ? <CountUp value={pf} format={(v) => num(v, 2)} /> : (st.profit_factor ?? '–')}</span>
            </div>
            <div className="relative">
              <GrowBar pct={pfOk ? Math.min(pf / 3, 1) * 100 : 0} color={pfOk && pf >= 1 ? 'linear-gradient(90deg,#10b981,#34d399)' : 'linear-gradient(90deg,#e11d48,#fb7185)'} height={10} delay={500} />
              <div className="absolute top-[-3px] bottom-[-3px] w-px bg-slate-400/70" style={{ left: '33.3%' }} title="Break-even (1,0)" />
            </div>
            <div className="flex justify-between text-[10px] text-slate-600 mt-1"><span>0</span><span style={{ marginLeft: '-6%' }}>1,0 = Break-even</span><span>3+</span></div>
          </div>
        </div>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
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
  const r = useMemo(() => analyzeStrategy(ctx.transactions, ctx.tradeHistory?.closed_trades || [], maxWeight), [ctx.transactions, ctx.tradeHistory, maxWeight]);
  if (!r) return <Empty>Für die Analyse werden mindestens 2 Käufe/Verkäufe benötigt.</Empty>;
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
        <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">Phasen</div>
        <ul className="space-y-1.5">
          {r.phases.map((p, i) => (
            <Reveal as="li" key={p.range} delay={i * 80} className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2 text-sm">
              <div className="min-w-0 flex-1"><div className="text-slate-200">{p.label}</div><div className="text-[11px] text-slate-500">{p.range} · {p.buys} Käufe, {p.sells} Verkäufe</div></div>
              {p.closedCount > 0 && <span className={`tabular-nums text-sm ${tone(p.realized)}`}>{signedEur(p.realized, 0)}</span>}
            </Reveal>
          ))}
        </ul>
      </div>
      <p className="text-[11px] text-slate-500">Automatisch aus deinen Umsätzen berechnet (regelbasiert, keine KI), keine Anlageberatung. Mehr Details im Handel-Tab unter „Strategie“.</p>
    </div>
  );
}

function Activity({ ctx, opts }) {
  const rows = ctx.transactions.slice(0, Number(opts.count));
  if (!rows.length) return <Empty>Noch keine Umsätze</Empty>;
  return (
    <ul className="divide-y divide-slate-800/70">
      {rows.map((t) => (
        <li key={t.id} className="py-2.5 flex items-center gap-3">
          <span className={`text-[10px] font-bold px-2 py-1 rounded-md ${t.type === 'BUY' ? 'bg-sky-500/15 text-sky-300' : 'bg-violet-500/15 text-violet-300'}`}>{t.type === 'BUY' ? 'KAUF' : 'VERKAUF'}</span>
          <div className="min-w-0">
            <div className="truncate text-sm">{t.name}</div>
            <div className="text-xs text-slate-500">{t.date} · {num(t.shares, t.shares % 1 ? 3 : 0)} Stk. à {eur(t.price)}</div>
          </div>
          <div className="ml-auto text-sm tabular-nums">{eur(t.total_amount)}</div>
        </li>
      ))}
    </ul>
  );
}

function Dividends({ ctx }) {
  const d = ctx.analytics?.dividends;
  if (!d) return <Empty>Keine Daten</Empty>;
  const data = (d.monthly_distribution || []).map((m) => ({ label: m.short_month, value: m.amount }));
  return (
    <div>
      <div className="grid grid-cols-2 gap-4 mb-3">
        <Stat label="Jährlich (geschätzt)" value={eur(d.annual_dividend_income)} />
        <Stat label="Rendite" value={`${num(d.portfolio_dividend_yield)} %`} />
      </div>
      <BarChart data={data} colorByTone={false} color="#fbbf24" height={170} />
    </div>
  );
}

function Risk({ ctx }) {
  const pos = ctx.positions, total = ctx.summary.total_value;
  if (!pos.length || !total) return <Empty>Keine Positionen</Empty>;
  const w = pos.map((p) => p.total_value / total).sort((a, b) => b - a);
  const hhi = w.reduce((s, x) => s + x * x, 0);
  const eff = 1 / hhi;
  const top1 = w[0] * 100, top3 = w.slice(0, 3).reduce((s, x) => s + x, 0) * 100;
  const usa = (ctx.analysis?.countries || []).find((c) => c.name === 'USA');
  const level = top1 > 40 || eff < 3 ? ['Hoch', 'text-rose-400'] : top1 > 25 || eff < 5 ? ['Mittel', 'text-amber-400'] : ['Niedrig', 'text-emerald-400'];
  const topSector = ctx.analysis?.sectors?.[0];
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <Ring value={Math.min(eff, 10)} max={10} label={num(eff, 1)} sub="eff. Pos." size={110} />
        <div>
          <div className="text-xs uppercase tracking-wide text-slate-500">Klumpenrisiko</div>
          <div className={`text-2xl font-semibold ${level[1]}`}>{level[0]}</div>
        </div>
      </div>
      <HBars colorByTone={false} format={(v) => `${num(v, 1)} %`} max={100} rows={[
        { label: 'Größte Position', value: top1 },
        { label: 'Top 3 Positionen', value: top3 },
        ...(topSector ? [{ label: `Größte Branche: ${topSector.name}`, value: topSector.percent }] : []),
        ...(usa ? [{ label: 'USA-Anteil', value: usa.value / total * 100 }] : []),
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
      <Ring value={v} max={target} label={`${target ? Math.min(100, (v / target) * 100).toFixed(0) : 0} %`} sub="vom Ziel" />
      <div className="space-y-2">
        <Stat label="Ziel" value={eur(target, 0)} />
        <Stat label="Noch offen" value={eur(missing, 0)} />
      </div>
    </div>
  );
}

/* ---------- comparison with other investments ---------- */

const CMP_RANGES = [['3M', '3M'], ['6M', '6M'], ['YTD', 'YTD'], ['1Y', '1 Jahr'], ['MAX', 'Seit Beginn']];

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
  const range = CMP_RANGES.some(([v]) => v === (onOpts ? opts.range : localRange)) ? (onOpts ? opts.range : localRange) : 'MAX';
  const own = useMemo(() => ownWindow(ctx.history, range), [ctx.history, range]);
  const list = useComparisons();
  const request = compareRequest(ctx.history, range, list);
  const { data: rows, error } = useData(request?.[0], request?.[1]);
  const failed = !!error && !rows;

  if (!own && ctx.pending?.history) return <Placeholder h={512}>Lade Verlauf …</Placeholder>;
  if (!own) return <Empty>Noch zu wenig Verlauf für einen Vergleich.</Empty>;
  const ok = (rows || []).filter((r) => r.ret != null);
  const all = [...ok.map((r) => ({ ...r, eur: own.capital * r.ret / 100 })), { id: 'me', label: ctx.book === 'live' ? 'Dein Echtgeld-Depot' : ctx.account === 'sim' ? 'Dein Sim-Depot' : 'Dein Depot', me: true, ret: own.ret, eur: own.gain }]
    .sort((a, b) => b.ret - a.ret);
  const rank = all.findIndex((r) => r.me) + 1;
  const maxAbs = Math.max(1, ...all.map((r) => Math.abs(r.ret)));
  const beaten = all.length - rank;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const fmtDate = (d) => d.split('-').reverse().join('.');

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex gap-6 flex-wrap">
          <Stat label={range === 'MAX' ? 'Dein Gewinn gesamt' : 'Dein Gewinn im Zeitraum'} value={<span className={tone(own.gain)}>{signedEur(own.gain)}</span>}
            sub={<span className="text-slate-500">{own.capital > 0 && <><span className={tone(own.gain)}>{pct((own.gain / own.capital) * 100, 1)}</span> auf dein eingesetztes Geld ({eur(own.capital, 0)}) · </>}ohne Einzahlungen · {fmtDate(own.from)} – {fmtDate(own.to)}</span>} />
          <Stat label="Platzierung" value={rows ? `${rank}. von ${all.length}` : '–'} sub={<span className="text-slate-500">{rows ? `besser als ${beaten} ${beaten === 1 ? 'Alternative' : 'Alternativen'}` : 'wird berechnet'}</span>} />
        </div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{CMP_RANGES.map(([v, l]) => <button key={v} className={chip(range === v)} onClick={() => set({ range: v })}>{l}</button>)}<ManageComparisons /></div>
      </div>
      {!rows && !failed && <Placeholder h={384}>Lade aktuelle Vergleichswerte …</Placeholder>}
      {failed && <Placeholder h={384} pending={false}>Vergleichswerte konnten nicht geladen werden.</Placeholder>}
      {rows && (
        <div className="space-y-1.5 max-h-96 overflow-y-auto pr-1">
          {all.map((r) => (
            <div key={r.id} className={`rounded-lg px-2.5 py-1.5 ${r.me ? 'bg-sky-500/10 ring-1 ring-sky-500/40' : ''}`}>
              <div className="flex items-baseline gap-2 text-sm">
                <span className={`font-medium ${r.me ? 'text-sky-200' : 'text-slate-200'}`}>{r.label}</span>
                <span className="text-[11px] text-slate-500 truncate hidden @xl:inline">{r.me ? 'Prozentuale Entwicklung deiner Aktien, unabhängig vom Geldeinsatz' : `${GROUPS[r.group]}${r.note ? ` · ${r.note}` : ''}`}</span>
                <span className={`ml-auto tabular-nums font-semibold ${tone(r.ret)}`}>{pct(r.ret, 1)}</span>
                <span className="tabular-nums text-xs text-slate-400 w-24 text-right">{signedEur(r.eur, 0)}</span>
              </div>
              <div className="h-1.5 rounded bg-slate-800 mt-1 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Math.max(2, (Math.abs(r.ret) / maxAbs) * 100)}%`, background: r.me ? '#38bdf8' : r.ret >= 0 ? GAIN : LOSS, opacity: r.me ? 1 : 0.6 }} />
              </div>
            </div>
          ))}
          {rows.filter((r) => r.ret == null).length > 0 && (
            <p className="text-[11px] text-slate-500">Nicht abrufbar: {rows.filter((r) => r.ret == null).map((r) => r.label).join(', ')}</p>
          )}
        </div>
      )}
      <Explain>
        <b className="text-slate-400">Prozent und Euro in der Liste:</b> Die Prozente und Balken zeigen die prozentuale Entwicklung deiner Aktien, unabhängig davon, wie viel Geld jeweils darin steckte. Nur so lässt sich dein Depot mit einem Index vergleichen. Die Prozentzahl neben deinem Gewinn oben teilt dagegen deinen Gewinn durch das Geld, das du insgesamt eingesetzt hast, und kann deshalb abweichen.<br />
        Die Beträge in € zeigen, was dasselbe eingesetzte Geld ({eur(own.capital, 0)}) im gleichen Zeitraum in der jeweiligen Anlage verdient hätte, vor Steuern und Gebühren.
        Fonds mit Ausschüttungen; Inflation und Tagesgeld zeigen, was bloßes Halten bzw. Sparen gebracht hätte. Daten live von Yahoo Finance, EZB und Eurostat (Immobilien: nur Quartalswerte, mit Verzögerung).
      </Explain>
    </div>
  );
}

/* ---------- positions compared with each other (equal weighting) ---------- */

const securityOf = (p) => (p.isin && !p.isin.startsWith('MB_') ? p.isin : p.symbol || p.name);

/** [key, loader] of the comparison of the positions, for the cache. */
export function positionRequest(positions, range) {
  if (!positions?.length) return null;
  const r = PERIODS.some((x) => x.v === range) ? range : '1W';
  return [`pos:${r}:${positions.map((p) => `${securityOf(p)}@${p.broker}`).join(',')}`, () => comparePositions(positions, r)];
}

function PositionCompareWidget({ ctx, opts, onOpts }) {
  const [localRange, setLocalRange] = useState(opts.range);
  const range = PERIODS.some((x) => x.v === (onOpts ? opts.range : localRange)) ? (onOpts ? opts.range : localRange) : '1W';
  const set = (r) => { setLocalRange(r); if (onOpts) onOpts({ ...opts, range: r }); };
  const request = positionRequest(ctx.positions, range);
  const { data: rows, error } = useData(request?.[0], request?.[1]);
  const failed = !!error && !rows;
  const height = new Set(ctx.positions.map(securityOf)).size * 48 - 6; // one row per security

  if (!ctx.positions.length) return <Empty>Keine Positionen</Empty>;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const ok = (rows || []).filter((r) => r.ret != null);
  const maxAbs = Math.max(1, ...ok.map((r) => Math.abs(r.ret)));
  const avg = ok.length ? ok.reduce((s, r) => s + r.ret, 0) / ok.length : null;
  const best = ok[0], worst = ok[ok.length - 1];
  const fmtDate = (d) => d.split('-').reverse().join('.');
  const period = ok.length ? `${fmtDate(ok[0].from)} – ${fmtDate(ok[0].to)}` : '';

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex gap-6 flex-wrap">
          <Stat label="Durchschnitt (alle gleich gewichtet)" value={<span className={tone(avg)}>{avg != null ? pct(avg, 1) : '–'}</span>} sub={<span className="text-slate-500">{period || (failed ? 'keine Kurse' : 'wird berechnet')}</span>} />
          {(!rows ? ctx.positions.length > 1 : ok.length > 1) && <Stat label="Beste / Schwächste" value={best ? <><span className={tone(best.ret)}>{pct(best.ret, 1)}</span> <span className="text-slate-600">/</span> <span className={tone(worst.ret)}>{pct(worst.ret, 1)}</span></> : '–'} sub={<span className="text-slate-500 truncate">{best ? best.name : '\u00a0'}</span>} />}
        </div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{PERIODS.map(({ v, l }) => <button key={v} className={chip(range === v)} onClick={() => set(v)}>{l}</button>)}</div>
      </div>
      {!rows && !failed && <Placeholder h={height}>Lade Kurse …</Placeholder>}
      {failed && <Placeholder h={height} pending={false}>Kurse konnten nicht geladen werden.</Placeholder>}
      {rows && (
        <div className="space-y-1.5">
          {ok.map((r, i) => (
            <div key={r.key} className="rounded-lg px-2.5 py-1.5 cursor-pointer hover:bg-slate-800/40" onClick={() => ctx.openStock(r.p)}>
              <div className="flex items-baseline gap-2 text-sm">
                <span className="text-xs text-slate-600 tabular-nums w-5">{i + 1}.</span>
                <span className="font-medium text-slate-200 truncate">{r.name}</span>
                {r.partial && <span className="text-[11px] text-slate-500 hidden sm:inline">Daten erst ab {fmtDate(r.from)}</span>}
                <span className={`ml-auto tabular-nums font-semibold ${tone(r.ret)}`}>{pct(r.ret, 1)}</span>
              </div>
              <div className="h-1.5 rounded bg-slate-800 mt-1 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Math.max(2, (Math.abs(r.ret) / maxAbs) * 100)}%`, background: r.ret >= 0 ? GAIN : LOSS, opacity: 0.7 }} />
              </div>
            </div>
          ))}
          {rows.some((r) => r.ret == null) && <p className="text-[11px] text-slate-500">Nicht abrufbar: {rows.filter((r) => r.ret == null).map((r) => r.name).join(', ')}</p>}
        </div>
      )}
      <Explain>
        Jede Position zählt gleich, egal wie groß sie in deinem Depot ist: Es zählt nur die Kursentwicklung in Prozent über den gewählten Zeitraum (Ausschüttungen eingerechnet, Fremdwährungen in Euro). So siehst du, was am besten läuft, ohne dass große Positionen das Bild verzerren. Tippen öffnet die Aktie.
      </Explain>
    </div>
  );
}

/* ---------- real money vs. AI agent vs. rule depot ---------- */

const DEPOT_RANGES = [['1W', '1 Woche'], ['2W', '2 Wochen'], ['1M', '1 Monat'], ['3M', '3 Monate'], ['SIM', 'Seit Sim-Start']];

/** Time-weighted return (%) of a history series over the window; null if the series does not cover it. */
function windowReturn(points, fromIso) {
  if (!points?.length) return null;
  const last = points[points.length - 1];
  let base = null;
  for (let i = points.length - 1; i >= 0; i--) {
    if (points[i].date.slice(0, 10) < fromIso) {
      base = points[i];
      break;
    }
  }
  if (!base) {
    base = { twr: 0, date: points[0].date, begin: true };
  }
  const baseTwr = base.twr ?? 0;
  const lastTwr = last.twr ?? 0;
  return {
    ret: ((1 + lastTwr / 100) / (1 + baseTwr / 100) - 1) * 100,
    from: base.date.slice(0, 10),
    to: last.date.slice(0, 10),
  };
}

/** One card for all comparisons: against the AI agent, the rules and the index, or against other investments. */
function DepotCompareWidget({ ctx, opts, onOpts }) {
  const [localView, setLocalView] = useState(opts.view);
  const list = useComparisons();
  const view = (onOpts ? opts.view : localView) === 'assets' ? 'assets' : 'depots';
  const set = (v) => { setLocalView(v); if (onOpts) onOpts({ ...opts, view: v }); };
  if (!list) return <Placeholder h={opts.compact ? 170 : 405}>Lade Vergleich …</Placeholder>;
  // without a simulation there are no other depots: only the comparisons with other investments
  const assets = <CompareWidget ctx={ctx} opts={{ range: opts.assetRange || 'MAX' }} onOpts={onOpts && ((o) => onOpts({ ...opts, assetRange: o.range }))} />;
  if (!list.classic && !hasSim(list)) return assets;
  if (opts.compact) return <DepotsCompared ctx={ctx} opts={opts} onOpts={onOpts} />;
  return (
    <div>
      <div className="flex gap-1 p-1 mb-3 rounded-xl bg-slate-950/50 border border-slate-800 w-fit">
        {[['depots', 'Depots'], ['assets', 'Andere Anlagen']].map(([v, l]) => (
          <button key={v} onClick={() => set(v)} className={`px-3 py-1 rounded-lg text-xs transition ${view === v ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'}`}>{l}</button>
        ))}
      </div>
      {view === 'assets' ? assets : <DepotsCompared ctx={ctx} opts={opts} onOpts={onOpts} />}
    </div>
  );
}

export const DEPOT_KEYS = ['/api/sim/account?book=ki', '/api/sim/account?book=regel', '/api/portfolio/history'];
const NO_POINTS = [];

function DepotsCompared({ ctx, opts, onOpts }) {
  const [localRange, setLocalRange] = useState(opts.range);
  const cur = onOpts ? opts.range : localRange;
  const range = DEPOT_RANGES.some(([v]) => v === cur) ? cur : 'SIM';
  const set = (r) => { setLocalRange(r); if (onOpts) onOpts({ ...opts, range: r }); };
  const [ki, regel, real] = useMany(DEPOT_KEYS);
  // { ki, regel } account payloads, once both have answered (a failed one stays empty)
  const ready = [ki, regel].every((x) => x.data !== undefined || x.error);
  const sims = useMemo(() => (ready ? { ki: ki.data, regel: regel.data } : null), [ready, ki.data, regel.data]);
  const list = useComparisons();
  const realPts = (ctx.account === 'real' && ctx.history?.length) ? ctx.history : (real.data?.points || NO_POINTS);

  const series = useMemo(() => {
    if (!sims) return null;
    const ki = sims.ki?.history?.points || [], regel = sims.regel?.history?.points || [];
    // the index in euros comes along with the simulation's history (from its start on)
    const withBm = [ki, regel].find((h) => h[0]?.benchmark) || [];
    const msci = withBm.filter((p) => p.benchmark).map((p) => ({ date: p.date, twr: (p.benchmark / withBm[0].benchmark - 1) * 100 }));
    const simStart = [ki[0]?.date, regel[0]?.date].filter(Boolean).map((d) => d.slice(0, 10)).sort()[0] || null;
    const lastDate = [ki, regel, realPts].map((a) => a[a.length - 1]?.date?.slice(0, 10)).filter(Boolean).sort().pop();
    if (!lastDate) return { empty: true };
    let from;
    if (range === 'SIM') from = simStart;
    else {
      const d = new Date(`${lastDate}T00:00:00Z`);
      if (range === '3M') d.setUTCMonth(d.getUTCMonth() - 3);
      else if (range === '1M') d.setUTCMonth(d.getUTCMonth() - 1);
      else d.setUTCDate(d.getUTCDate() - (range === '2W' ? 14 : 7));
      from = d.toISOString().slice(0, 10);
    }
    if (!from) return { empty: true, noSim: true };
    const index = indexName([sims.ki, sims.regel].map((s) => s?.compare?.benchmark?.name).find(Boolean));
    const exists = (i) => !list || list.classic || (i.id === 'ki' ? ki.length : i.id === 'regel' ? regel.length : true);
    return {
      from,
      simStart,
      items: [
        { id: 'real', label: 'Echtgeld', sub: 'dein Depot', r: realPts?.length ? windowReturn(realPts, from) : null, cls: 'border-sky-500/40 bg-sky-500/10', text: 'text-sky-200', barColor: '#38bdf8' },
        { id: 'ki', label: 'KI-Agent', sub: 'Sim-Depot mit KI', r: ki.length ? windowReturn(ki, from) : null, cls: 'border-amber-500/40 bg-amber-500/10', text: 'text-amber-200', barColor: '#f59e0b' },
        { id: 'regel', label: 'Algorithmus', sub: 'Regel-Depot ohne KI', r: regel.length ? windowReturn(regel, from) : null, cls: 'border-teal-500/40 bg-teal-500/10', text: 'text-teal-200', barColor: '#14b8a6' },
        { id: 'msci', label: index, sub: 'einfach kaufen und halten', r: msci.length ? windowReturn(msci, from) : null, cls: 'border-slate-700 bg-slate-800/40', text: 'text-slate-200', barColor: '#94a3b8' },
      ].filter(exists),
    };
  }, [sims, realPts, range, list]);

  const BASE_CAPITAL = 10000;
  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const fmtDate = (d) => d ? d.split('-').reverse().join('.') : '';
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
        <p className="text-xs text-slate-500">Rendite{series?.from ? ` ab ${fmtDate(series.from)}` : ''}</p>
        <div className="flex gap-1 my-2 -mx-1">{DEPOT_RANGES.map(([v, l]) => <button key={v} aria-pressed={range === v} className={`${chip(range === v)} flex-1 py-2 !px-1 whitespace-nowrap`} onClick={() => set(v)}>{({ SIM: 'Sim-Start' })[v] || l.replace('Wochen', 'Wo.').replace('Woche', 'Wo.').replace('Monate', 'Mon.').replace('Monat', 'Mon.')}</button>)}</div>
        {!sims && <Placeholder h={170}>Lade Vergleich …</Placeholder>}
        {series?.empty && <Empty>{series.noSim ? 'Noch keine Simulation gestartet. Starte eine im Konto „Simulation“ oder wähle oben einen Zeitraum.' : 'Noch zu wenig Verlauf für einen Vergleich.'}</Empty>}
        <ul className="space-y-2.5">
          {(series?.items || []).map((i) => {
            const ret = i.r?.ret;
            return (
              <li key={i.id}>
                <div className="flex justify-between text-sm"><span className={i.text}>{i.label}</span><span className={`tabular-nums font-medium ${tone(ret)}`}>{ret != null ? pct(ret) : 'zu wenig Daten'}</span></div>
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
        <p className="text-xs text-slate-500">Rendite in %, unabhängig vom Geldeinsatz{series?.from ? ` · ab ${fmtDate(series.from)}` : ''}</p>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{DEPOT_RANGES.map(([v, l]) => <button key={v} className={chip(range === v)} onClick={() => set(v)}>{l}</button>)}</div>
      </div>
      {!sims && <Placeholder h={405}>Lade Vergleich …</Placeholder>}
      {series?.empty && <Empty>{series.noSim ? 'Noch keine Simulation gestartet. Starte eine im Konto „Simulation“ oder wähle oben einen Zeitraum.' : 'Noch zu wenig Verlauf für einen Vergleich.'}</Empty>}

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
                  ? `KI-Agent liegt ${pct(headDiff)} vor deinem Echtgeld-Depot`
                  : headDiff < -0.05
                  ? `Du schlägst den KI-Agenten um ${pct(-headDiff)}!`
                  : `Gleichauf (${num(Math.abs(headDiff), 2)} % Differenz)`}
              </span>
              <span className="block text-xs opacity-80">
                Bei je {eur(BASE_CAPITAL, 0)} Startkapital: {headDiff > 0.05 ? `KI hat ${signedEur(headEur, 0)} mehr erwirtschaftet als du` : headDiff < -0.05 ? `Du hast ${signedEur(-headEur, 0)} mehr erwirtschaftet als die KI` : 'Praktisch gleicher Ertrag'}
              </span>
            </div>
          </div>
          <div className="hidden @2xl:block text-xs text-right shrink-0 font-medium tabular-nums opacity-90">
            {pct(kiRet)} <span className="opacity-60">(KI)</span> vs. {pct(realRet)} <span className="opacity-60">(Du)</span>
          </div>
        </div>
      )}

      {series?.items && (
        <div className="grid grid-cols-2 @2xl:grid-cols-4 gap-2">
          {series.items.map((i) => {
            const ret = i.r?.ret;
            const normProfit = ret != null ? (BASE_CAPITAL * ret) / 100 : null;
            const normEnd = ret != null ? BASE_CAPITAL + normProfit : null;
            return (
              <div key={i.id} className={`rounded-xl border p-3 flex flex-col justify-between ${i.cls} ${(ctx.account === 'real' ? 'real' : ctx.book) === i.id ? 'ring-1 ring-white/20' : ''}`}>
                <div>
                  <div className="flex items-center justify-between">
                    <span className={`text-xs font-semibold ${i.text}`}>{i.label}</span>
                    {showBest && ret === best && <span className="text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-white font-medium">vorne</span>}
                  </div>
                  <div className={`text-2xl font-bold tabular-nums mt-1 ${tone(ret)}`}>{ret != null ? pct(ret) : '–'}</div>
                  <div className="text-[11px] text-slate-400 truncate mt-0.5">{i.r ? i.sub : 'für den Zeitraum noch zu wenig Daten'}</div>
                </div>

                {normEnd != null && (
                  <div className="mt-3 pt-2 border-t border-white/5">
                    <div className="text-[11px] text-slate-400 flex items-center justify-between">
                      <span>Aus {eur(BASE_CAPITAL, 0)}:</span>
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
      <Explain>KI-Agent und Algorithmus handeln mit Spielgeld nach denselben Regeln; dein Echtgeld-Depot läuft daneben. „Seit Sim-Start“ vergleicht alle ab dem Tag, an dem die Simulation begonnen hat. Die Prozente sind zeitgewichtet (TWR), Ein- und Auszahlungen verzerren sie nicht – so siehst du genau, wer bei gleichem Startkapital mehr Rendite erwirtschaftet hat.</Explain>
    </div>
  );
}

/* ---------- registry ---------- */

const sel = (key, label, options) => ({ key, label, type: 'select', options });

export const WIDGETS = {
  kpis: { title: 'Kennzahlen', desc: 'Depotwert, Tagesänderung, Gewinne, Dividenden', icon: Wallet, span: 4, Comp: Kpis, bare: true,
    options: [sel('layout', 'Darstellung', [{ v: 'compact', l: 'Kompakt' }, { v: 'large', l: 'Groß' }])], defaults: { layout: 'compact' } },
  value_chart: { title: 'Depotverlauf', desc: 'Wert, Gesamtgewinn oder Rendite über die Zeit', icon: LineIcon, span: 4, Comp: ValueChart,
    options: [sel('range', 'Zeitraum', RANGES), sel('mode', 'Anzeige', [{ v: 'gain', l: 'Gewinn in € (ohne Einzahlungen)' }, { v: 'twr', l: 'Rendite in % (ohne Einzahlungen)' }, { v: 'value', l: 'Depotwert' }, { v: 'open', l: 'Rendite offene Positionen (%)' }]), { key: 'showCost', label: 'Eingezahltes Kapital zeigen (bei Depotwert)', type: 'toggle' }],
    defaults: { range: '3M', mode: 'gain', showCost: true, from: '', to: '' } },
  compare: { title: 'Vergleich mit anderen Anlagen', desc: 'Dein Gewinn im Vergleich zu deinen Vergleichen: Indizes, Zinsen und andere Anlagen (live)', icon: Scale, span: 4, Comp: CompareWidget,
    options: [sel('range', 'Zeitraum', CMP_RANGES.map(([v, l]) => ({ v, l })))], defaults: { range: 'MAX' } },
  depot_compare: { title: 'Vergleich', desc: 'Dein Depot gegen KI-Agent und Algorithmus, sonst gegen deine Vergleiche, über gleiche Zeiträume', icon: Scale, span: 1, Comp: DepotCompareWidget,
    options: [sel('range', 'Zeitraum', DEPOT_RANGES.map(([v, l]) => ({ v, l })))], defaults: { range: 'SIM', view: 'depots' } },
  positions_glance: { title: 'Positionen auf einen Blick', desc: 'Je Position heute, Gewinn und Anteil; in der Simulation mit Stop, Kurs und Ziel', icon: Table2, span: 2, Comp: PositionsGlance, options: [], defaults: {} },
  upcoming: { title: 'Steht an', desc: 'Nächste Runde, Quartalszahlen, Dividenden, Börsenpausen und Positionen nahe an Stop oder Ziel', icon: CalendarDays, span: 1, Comp: Upcoming, options: [], defaults: {} },
  latest: { title: 'Letzte Umsätze', simTitle: 'Letzte Runde', liveTitle: 'Letzte Runde', desc: 'Echtgeld: neueste Käufe und Verkäufe. Simulation: Ergebnis der letzten Runde', icon: History, span: 1, Comp: LatestWidget, options: [], defaults: {} },
  position_compare: { title: 'Positionen im Vergleich', desc: 'Welche Position läuft am besten? Alle gleich gewichtet, in % über Zeiträume wie 1 Woche oder 1 Monat', icon: Scale, span: 4, Comp: PositionCompareWidget,
    options: [sel('range', 'Zeitraum', PERIODS)], defaults: { range: '1W' } },
  allocation: { title: 'Verteilung', desc: 'Nach Position, Branche, Land oder Broker', icon: PieChart, span: 2, Comp: Allocation,
    options: [sel('groupBy', 'Gruppieren nach', [{ v: 'position', l: 'Position' }, { v: 'sector', l: 'Branche' }, { v: 'country', l: 'Land' }, { v: 'broker', l: 'Broker' }]), sel('style', 'Diagramm', [{ v: 'donut', l: 'Donut' }, { v: 'bars', l: 'Balken' }])],
    defaults: { groupBy: 'position', style: 'donut' } },
  movers: { title: 'Gewinner & Verlierer', desc: 'Positionen nach Tages- oder Gesamtperformance', icon: Flame, span: 2, Comp: Movers,
    options: [sel('metric', 'Sortierung', [{ v: 'day', l: 'Heute' }, { v: 'total', l: 'Seit Kauf' }])], defaults: { metric: 'day' } },
  monthly: { title: 'Monatsübersicht', desc: 'Rendite, Gewinn, Käufe, Verkäufe, Kosten pro Monat', icon: CalendarDays, span: 2, Comp: MonthlyBars,
    options: [sel('metric', 'Standard-Kennzahl', [{ v: 'twr', l: 'Rendite in %' }, { v: 'gain', l: 'Monatsgewinn in €' }, { v: 'realized', l: 'Realisierter Gewinn' }, { v: 'bought', l: 'Käufe' }, { v: 'sold', l: 'Verkäufe' }, { v: 'taxes', l: 'Steuern' }, { v: 'fees', l: 'Spesen' }])], defaults: { metric: 'twr' } },
  monthly_returns: { title: 'Monatsrenditen & Gewinne', desc: 'Rendite (%) und Gewinn (€) für jeden Monat seit Beginn der Aufzeichnung mit Tabelle', icon: CalendarDays, span: 4, Comp: MonthlyReturnsWidget,
    options: [sel('metric', 'Standard-Kennzahl', [{ v: 'twr', l: 'Rendite in %' }, { v: 'gain', l: 'Gewinn in €' }])], defaults: { metric: 'twr' } },
  positions: { title: 'Positionen', desc: 'Sortierbare Tabelle aller Positionen', icon: Table2, span: 4, Comp: PositionsTable,
    options: [sel('sort', 'Standard-Sortierung', [{ v: 'total_value', l: 'Wert' }, { v: 'profit_loss_percent', l: 'Rendite' }, { v: 'day_change_percent', l: 'Heute' }, { v: 'earnings_date', l: 'Q-Zahlen' }, { v: 'name', l: 'Name' }])], defaults: { sort: 'total_value' } },
  stock_pnl: { title: 'Gewinn je Aktie', desc: 'Realisierter Gewinn/Verlust pro Wertpapier', icon: Trophy, span: 2, Comp: StockPnl, options: [], defaults: {} },
  trade_stats: { title: 'Trading-Statistik', desc: 'Trefferquote, Profit-Faktor, Haltedauer, beste/schlechteste Trades', icon: Gauge, span: 2, Comp: TradeStats, options: [], defaults: {} },
  costs: { title: 'Kosten & Steuern', desc: 'Was Steuern und Spesen bisher gekostet haben', icon: Receipt, span: 2, Comp: Costs, options: [], defaults: {} },
  dividends: { title: 'Dividenden', desc: 'Geschätzte Ausschüttungen pro Monat', icon: Coins, span: 2, Comp: Dividends, options: [], defaults: {}, realOnly: true },
  risk: { title: 'Risiko & Streuung', desc: 'Klumpenrisiko, effektive Positionsanzahl, Konzentration', icon: ShieldAlert, span: 2, Comp: Risk, options: [], defaults: {} },
  activity: { title: 'Letzte Umsätze', desc: 'Neueste Käufe und Verkäufe', icon: History, span: 2, Comp: Activity,
    options: [sel('count', 'Anzahl', [{ v: '5', l: '5' }, { v: '8', l: '8' }, { v: '15', l: '15' }])], defaults: { count: '8' } },
  signals: { title: 'Signale & Hinweise', desc: 'Kauf-, Verkaufs- und Tausch-Hinweise der automatischen Analyse', icon: BellRing, span: 2, Comp: SignalsWidget,
    options: [sel('filter', 'Anzeigen', [{ v: 'all', l: 'Alle' }, { v: 'action', l: 'Nur Handlungen' }, { v: 'buy', l: 'Nur Kaufen' }, { v: 'sell', l: 'Verkaufen/Reduzieren/Tauschen' }]), sel('count', 'Anzahl', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '10', l: '10' }])],
    defaults: { filter: 'all', count: '5' }, realOnly: true },
  holdings_check: { title: 'Depot-Check', desc: 'Trend, Momentum, 3-Jahres-Historie und Steuer je Position', icon: ListChecks, span: 2, Comp: HoldingsCheckWidget, options: [], defaults: {}, realOnly: true },
  candidates: { title: 'Kaufkandidaten', desc: 'Stärkstes Momentum mit intaktem Aufwärtstrend', icon: Rocket, span: 2, Comp: CandidatesWidget,
    options: [sel('count', 'Anzahl', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '8', l: '8' }])], defaults: { count: '5' }, realOnly: true },
  model_check: { title: 'Modell-Check (Backtest)', desc: 'Wie gut stimmen die angezeigten Wahrscheinlichkeiten – und welche Regel bringt was', icon: FlaskConical, span: 2, Comp: ModelCheckWidget, options: [], defaults: {}, realOnly: true },
  strategy: { title: 'Dein Handelsstil', simTitle: 'Handelsstil im Sim-Depot', liveTitle: 'Handelsstil im Echtgeld-Depot', desc: 'Automatische Auswertung deines Handelns: Stil, Phasen und Auffälligkeiten', icon: Compass, span: 2, Comp: StrategyWidget, options: [], defaults: {} },
  goal: { title: 'Sparziel', desc: 'Fortschritt zu deinem Wunsch-Depotwert', icon: Target, span: 2, Comp: Goal,
    options: [{ key: 'target', label: 'Zielwert (€)', type: 'number' }], defaults: { target: 20000 }, realOnly: true },
};

let _id = 0;
export const newWidget = (type) => ({ id: `${type}-${Date.now().toString(36)}${_id++}`, type, span: WIDGETS[type].span, opts: { ...WIDGETS[type].defaults } });

// bump `version` to roll a new default layout out to devices that stored an older one
export const CONFIG_VERSION = 2;
const at = (type, span) => ({ ...newWidget(type), span });
// four columns: the row spans add up to 4 so that no gaps are left
export const GLANCE_LAYOUT = COMPARISON_DATA.classic_layout.views[0].widgets.map((w) => [w.type, w.span]);
const START_LAYOUT = [['kpis', 4], ['value_chart', 4], ['positions_glance', 2], ['allocation', 1], ['depot_compare', 1]];
export const DEFAULT_CONFIG = {
  version: CONFIG_VERSION,
  seen: ['compare', 'order2', 'depot_compare', 'depot_cmp_top', 'glance'],
  active: 'overview',
  views: [{ id: 'overview', name: 'Überblick', widgets: START_LAYOUT.map(([t, span]) => at(t, span)) }],
};
/** The layout of users from before the list of comparisons. */
export const CLASSIC_CONFIG = COMPARISON_DATA.classic_layout;
