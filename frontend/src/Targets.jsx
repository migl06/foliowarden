import { Target } from 'lucide-react';
import { eur, num } from './utils';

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

const times = (n) => (n === 0 ? 'selten (weniger als 1 von 10)' : `${n} von 10`);

function Dots({ counts, colors }) {
  const dots = counts.flatMap((n, i) => Array.from({ length: n }, () => colors[i]));
  return (
    <div className="flex gap-1">
      {dots.map((c, i) => <span key={i} className={`w-3.5 h-3.5 rounded-full ${c}`} />)}
    </div>
  );
}

function TargetRow({ t }) {
  const c = COLORS[t.key] || COLORS.t1;
  const isYear = t.key === 't3';
  const counts = isYear ? outOfTen([t.probability, 100 - t.probability]) : outOfTen([t.probability, t.p_neither, t.p_stop]);
  const colors = isYear ? [c.dot, 'bg-slate-700'] : [c.dot, 'bg-slate-600', 'bg-rose-400'];
  return (
    <div className={`p-3 rounded-xl bg-slate-900/70 border-l-4 ${c.border} space-y-2`}>
      <div className="flex items-baseline gap-2 flex-wrap">
        <span className={`text-xs font-semibold ${c.text}`}>{t.label}</span>
        <span className="text-lg font-bold text-slate-100 tabular-nums">{eur(t.price)}</span>
        <span className={`text-sm font-semibold tabular-nums ${c.text}`}>{t.percent >= 0 ? '+' : ''}{num(t.percent, 1)} %</span>
        <span className={`ml-auto text-xl font-bold ${c.text}`}>{counts[0]} von 10</span>
      </div>
      <Dots counts={counts} colors={colors} />
      <p className="text-xs text-slate-300 leading-relaxed">
        {isYear
          ? <>In <strong>{times(counts[0])}</strong> ähnlichen Fällen hat der Kurs <strong>innerhalb eines Jahres</strong> mindestens einmal {eur(t.price)} erreicht (Durchschnitt der Analysten-Kursziele).</>
          : <>In <strong>{times(counts[0])}</strong> ähnlichen Fällen stieg der Kurs <strong>innerhalb von 4 Wochen</strong> bis {eur(t.price)}.
            {' '}<span className="text-slate-400">{counts[1]}× passierte in der Zeit nichts davon, {counts[2]}× fiel er vorher auf den Stop.</span></>}
      </p>
    </div>
  );
}

/** Price targets and stop as a ladder (highest on top), explained as "x of 10 similar cases". */
export function TargetLadder({ setup }) {
  if (!setup?.targets?.length) return null;
  const ts = [...setup.targets].sort((a, b) => b.price - a.price);
  const s = setup.stop_info || { price: setup.stop_loss, percent: setup.stop_loss_percent };
  const stopCount = outOfTen([s.probability, 100 - (s.probability || 0)])[0];
  return (
    <div className="rounded-2xl bg-slate-950/50 border border-slate-800 p-4 space-y-2">
      <div className="flex items-center gap-2">
        <Target size={16} className="text-sky-400" />
        <h4 className="text-sm font-bold text-slate-100">Kursziele – wie oft wurden sie erreicht?</h4>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-sky-400" />Ziel erreicht</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-slate-600" />nichts davon passiert</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-rose-400" />vorher auf den Stop gefallen</span>
      </div>
      {ts.map((t) => <TargetRow key={t.key} t={t} />)}
      <div className="flex items-center gap-2 py-1 px-1 text-xs text-slate-400">
        <span className="h-px flex-1 bg-slate-700" />
        Kurs jetzt <strong className="text-slate-100 tabular-nums">{eur(setup.current_price)}</strong>
        <span className="h-px flex-1 bg-slate-700" />
      </div>
      <div className={`p-3 rounded-xl bg-slate-900/70 border-l-4 ${COLORS.stop.border}`}>
        <div className="flex items-baseline gap-2 flex-wrap">
          <span className="text-xs font-semibold text-rose-300">Stop-Loss</span>
          <span className="text-lg font-bold text-slate-100 tabular-nums">{eur(s.price)}</span>
          <span className="text-sm font-semibold tabular-nums text-rose-300">-{num(s.percent, 1)} %</span>
        </div>
        <p className="text-xs text-slate-300 leading-relaxed mt-1">
          Deine Notbremse: Fällt der Kurs bis hierhin, verkaufen. Das passierte in <strong>{times(stopCount)}</strong> ähnlichen Fällen, bevor das 1. Kursziel erreicht war.
        </p>
      </div>
      <p className="text-[11px] text-slate-500 leading-relaxed pt-1">
        Wie beim Wetterbericht: „8 von 10“ heißt, dass es in 8 von 10 ähnlichen Situationen so kam – nicht, dass es diesmal sicher so kommt.
        „Ähnlich“ bedeutet: gleiche Abstände zu Ziel und Stop und gleich starke Kursschwankungen. An 10 Jahren echter Kurse geprüft: Die Angaben treffen gut zu.
      </p>
    </div>
  );
}

/** Compact version for list cards and the overview. */
export function TargetChips({ setup, withAnalyst = false }) {
  const ts = (setup?.targets || []).filter((t) => withAnalyst || t.key !== 't3');
  if (!ts.length) return null;
  return (
    <div className={`grid gap-1.5 mt-1 ${ts.length > 2 ? 'grid-cols-3' : 'grid-cols-2'}`}>
      {ts.map((t) => {
        const c = COLORS[t.key] || COLORS.t1;
        const n = t.probability != null ? outOfTen([t.probability, 100 - t.probability])[0] : null;
        return (
          <div key={t.key} className={`rounded-lg px-2 py-1 bg-slate-900/70 border ${c.border}`}>
            <div className={`text-[10px] font-semibold ${c.text}`}>{t.label}</div>
            <div className="text-xs font-bold text-slate-100 tabular-nums">{eur(t.price)} <span className="text-slate-400 font-normal">+{num(t.percent, 1)} %</span></div>
            {n != null && <div className={`text-[11px] font-bold ${c.text}`}>{n} von 10× erreicht{t.key === 't3' ? ' (1 Jahr)' : ' (4 Wo.)'}</div>}
          </div>
        );
      })}
    </div>
  );
}
