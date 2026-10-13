import { Target } from 'lucide-react';
import { eur, num } from './utils';

const COLORS = {
  t3: { text: 'text-emerald-300', bar: 'bg-emerald-400', border: 'border-emerald-500/40' },
  t2: { text: 'text-violet-300', bar: 'bg-violet-400', border: 'border-violet-500/40' },
  t1: { text: 'text-sky-300', bar: 'bg-sky-400', border: 'border-sky-500/40' },
  stop: { text: 'text-rose-300', bar: 'bg-rose-400', border: 'border-rose-500/40' },
};

function Row({ c, label, sub, price, pctText, prob, note, horizon }) {
  return (
    <div className={`flex items-center gap-3 p-3 rounded-xl bg-slate-900/70 border-l-4 ${c.border}`}>
      <div className="min-w-0 flex-1">
        <div className={`text-xs font-semibold ${c.text}`}>{label}</div>
        <div className="flex items-baseline gap-2 flex-wrap">
          <span className="text-lg sm:text-xl font-bold text-slate-100 tabular-nums">{eur(price)}</span>
          <span className={`text-sm font-semibold tabular-nums ${c.text}`}>{pctText}</span>
        </div>
        <div className="text-[10px] text-slate-500">{sub}{horizon ? ` · ${horizon}` : ''}</div>
      </div>
      {prob != null && (
        <div className="w-28 sm:w-36 shrink-0 text-right">
          <div className={`text-2xl font-bold tabular-nums ${c.text}`}>{num(prob, 0)} %</div>
          <div className="h-1.5 rounded-full bg-slate-800 mt-1 overflow-hidden"><div className={`h-full ${c.bar}`} style={{ width: `${Math.min(100, prob)}%` }} /></div>
          <div className="text-[10px] text-slate-500 mt-1 leading-tight">{note}</div>
        </div>
      )}
    </div>
  );
}

/** Price targets and stop as a ladder (highest on top), each with its probability. */
export function TargetLadder({ setup }) {
  if (!setup?.targets?.length) return null;
  const ts = [...setup.targets].sort((a, b) => b.price - a.price);
  const s = setup.stop_info || { price: setup.stop_loss, percent: setup.stop_loss_percent };
  return (
    <div className="rounded-2xl bg-slate-950/50 border border-slate-800 p-4 space-y-2">
      <div className="flex items-center gap-2 mb-1">
        <Target size={16} className="text-sky-400" />
        <h4 className="text-sm font-bold text-slate-100">Kursziele &amp; Wahrscheinlichkeiten</h4>
      </div>
      {ts.map((t) => (
        <Row key={t.key} c={COLORS[t.key] || COLORS.t1} label={t.label} sub={t.source} price={t.price}
          pctText={`${t.percent >= 0 ? '+' : ''}${num(t.percent, 1)} %`} prob={t.probability} note={t.probability_note} horizon={t.horizon} />
      ))}
      <div className="flex items-center gap-2 py-1 px-1 text-xs text-slate-400">
        <span className="h-px flex-1 bg-slate-700" />
        Aktueller Kurs <strong className="text-slate-100 tabular-nums">{eur(setup.current_price)}</strong>
        <span className="h-px flex-1 bg-slate-700" />
      </div>
      <Row c={COLORS.stop} label="Stop-Loss" sub="Absicherung" price={s.price} pctText={`-${num(s.percent, 1)} %`} prob={s.probability} note={s.probability_note} />
      <p className="text-[10px] text-slate-500 leading-relaxed pt-1">
        Wahrscheinlichkeiten aus einem Zufallspfad-Modell mit normaler Aktienrendite und der aktuellen Schwankung dieser Aktie.
        Für das 1. Kursziel im Backtest geprüft (z. B. angezeigt ~70 % → eingetreten ~72 %). Kein Versprechen – nur eine ehrliche Einordnung.
      </p>
    </div>
  );
}

/** Compact version for list cards. */
export function TargetChips({ setup, withAnalyst = false }) {
  const ts = (setup?.targets || []).filter((t) => withAnalyst || t.key !== 't3');
  if (!ts.length) return null;
  return (
    <div className={`grid gap-1.5 mt-1 ${ts.length > 2 ? 'grid-cols-3' : 'grid-cols-2'}`}>
      {ts.map((t) => (
        <div key={t.key} className={`rounded-lg px-2 py-1 bg-slate-900/70 border ${(COLORS[t.key] || COLORS.t1).border}`}>
          <div className={`text-[10px] font-semibold ${(COLORS[t.key] || COLORS.t1).text}`}>{t.label}</div>
          <div className="text-xs font-bold text-slate-100 tabular-nums">{eur(t.price)} <span className="text-slate-400 font-normal">+{num(t.percent, 1)} %</span></div>
          {t.probability != null && <div className={`text-[11px] font-bold tabular-nums ${(COLORS[t.key] || COLORS.t1).text}`}>{num(t.probability, 0)} % Chance{t.key === 't3' ? ' (12 M.)' : ''}</div>}
        </div>
      ))}
    </div>
  );
}
