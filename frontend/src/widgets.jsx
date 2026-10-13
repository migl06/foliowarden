import { useMemo, useState } from 'react';
import {
  Wallet, LineChart as LineIcon, PieChart, Flame, CalendarDays, Table2, Receipt, Gauge,
  History, Coins, ShieldAlert, Trophy, Target, BellRing, ListChecks, Rocket, FlaskConical
} from 'lucide-react';
import { SignalsWidget, HoldingsCheckWidget, CandidatesWidget, ModelCheckWidget } from './Signals';
import { LineChart, BarChart, Donut, HBars, Ring } from './charts';
import { eur, num, signed, signedEur, pct, tone, compactEur, shortDate, monthLabel } from './utils';

const RANGES = [
  { v: '1M', l: '1 Monat' }, { v: '3M', l: '3 Monate' }, { v: '6M', l: '6 Monate' },
  { v: 'YTD', l: 'Seit Jahresbeginn' }, { v: '1Y', l: '1 Jahr' }, { v: 'MAX', l: 'Alles' }, { v: 'CUSTOM', l: 'Eigener Zeitraum' },
];

const sliceRange = (points, opts) => {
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

const Empty = ({ children }) => <div className="text-sm text-slate-500 py-8 text-center">{children}</div>;

/* ---------- widget renderers ---------- */

function Kpis({ ctx, opts }) {
  const s = ctx.summary;
  const items = [
    { label: 'Depotwert', value: eur(s.total_value), sub: <span className="text-slate-500">Einstand {eur(s.total_cost, 0)}</span> },
    { label: 'Heute', value: signedEur(s.day_change_amount), sub: <span className={tone(s.day_change_percent)}>{pct(s.day_change_percent)}</span>, t: s.day_change_amount },
    { label: 'Unrealisiert', value: signedEur(s.total_profit_loss), sub: <span className={tone(s.total_profit_loss_percent)}>{pct(s.total_profit_loss_percent)}</span>, t: s.total_profit_loss },
    { label: 'Realisiert', value: signedEur(s.realized_profit), sub: <span className="text-slate-500">{ctx.stats?.sell_count ?? 0} Verkäufe</span>, t: s.realized_profit },
    { label: 'Gesamtgewinn', value: signedEur(s.all_time_profit), sub: <span className={tone(s.all_time_profit_percent)}>{pct(s.all_time_profit_percent)}</span>, t: s.all_time_profit },
    { label: 'Dividenden p. a.', value: eur(s.annual_dividends, 0), sub: <span className="text-slate-500">geschätzt</span> },
  ];
  return (
    <div className={`grid gap-x-6 gap-y-5 ${opts.layout === 'large' ? 'grid-cols-2 lg:grid-cols-3' : 'grid-cols-2 md:grid-cols-3 xl:grid-cols-6'}`}>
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

const RANGE_BTNS = [['1M', '1M'], ['3M', '3M'], ['6M', '6M'], ['YTD', 'YTD'], ['1Y', '1J'], ['MAX', 'Alles'], ['CUSTOM', 'Zeitraum']];
const MODE_BTNS = [['gain', 'Gewinn €'], ['twr', 'Rendite %'], ['growth', 'Wachstum %'], ['value', 'Depotwert']];

function ValueChart({ ctx, opts, onOpts }) {
  const set = (patch) => onOpts && onOpts({ ...opts, ...patch });
  const data = useMemo(() => {
    const pts = sliceRange(ctx.history, opts);
    if (!pts.length) return [];
    // when the period starts at the very beginning of the history, the baseline is 0 (not the first day's close)
    const base = pts[0] === ctx.history[0] ? { date: pts[0].date, profit: 0, twr: 0 } : pts[0];
    // everything is rebased to the start of the selected period, so deposits never inflate the result
    return pts.map((p, i) => {
      const days = Math.max(1, (new Date(p.date) - new Date(base.date)) / 864e5);
      const gainPct = ((1 + p.twr / 100) / (1 + base.twr / 100) - 1) * 100;
      // growth rate: compound average per month over the period so far
      const growth = i === 0 ? 0 : (Math.pow(1 + gainPct / 100, 30 / days) - 1) * 100;
      return { ...p, gain: p.profit - base.profit, gainPct, growth, days,
        openPct: p.cost > 0 ? ((p.value - p.cost) / p.cost) * 100 : 0 };
    });
  }, [ctx.history, opts]);

  const last = data[data.length - 1];
  const days = last?.days || 0;
  const perYear = days >= 30 ? (Math.pow(1 + last.gainPct / 100, 365 / days) - 1) * 100 : null;
  const perMonth = days >= 7 ? (Math.pow(1 + last.gainPct / 100, 30 / days) - 1) * 100 : null;
  const modes = {
    value: { key: 'value', label: 'Depotwert', color: '#38bdf8', area: true },
    gain: { key: 'gain', label: 'Gewinn ohne Einzahlungen', color: '#34d399', area: true },
    twr: { key: 'gainPct', label: 'Rendite (zeitgewichtet)', color: '#a78bfa', area: true },
    growth: { key: 'growth', label: 'Ø Wachstum pro Monat', color: '#fbbf24', area: true },
    open: { key: 'openPct', label: 'Rendite offene Positionen', color: '#fb923c', area: true },
  };
  const m = modes[opts.mode] || modes.gain;
  const isPct = opts.mode !== 'value' && opts.mode !== 'gain';
  const series = [m, ...(opts.mode === 'value' && opts.showCost ? [{ key: 'net_invested', label: 'Eingezahlt (netto)', color: '#94a3b8', dashed: true }] : [])];

  const chip = (active) => `px-2.5 py-1 rounded-lg text-xs transition ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`;
  const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-xs text-slate-100';
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex gap-1 flex-wrap">{MODE_BTNS.map(([v, l]) => <button key={v} className={chip(opts.mode === v)} onClick={() => set({ mode: v })}>{l}</button>)}</div>
        <div className="flex gap-1 flex-wrap sm:ml-auto">{RANGE_BTNS.map(([v, l]) => <button key={v} className={chip(opts.range === v)} onClick={() => set({ range: v })}>{l}</button>)}</div>
      </div>
      {opts.range === 'CUSTOM' && (
        <div className="flex flex-wrap items-center gap-2 mb-3 text-xs text-slate-400">
          von <input type="date" className={inp} value={opts.from || ''} onChange={(e) => set({ from: e.target.value })} />
          bis <input type="date" className={inp} value={opts.to || ''} onChange={(e) => set({ to: e.target.value })} />
        </div>
      )}
      {!last ? <Empty>Für diesen Zeitraum gibt es keine Daten.</Empty> : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-3">
            <Stat label="Gewinn (ohne Einzahlungen)" value={<span className={tone(last.gain)}>{signedEur(last.gain)}</span>} />
            <Stat label="Rendite im Zeitraum" value={<span className={tone(last.gainPct)}>{pct(last.gainPct)}</span>} />
            <Stat label="Wachstum Ø / Monat" value={perMonth == null ? '–' : <span className={tone(perMonth)}>{pct(perMonth)}</span>} />
            <Stat label="Hochgerechnet p. a." value={perYear == null ? '–' : <span className={tone(perYear)}>{pct(perYear, 1)}</span>} sub={perYear == null ? <span className="text-slate-500">ab 30 Tagen</span> : null} />
          </div>
          <LineChart data={data} series={series} zeroLine={opts.mode !== 'value'}
            xFormat={(d, full) => (full ? new Date(d).toLocaleDateString('de-DE') : shortDate(d))}
            yFormat={isPct ? (v) => `${num(v, 1)} %` : compactEur}
            tipFormat={isPct ? (v) => pct(v) : eur} />
          <p className="text-[11px] text-slate-500 mt-2">
            Alle Werte beziehen sich auf den gewählten Zeitraum und enthalten <b className="text-slate-400">keine Einzahlungen</b>: Gewinn = Depotwert − eingezahltes Geld, Rendite zeitgewichtet (Käufe/Verkäufe verfälschen die Kurve nicht).
          </p>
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
    if (g === 'broker') {
      const m = {};
      ctx.positions.forEach((p) => { m[p.broker] = (m[p.broker] || 0) + p.total_value; });
      return Object.entries(m).map(([label, value]) => ({ label, value }));
    }
    return ctx.positions.map((p) => ({ label: p.name, value: p.total_value }));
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

function MonthlyBars({ ctx, opts }) {
  const months = ctx.stats?.months || [];
  const data = months.map((m) => ({ label: monthLabel(m.month), value: m[opts.metric] }));
  const costs = opts.metric === 'fees' || opts.metric === 'taxes';
  return <BarChart data={data} colorByTone={opts.metric === 'realized'} color={costs ? '#fb923c' : opts.metric === 'sold' ? '#a78bfa' : '#38bdf8'} />;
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
              <td className="py-2.5 px-2"><div className="font-medium">{p.name}</div><div className="text-xs text-slate-500">{p.broker}</div></td>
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

function Costs({ ctx }) {
  const st = ctx.stats;
  if (!st) return <Empty>Keine Daten</Empty>;
  const perf = ctx.summary.all_time_profit || 0;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-4">
        <Stat label="Steuern" value={eur(st.taxes_total)} />
        <Stat label="Spesen" value={eur(st.fees_total)} />
        <Stat label="Gesamt" value={eur(st.costs_total)} />
      </div>
      <HBars colorByTone={false} format={eur} rows={[{ label: 'Steuern', value: st.taxes_total }, { label: 'Spesen', value: st.fees_total }]} />
      <p className="text-xs text-slate-500">
        Umsatz gesamt {eur(st.turnover, 0)} · Kosten entsprechen {perf > 0 ? `${num((st.costs_total / (perf + st.costs_total)) * 100, 1)} % des Brutto-Gewinns` : 'keinem Gewinn'}.
      </p>
    </div>
  );
}

function TradeStats({ ctx }) {
  const st = ctx.stats, sm = ctx.tradeHistory?.summary;
  if (!st || !sm) return <Empty>Keine Daten</Empty>;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <Stat label="Trefferquote" value={`${num(sm.win_rate, 1)} %`} sub={<span className="text-slate-500">{sm.winning_trades_count} Gewinn / {sm.losing_trades_count} Verlust</span>} />
        <Stat label="Profit-Faktor" value={st.profit_factor ?? '–'} sub={<span className="text-slate-500">Gewinne ÷ Verluste</span>} />
        <Stat label="Ø Gewinn" value={<span className="text-emerald-400">{signedEur(st.avg_win)}</span>} />
        <Stat label="Ø Verlust" value={<span className="text-rose-400">{signedEur(st.avg_loss)}</span>} />
        <Stat label="Ø Haltedauer" value={st.avg_holding_days != null ? `${num(st.avg_holding_days, 0)} Tage` : '–'} />
        <Stat label="Käufe / Verkäufe" value={`${st.buy_count} / ${st.sell_count}`} />
        <Stat label="Bester Trade" value={st.best_trade ? <span className="text-emerald-400">{signedEur(st.best_trade.profit, 0)}</span> : '–'} sub={<span className="text-slate-500">{st.best_trade?.name}</span>} />
        <Stat label="Schlechtester" value={st.worst_trade ? <span className="text-rose-400">{signedEur(st.worst_trade.profit, 0)}</span> : '–'} sub={<span className="text-slate-500">{st.worst_trade?.name}</span>} />
      </div>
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

/* ---------- registry ---------- */

const sel = (key, label, options) => ({ key, label, type: 'select', options });

export const WIDGETS = {
  kpis: { title: 'Kennzahlen', desc: 'Depotwert, Tagesänderung, Gewinne, Dividenden', icon: Wallet, span: 4, Comp: Kpis, bare: true,
    options: [sel('layout', 'Darstellung', [{ v: 'compact', l: 'Kompakt' }, { v: 'large', l: 'Groß' }])], defaults: { layout: 'compact' } },
  value_chart: { title: 'Depotverlauf', desc: 'Wert, Gesamtgewinn oder Rendite über die Zeit', icon: LineIcon, span: 4, Comp: ValueChart,
    options: [sel('range', 'Zeitraum', RANGES), sel('mode', 'Anzeige', [{ v: 'gain', l: 'Gewinn in € (ohne Einzahlungen)' }, { v: 'twr', l: 'Rendite in % (ohne Einzahlungen)' }, { v: 'growth', l: 'Wachstumsrate pro Monat (%)' }, { v: 'value', l: 'Depotwert' }, { v: 'open', l: 'Rendite offene Positionen (%)' }]), { key: 'showCost', label: 'Eingezahltes Kapital zeigen (bei Depotwert)', type: 'toggle' }],
    defaults: { range: '3M', mode: 'gain', showCost: true, from: '', to: '' } },
  allocation: { title: 'Verteilung', desc: 'Nach Position, Branche, Land oder Broker', icon: PieChart, span: 2, Comp: Allocation,
    options: [sel('groupBy', 'Gruppieren nach', [{ v: 'position', l: 'Position' }, { v: 'sector', l: 'Branche' }, { v: 'country', l: 'Land' }, { v: 'broker', l: 'Broker' }]), sel('style', 'Diagramm', [{ v: 'donut', l: 'Donut' }, { v: 'bars', l: 'Balken' }])],
    defaults: { groupBy: 'position', style: 'donut' } },
  movers: { title: 'Gewinner & Verlierer', desc: 'Positionen nach Tages- oder Gesamtperformance', icon: Flame, span: 2, Comp: Movers,
    options: [sel('metric', 'Sortierung', [{ v: 'day', l: 'Heute' }, { v: 'total', l: 'Seit Kauf' }])], defaults: { metric: 'day' } },
  monthly: { title: 'Monatsübersicht', desc: 'Realisierter Gewinn, Käufe, Verkäufe, Kosten pro Monat', icon: CalendarDays, span: 2, Comp: MonthlyBars,
    options: [sel('metric', 'Kennzahl', [{ v: 'realized', l: 'Realisierter Gewinn' }, { v: 'bought', l: 'Käufe' }, { v: 'sold', l: 'Verkäufe' }, { v: 'taxes', l: 'Steuern' }, { v: 'fees', l: 'Spesen' }])], defaults: { metric: 'realized' } },
  positions: { title: 'Positionen', desc: 'Sortierbare Tabelle aller Positionen', icon: Table2, span: 4, Comp: PositionsTable,
    options: [sel('sort', 'Standard-Sortierung', [{ v: 'total_value', l: 'Wert' }, { v: 'profit_loss_percent', l: 'Rendite' }, { v: 'day_change_percent', l: 'Heute' }, { v: 'name', l: 'Name' }])], defaults: { sort: 'total_value' } },
  stock_pnl: { title: 'Gewinn je Aktie', desc: 'Realisierter Gewinn/Verlust pro Wertpapier', icon: Trophy, span: 2, Comp: StockPnl, options: [], defaults: {} },
  trade_stats: { title: 'Trading-Statistik', desc: 'Trefferquote, Profit-Faktor, Haltedauer, beste/schlechteste Trades', icon: Gauge, span: 2, Comp: TradeStats, options: [], defaults: {} },
  costs: { title: 'Kosten & Steuern', desc: 'Was Steuern und Spesen bisher gekostet haben', icon: Receipt, span: 2, Comp: Costs, options: [], defaults: {} },
  dividends: { title: 'Dividenden', desc: 'Geschätzte Ausschüttungen pro Monat', icon: Coins, span: 2, Comp: Dividends, options: [], defaults: {} },
  risk: { title: 'Risiko & Streuung', desc: 'Klumpenrisiko, effektive Positionsanzahl, Konzentration', icon: ShieldAlert, span: 2, Comp: Risk, options: [], defaults: {} },
  activity: { title: 'Letzte Umsätze', desc: 'Neueste Käufe und Verkäufe', icon: History, span: 2, Comp: Activity,
    options: [sel('count', 'Anzahl', [{ v: '5', l: '5' }, { v: '8', l: '8' }, { v: '15', l: '15' }])], defaults: { count: '8' } },
  signals: { title: 'Signale & Hinweise', desc: 'Kauf-, Verkaufs- und Tausch-Hinweise der automatischen Analyse', icon: BellRing, span: 2, Comp: SignalsWidget,
    options: [sel('filter', 'Anzeigen', [{ v: 'all', l: 'Alle' }, { v: 'action', l: 'Nur Handlungen' }, { v: 'buy', l: 'Nur Kaufen' }, { v: 'sell', l: 'Verkaufen/Reduzieren/Tauschen' }]), sel('count', 'Anzahl', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '10', l: '10' }])],
    defaults: { filter: 'all', count: '5' } },
  holdings_check: { title: 'Depot-Check', desc: 'Trend, Momentum, 3-Jahres-Historie und Steuer je Position', icon: ListChecks, span: 2, Comp: HoldingsCheckWidget, options: [], defaults: {} },
  candidates: { title: 'Kaufkandidaten', desc: 'Stärkstes Momentum mit intaktem Aufwärtstrend', icon: Rocket, span: 2, Comp: CandidatesWidget,
    options: [sel('count', 'Anzahl', [{ v: '3', l: '3' }, { v: '5', l: '5' }, { v: '8', l: '8' }])], defaults: { count: '5' } },
  model_check: { title: 'Modell-Check (Backtest)', desc: 'Wie gut stimmen die angezeigten Wahrscheinlichkeiten – und welche Regel bringt was', icon: FlaskConical, span: 2, Comp: ModelCheckWidget, options: [], defaults: {} },
  goal: { title: 'Sparziel', desc: 'Fortschritt zu deinem Wunsch-Depotwert', icon: Target, span: 2, Comp: Goal,
    options: [{ key: 'target', label: 'Zielwert (€)', type: 'number' }], defaults: { target: 20000 } },
};

let _id = 0;
export const newWidget = (type) => ({ id: `${type}-${Date.now().toString(36)}${_id++}`, type, span: WIDGETS[type].span, opts: { ...WIDGETS[type].defaults } });

export const DEFAULT_CONFIG = {
  active: 'overview',
  views: [
    { id: 'overview', name: 'Übersicht', widgets: ['kpis', 'value_chart', 'holdings_check', 'candidates', 'allocation', 'movers', 'positions', 'activity', 'risk'].map(newWidget) },
    { id: 'trading', name: 'Trading', widgets: ['kpis', 'monthly', 'trade_stats', 'stock_pnl', 'costs', 'activity'].map(newWidget) },
    { id: 'signals', name: 'Signale', widgets: ['signals', 'holdings_check', 'candidates', 'model_check'].map(newWidget) },
  ],
};
