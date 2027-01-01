import { Target } from 'lucide-react';
import { money, num, pct } from './utils';
import { percent, t } from './i18n';
import { Rich } from './lang';

const COLORS = {
  t3: { text: 'text-emerald-300', dot: 'bg-emerald-400', border: 'border-emerald-500/40' },
  t2: { text: 'text-violet-300', dot: 'bg-violet-400', border: 'border-violet-500/40' },
  t1: { text: 'text-sky-300', dot: 'bg-sky-400', border: 'border-sky-500/40' },
  stop: { text: 'text-rose-300', dot: 'bg-rose-400', border: 'border-rose-500/40' },
};

/** Percentages -> whole counts out of 10 that add up to 10 (largest remainder). */
function outOfTen(parts) {
  const raw = parts.map((p) => Math.max(0, p || 0) / 10);
  const base = raw.map(Math.floor);
  let rest = 10 - base.reduce((a, b) => a + b, 0);
  raw.map((r, i) => [r - base[i], i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (rest > 0) { base[i]++; rest--; } });
  return base;
}

const times = (n) => (n === 0 ? t('targets.rare') : t('targets.of_ten', { n }));
const targetLabel = (x) => (x.key === 't3' ? t('targets.analyst') : x.key === 't2' ? t('targets.second') : t('targets.first'));

function Dots({ counts, colors }) {
  const dots = counts.flatMap((n, i) => Array.from({ length: n }, () => colors[i]));
  return (
    <div className="flex gap-1">
      {dots.map((c, i) => <span key={i} className={`w-3.5 h-3.5 rounded-full ${c}`} />)}
    </div>
  );
}

function TargetRow({ target, ccy }) {
  const c = COLORS[target.key] || COLORS.t1;
  const isYear = target.key === 't3';
  const counts = isYear ? outOfTen([target.probability, 100 - target.probability]) : outOfTen([target.probability, target.p_neither, target.p_stop]);
  const colors = isYear ? [c.dot, 'bg-slate-700'] : [c.dot, 'bg-slate-600', 'bg-rose-400'];
  return (
    <div className={`p-3 rounded-xl bg-slate-900/70 border-l-4 ${c.border} space-y-2`}>
      <div className="flex items-baseline gap-2 flex-wrap">
        <span className={`text-xs font-semibold ${c.text}`}>{targetLabel(target)}</span>
        <span className="text-lg font-bold text-slate-100 tabular-nums">{money(target.price, ccy)}</span>
        <span className={`text-sm font-semibold tabular-nums ${c.text}`}>{pct(target.percent)}</span>
        <span className={`ml-auto text-xl font-bold ${c.text}`}>{t('targets.of_ten', { n: counts[0] })}</span>
      </div>
      <Dots counts={counts} colors={colors} />
      <p className="text-xs text-slate-300 leading-relaxed">
        {isYear
          ? <Rich k="targets.year" vars={{ times: times(counts[0]), price: money(target.price, ccy) }} />
          : <><Rich k="targets.weeks" vars={{ times: times(counts[0]), price: money(target.price, ccy) }} />
            {' '}<span className="text-slate-400">{t('targets.rest', { neither: counts[1], stop: counts[2] })}</span></>}
      </p>
    </div>
  );
}

/** Price targets and stop as a ladder (highest on top), explained as "x of 10 similar cases". ccy: what the prices are in. */
export function TargetLadder({ setup, ccy }) {
  if (!setup?.targets?.length) return null;
  const ts = [...setup.targets].sort((a, b) => b.price - a.price);
  const s = setup.stop_info || { price: setup.stop_loss, percent: setup.stop_loss_percent };
  const stopCount = outOfTen([s.probability, 100 - (s.probability || 0)])[0];
  return (
    <div className="rounded-2xl bg-slate-950/50 border border-slate-800 p-4 space-y-2">
      <div className="flex items-center gap-2">
        <Target size={16} className="text-sky-400" />
        <h4 className="text-sm font-bold text-slate-100">{t('targets.title')}</h4>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-sky-400" />{t('targets.hit')}</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-slate-600" />{t('targets.neither')}</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-rose-400" />{t('targets.stopped')}</span>
      </div>
      {ts.map((x) => <TargetRow key={x.key} target={x} ccy={ccy} />)}
      <div className="flex items-center gap-2 py-1 px-1 text-xs text-slate-400">
        <span className="h-px flex-1 bg-slate-700" />
        {t('targets.price_now')} <strong className="text-slate-100 tabular-nums">{money(setup.current_price, ccy)}</strong>
        <span className="h-px flex-1 bg-slate-700" />
      </div>
      <div className={`p-3 rounded-xl bg-slate-900/70 border-l-4 ${COLORS.stop.border}`}>
        <div className="flex items-baseline gap-2 flex-wrap">
          <span className="text-xs font-semibold text-rose-300">{t('targets.stop_loss')}</span>
          <span className="text-lg font-bold text-slate-100 tabular-nums">{money(s.price, ccy)}</span>
          <span className="text-sm font-semibold tabular-nums text-rose-300">-{percent(num(s.percent))}</span>
        </div>
        <p className="text-xs text-slate-300 leading-relaxed mt-1">
          <Rich k="targets.stop_text" vars={{ times: times(stopCount) }} />
        </p>
      </div>
      <p className="text-[11px] text-slate-500 leading-relaxed pt-1">
        {t('targets.explain')}
      </p>
    </div>
  );
}

/** Compact version for list cards and the overview. */
export function TargetChips({ setup, ccy, withAnalyst = false }) {
  const ts = (setup?.targets || []).filter((x) => withAnalyst || x.key !== 't3');
  if (!ts.length) return null;
  return (
    <div className={`tiles grid gap-1.5 mt-1 ${ts.length > 2 ? 'grid-cols-3' : 'grid-cols-2'}`}>
      {ts.map((x) => {
        const c = COLORS[x.key] || COLORS.t1;
        const n = x.probability != null ? outOfTen([x.probability, 100 - x.probability])[0] : null;
        return (
          <div key={x.key} className={`rounded-lg px-2 py-1 bg-slate-900/70 border ${c.border}`}>
            <div className={`text-[10px] font-semibold ${c.text}`}>{targetLabel(x)}</div>
            <div className="text-xs font-bold text-slate-100 tabular-nums">{money(x.price, ccy)} <span className="text-slate-400 font-normal">+{percent(num(x.percent))}</span></div>
            {n != null && <div className={`text-[11px] font-bold ${c.text}`}>{t(x.key === 't3' ? 'targets.reached_year' : 'targets.reached_weeks', { n })}</div>}
          </div>
        );
      })}
    </div>
  );
}
