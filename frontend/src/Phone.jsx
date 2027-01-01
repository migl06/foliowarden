// What only the small screen has: the top of the page and cards that load shortly before they come into view.
import { useLayoutEffect, useRef, useState } from 'react';
import { LineChart } from './charts';
import { Placeholder } from './Placeholder';
import { WIDGETS, kpiFigures, useValueChart } from './widgets';
import { versus } from './valueChart.js';
import { money, pct, signedMoney, tone } from './utils';
import { t } from './i18n';
import { ErrorBoundary } from './ErrorBoundary';

const CHART_H = 210;
const ON_TOP = ['value', 'day', 'gain'];   // figures that stand above the chart
const FEW = ['open', 'sold', 'cash', 'dividends'];   // shown without a card of key figures
const key = (active) => `min-h-11 px-1 rounded-lg text-xs ${active ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400'}`;

const Figure = ({ label, value, sub, cls = '' }) => (
  <div className="min-w-0">
    <div className="text-xs text-slate-500">{label}</div>
    <div className={`text-sm font-medium tabular-nums ${cls}`}>{value}</div>
    {sub != null && <div className="text-[11px] text-slate-500 tabular-nums">{sub}</div>}
  </div>
);

/** The depot against one comparison over the chosen period, in money and percent. */
function Versus({ sim, name, color, result, gone, ccy }) {
  const rows = result && [[t('common.gain'), result.gain, (v) => signedMoney(v, ccy, 0)], [t('common.return'), result.ret, pct]];
  return (
    <div data-versus className="rounded-xl bg-slate-950/40 border border-slate-800 p-3">
      <h4 className="flex items-center gap-2 text-sm text-slate-200"><span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: color }} />{t(sim ? 'phone.versus_sim' : 'phone.versus', { label: name })}</h4>
      {!rows ? <Placeholder h={64} pending={!gone}>{gone ? t('chart.gone') : ''}</Placeholder> : (
        <table className="mt-1.5 w-full table-fixed text-xs tabular-nums whitespace-nowrap">
          <thead><tr className="text-[11px] text-slate-500 text-right"><th className="w-[22%]" /><th className="font-normal">{t('common.depot')}</th><th className="font-normal pl-2 truncate">{name}</th><th className="font-normal pl-2 w-[28%]">{t('phone.difference')}</th></tr></thead>
          <tbody>
            {rows.map(([label, [own, other, diff], f]) => (
              <tr key={label} className="text-right text-slate-300">
                <th scope="row" className="py-0.5 text-left font-normal text-slate-500">{label}</th><td>{f(own)}</td><td className="pl-2">{f(other)}</td><td className={`pl-2 text-sm font-semibold ${tone(diff)}`}>{f(diff)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** The chart of the dashboard's value chart card, with its settings, laid out for the finger. */
function StartChart({ ctx, opts: saved, onOpts }) {
  const { opts, set, modes, ranges, lines, active, toggle, gone, prices, first, last, statPair, chart } = useValueChart(ctx, saved, onOpts);
  const day = 'min-h-11 min-w-0 flex-1 bg-slate-800 border border-slate-700 rounded-lg px-2 text-xs text-slate-100';
  return (
    <div className="mt-4">
      {modes.length > 1 && (
        <div className="flex gap-1 rounded-xl bg-slate-950/40" role="group" aria-label={t('widget.views')}>
          {modes.map(([v, l]) => <button key={v} type="button" data-mode={v} aria-pressed={opts.mode === v} onClick={() => set({ mode: v })} className={`flex-1 ${key(opts.mode === v)}`}>{l}</button>)}
        </div>
      )}
      <div style={{ minHeight: CHART_H + 56 }}>
        {last ? <>
          <div className="my-2 grid grid-cols-2 gap-3">{statPair.map((x) => <Figure key={x.label} label={x.label} value={x.value} />)}</div>
          <LineChart {...chart} height={CHART_H} />
        </> : <Placeholder h={CHART_H + 56} pending={!!ctx.pending?.history}>{ctx.pending?.history ? t('compare.loading_history') : t('phone.no_history')}</Placeholder>}
      </div>
      <div className="mt-1 flex flex-wrap gap-1" role="group" aria-label={t('common.period')}>
        {ranges.map((v) => <button key={v} type="button" data-range={v} aria-pressed={opts.range === v} onClick={() => set({ range: v })} className={`flex-auto basis-[17%] ${key(opts.range === v)}`}>{t(`range_btn.${v}`)}</button>)}
      </div>
      {opts.range === 'CUSTOM' && (
        <div className="mt-2 flex items-center gap-2 text-xs text-slate-400">
          <input type="date" aria-label={t('chart.from_lc')} className={day} value={opts.from || ''} onChange={(e) => set({ from: e.target.value })} />–
          <input type="date" aria-label={t('chart.to_lc')} className={day} value={opts.to || ''} onChange={(e) => set({ to: e.target.value })} />
        </div>
      )}
      {lines.length > 0 && (
        <div data-lines role="group" aria-label={t('phone.compare')} className="mt-2 -mx-4 px-4 flex gap-1.5 overflow-x-auto overscroll-x-contain [scrollbar-width:none]">
          {lines.map(({ id, label, color }) => {
            const on = active.includes(id);
            return (
              <button key={id} type="button" data-line={id} aria-pressed={on} onClick={() => toggle(id)}
                className={`shrink-0 min-h-11 inline-flex items-center gap-2 px-3.5 rounded-full border text-xs whitespace-nowrap ${on ? 'bg-slate-800 border-slate-500 text-white' : 'border-slate-800 text-slate-400'}`}>
                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: color, opacity: on ? 1 : 0.5 }} /><span className={gone.has(id) ? 'line-through opacity-60' : ''}>{label}</span>
              </button>
            );
          })}
        </div>
      )}
      {first && active.length > 0 && (
        <div className="mt-3 space-y-2">
          {active.map((id) => { const l = lines.find((x) => x.id === id); return <Versus key={id} ccy={ctx.currency} sim={ctx.account === 'sim'} name={l.label} color={l.color} result={prices[id] ? versus(last, id) : null} gone={gone.has(id) || !!prices[id]} />; })}
        </div>
      )}
    </div>
  );
}

/** The key figures below the chart. */
function Figures({ ctx, opts, all }) {
  const items = (opts ? kpiFigures(ctx, opts) : all).filter((k) => !ON_TOP.includes(k.id));
  if (!items.length) return null;
  return (
    <div data-ki="widget:kpis" className="mt-3 pt-3 border-t border-slate-800/70 grid grid-cols-2 gap-3">
      {items.map((k) => <Figure key={k.id} label={k.label} value={k.value} sub={k.sub} cls={k.t != null ? tone(k.t) : ''} />)}
    </div>
  );
}

/** Top of every dashboard on the small screen: value of the depot, today, total gain, then the chart and the key figures of
    the dashboard's own cards (see phoneStart). */
export function PhoneStart({ ctx, chart, figures, withChart, onOpts }) {
  const [own, setOwn] = useState(WIDGETS.value_chart.defaults);   // no such card on the dashboard: nothing to store
  const s = ctx.summary;
  const all = kpiFigures(ctx, { figures: ['gain', ...FEW] });
  const total = all.find((k) => k.id === 'gain');
  return (
    <section data-start className="@container min-w-0 rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
      <div className="text-xs text-slate-500">{t('kpi.depot_value')}</div>
      <div className="text-[2rem] leading-tight font-semibold tabular-nums">{money(s.total_value, ctx.currency)}</div>
      <div className="mt-2 grid grid-cols-2 gap-3">
        <Figure label={t('earn.today')} value={signedMoney(s.day_change_amount, ctx.currency)} sub={<span className={tone(s.day_change_percent)}>{pct(s.day_change_percent)}</span>} cls={tone(s.day_change_amount)} />
        <Figure label={t('phone.gain_total')} value={signedMoney(s.all_time_profit, ctx.currency)} sub={total?.sub} cls={tone(s.all_time_profit)} />
      </div>
      {withChart && <ErrorBoundary><div data-ki="widget:value_chart"><StartChart ctx={ctx} opts={chart ? chart.opts : own} onOpts={chart ? (opts) => onOpts(chart.id, opts) : setOwn} /></div></ErrorBoundary>}
      {(figures || withChart) && <ErrorBoundary resetKey={JSON.stringify(figures?.opts)}><Figures ctx={ctx} opts={figures?.opts} all={all} /></ErrorBoundary>}
    </section>
  );
}

// about how tall each card gets on a phone, until its real height is known
const HEIGHTS = { value_chart: 640, kpis: 300, compare: 640, depot_compare: 720, broker_compare: 480, positions_glance: 420, upcoming: 230, latest: 330,
  position_compare: 560, allocation: 420, movers: 430, monthly: 260, monthly_returns: 830, positions: 640, stock_pnl: 330, trade_stats: 640, costs: 560,
  dividends: 240, risk: 310, activity: 480, strategy: 620, goal: 150 };
const measured = new Map();

/** Builds (and so loads) its content only shortly before it scrolls into view; a box of about its size keeps the place. */
export function Near({ id, type, children }) {
  const ref = useRef(null);
  const [near, setNear] = useState(() => typeof IntersectionObserver === 'undefined');
  useLayoutEffect(() => {
    const el = ref.current;
    if (near) return () => { measured.set(id, el.offsetHeight); };
    const io = new IntersectionObserver((seen) => { if (seen.some((e) => e.isIntersecting)) setNear(true); }, { rootMargin: '600px 0px' });
    io.observe(el);
    return () => io.disconnect();
  }, [near, id]);
  return <div ref={ref} data-near={near} style={near ? undefined : { minHeight: measured.get(id) || HEIGHTS[type] || 300 }}>{near && children}</div>;
}
