import { useMemo, useState } from 'react';
import { Fold } from './Fold';
import { LineChart } from './charts';
import { AlertsPanel } from './Signals';
import { PositionsGlance, Upcoming } from './Glance';
import { WIDGETS, kpiItems, sliceRange } from './widgets';
import { compactEur, eur, pct, shortDate, signedEur, tone } from './utils';

const Block = ({ title, children }) => (
  <section className="@container min-w-0 rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
    {title && <h3 className="text-sm font-medium text-slate-200 mb-2">{title}</h3>}
    {children}
  </section>
);

const RANGES = [['1W', '1 W'], ['1M', '1 M'], ['3M', '3 M'], ['1Y', '1 J'], ['MAX', 'Alles']];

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
  const items = kpiItems(ctx).filter((k) => ['Offene Positionen', 'Verkauft', 'Freies Geld', 'Dividenden p. a.'].includes(k.label));
  return (
    <Block>
      <div className="text-xs text-slate-500">Depotwert</div>
      <div className="text-[2rem] leading-tight font-semibold tabular-nums">{eur(s.total_value)}</div>
      <div className="mt-2 grid grid-cols-2 gap-3">
        <div><div className="text-xs text-slate-500">Heute</div><div className={`text-sm font-medium tabular-nums ${tone(s.day_change_amount)}`}>{signedEur(s.day_change_amount)} · {pct(s.day_change_percent)}</div></div>
        <div><div className="text-xs text-slate-500">Gewinn gesamt</div><div className={`text-sm font-medium tabular-nums ${tone(s.all_time_profit)}`}>{signedEur(s.all_time_profit)}</div></div>
      </div>
      <div className="mt-4 flex gap-1" role="group" aria-label="Zeitraum">
        {RANGES.map(([v, l]) => <button key={v} aria-pressed={range === v} onClick={() => setRange(v)} className={`flex-1 py-2 rounded-lg text-xs ${range === v ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400'}`}>{l}</button>)}
      </div>
      {data.length ? <>
        <div className="text-xs text-slate-500 mt-2 mb-1">Gewinn im Zeitraum <span className={`font-medium tabular-nums ${tone(gain)}`}>{signedEur(gain)}</span></div>
        <LineChart data={data} series={[{ key: 'gain', label: 'Gewinn', color: gain < 0 ? '#fb7185' : '#34d399', area: true }]} height={170} zeroLine xFormat={shortDate} yFormat={compactEur} tipFormat={signedEur} />
      </> : <p className="text-xs text-slate-500 py-8 text-center">Für diesen Zeitraum gibt es noch keinen Verlauf.</p>}
      <div className="mt-3 pt-3 border-t border-slate-800/70 grid grid-cols-3 gap-2">
        {items.map((k) => <div key={k.label} className="min-w-0"><div className="text-[11px] text-slate-500 truncate">{k.label === 'Offene Positionen' ? 'Offen' : k.label}</div><div className={`text-sm font-medium tabular-nums ${k.t != null ? tone(k.t) : ''}`}>{k.value}</div></div>)}
      </div>
    </Block>
  );
}

function Signals({ ctx }) {
  const alerts = ctx.advisor?.data?.alerts || [];
  const todo = alerts.filter((a) => a.action !== 'INFO');
  const unread = ctx.advisor?.data?.unread || 0;
  return (
    <div id="signals-panel" className="scroll-mt-20">
      <Fold title="Signale & Hinweise" hint={(todo[0] || alerts[0])?.title || (ctx.advisor?.data ? 'Gerade kein Handlungsbedarf' : 'Lade …')} open={ctx.signalsOpen} onToggle={ctx.setSignalsOpen}
        badge={unread > 0 && <span className="text-[11px] px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300">{unread} neu</span>}>
        <div className="-mx-4 -mb-4"><AlertsPanel ctx={ctx} /></div>
      </Fold>
    </div>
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
      {!sim && <Signals ctx={ctx} />}
      <Hero ctx={ctx} />
      <Block title={`Positionen (${ctx.positions.length})`}><PositionsGlance ctx={ctx} dense /></Block>
      <Block title="Steht an"><Upcoming ctx={ctx} max={4} /></Block>
      <Block title="Vergleich"><Compare ctx={ctx} opts={{ range: 'SIM', view: 'depots', compact: true }} /></Block>
      {rest.length > 0 && <h2 className="text-sm text-slate-400 pt-2 px-1">Mehr zum Aufklappen</h2>}
      {rest.map((w) => {
        const def = WIDGETS[w.type], Comp = def.Comp;
        const title = (ctx.book === 'live' && def.liveTitle) || (sim && def.simTitle) || (w.type === 'value_chart' ? 'Verlauf im Detail' : w.type === 'kpis' ? 'Alle Kennzahlen' : def.title);
        return <Fold key={w.id} title={title}><Comp ctx={ctx} opts={w.opts} onOpts={(opts) => onOpts(w.id, opts)} /></Fold>;
      })}
      {sim && <Fold title="Über dieses Depot">{ctx.simPanel}</Fold>}
    </div>
  );
}
