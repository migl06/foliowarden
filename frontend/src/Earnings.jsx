import { formatEarningsInfo } from './utils';

export function EarningsBadge({ dateStr, compact = false, showLabel = true }) {
  const info = formatEarningsInfo(dateStr);
  if (!info) return null;
  const cls = info.isToday
    ? 'bg-rose-500/20 text-rose-300 border-rose-500/40 animate-pulse'
    : info.isTomorrow || (info.days != null && info.days <= 7)
    ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
    : 'bg-slate-800/80 text-slate-300 border-slate-700/60';

  return (
    <span
      title={`Nächste Quartalszahlen: ${info.fullText}`}
      className={`inline-flex items-center gap-1 font-medium rounded-md border shrink-0 ${cls} ${
        compact ? 'text-[10px] px-1.5 py-0.2 leading-tight' : 'text-[11px] px-2 py-0.5'
      }`}
    >
      <span className="text-[10px]">📅</span>
      {showLabel && <span className="opacity-75">Q-Zahlen:</span>}
      <span className="font-semibold">{info.label}</span>
      {info.sub && <span className="opacity-70 text-[9px] font-normal">({info.sub})</span>}
    </span>
  );
}
