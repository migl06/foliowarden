import { useMemo, useState } from 'react';
import { Fold } from './Fold';
import { LineChart } from './charts';
import { PositionsGlance, Upcoming } from './Glance';
import { WIDGETS, kpiItems, sliceRange } from './widgets';
import { compactEur, eur, pct, shortDate, signedEur, tone } from './utils';
import { t } from './i18n';

const Block = ({ title, children }) => (
  <section className="@container min-w-0 rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
    {title && <h3 className="text-sm font-medium text-slate-200 mb-2">{title}</h3>}
    {children}
  </section>
);

const RANGES = ['1W', '1M', '3M', '1Y', 'MAX'];

/** Value of the depot, today, total, and the gain over the chosen period. */
function Hero({ ctx }) {
  const [range, setRange] = useState('3M');
  const s = ctx.summary;
  const data = useMemo(() => {
    const pts = sliceRange(ctx.history, { range });
    if (pts.length < 2) return [];
    const base = pts[0] === ctx.history[0] ? 0 : pts[0].profit;   // from the first day on everything counts
    return pts.map((p) => ({ date: p.date, gain: p.profit - base }));
  }, [ctx.history, range]);
  const gain = data[data.length - 1]?.gain;
  const items = kpiItems(ctx).filter((k) => ['open', 'sold', 'cash', 'dividends'].includes(k.id));
  return (
    <Block>
      <div className="text-xs text-slate-500">{t('kpi.depot_value')}</div>
      <div className="text-[2rem] leading-tight font-semibold tabular-nums">{eur(s.total_value)}</div>
      <div className="mt-2 grid grid-cols-2 gap-3">
        <div><div className="text-xs text-slate-500">{t('earn.today')}</div><div className={`text-sm font-medium tabular-nums ${tone(s.day_change_amount)}`}>{signedEur(s.day_change_amount)} · {pct(s.day_change_percent)}</div></div>
        <div><div className="text-xs text-slate-500">{t('phone.gain_total')}</div><div className={`text-sm font-medium tabular-nums ${tone(s.all_time_profit)}`}>{signedEur(s.all_time_profit)}</div></div>
      </div>
      <div className="mt-4 flex gap-1" role="group" aria-label={t('common.period')}>
        {RANGES.map((v) => <button key={v} aria-pressed={range === v} onClick={() => setRange(v)} className={`flex-1 py-2 rounded-lg text-xs ${range === v ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400'}`}>{t(`range.${v}`)}</button>)}
      </div>
      {data.length ? <>
        <div className="text-xs text-slate-500 mt-2 mb-1">{t('phone.gain_period')}{' '}<span className={`font-medium tabular-nums ${tone(gain)}`}>{signedEur(gain)}</span></div>
        <LineChart data={data} series={[{ key: 'gain', label: t('common.gain'), color: gain < 0 ? '#fb7185' : '#34d399', area: true }]} height={170} zeroLine xFormat={shortDate} yFormat={compactEur} tipFormat={signedEur} />
      </> : <p className="text-xs text-slate-500 py-8 text-center">{t('phone.no_history')}</p>}
      <div className="mt-3 pt-3 border-t border-slate-800/70 grid grid-cols-3 gap-2">
        {items.map((k) => <div key={k.id} className="min-w-0"><div className="text-[11px] text-slate-500 truncate">{k.id === 'open' ? t('phone.open') : k.label}</div><div className={`text-sm font-medium tabular-nums ${k.t != null ? tone(k.t) : ''}`}>{k.value}</div></div>)}
      </div>
    </Block>
  );
}

// shown in full further up, so they do not come again in the folded list
const ON_TOP = ['positions_glance', 'upcoming', 'depot_compare'];

/** Start page for the small screen: the essentials open, every other card of the user's dashboard folded underneath. */
export function PhoneHome({ ctx, widgets, onOpts }) {
  const sim = ctx.account === 'sim';
  const rest = widgets.filter((w) => WIDGETS[w.type] && !ON_TOP.includes(w.type));
  const Compare = WIDGETS.depot_compare.Comp;
  return (
    <div className="space-y-3">
      <Hero ctx={ctx} />
      <Block title={t('phone.positions_n', { length: ctx.positions.length })}><PositionsGlance ctx={ctx} dense /></Block>
      <Block title={t('widget.upcoming')}><Upcoming ctx={ctx} max={4} /></Block>
      <Block title={t('phone.compare')}><Compare ctx={ctx} opts={{ range: 'SIM', view: 'depots', compact: true }} /></Block>
      {rest.length > 0 && <h2 className="text-sm text-slate-400 pt-2 px-1">{t('phone.more_fold')}</h2>}
      {rest.map((w) => {
        const def = WIDGETS[w.type], Comp = def.Comp;
        const title = (ctx.book === 'live' && def.liveTitle) || (sim && def.simTitle) || (w.type === 'value_chart' ? t('phone.history_detail') : w.type === 'kpis' ? t('phone.all_kpis') : def.title);
        return <Fold key={w.id} title={title}><Comp ctx={ctx} opts={w.opts} onOpts={(opts) => onOpts(w.id, opts)} /></Fold>;
      })}
      {sim && <Fold title={t('phone.about')}>{ctx.simPanel}</Fold>}
    </div>
  );
}
