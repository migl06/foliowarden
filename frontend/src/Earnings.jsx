import { formatEarningsInfo, eur, shortDate } from './utils';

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

export function DividendBadge({ exDate, payDate, daysEx, daysPay, payout, compact = false }) {
  if (!exDate && !payDate) return null;

  let label = '';
  let isSoon = false;

  if (daysEx != null && daysEx >= 0) {
    if (daysEx === 0) {
      label = 'Ex heute!';
      isSoon = true;
    } else if (daysEx === 1) {
      label = 'Ex morgen';
      isSoon = true;
    } else if (daysEx <= 14) {
      label = `Ex in ${daysEx}d`;
      isSoon = true;
    } else {
      label = `Ex ${shortDate(exDate)}`;
    }
  } else if (daysPay != null && daysPay >= 0) {
    if (daysPay === 0) {
      label = 'Zahltag heute!';
      isSoon = true;
    } else if (daysPay === 1) {
      label = 'Zahltag morgen';
      isSoon = true;
    } else if (daysPay <= 14) {
      label = `Zahltag in ${daysPay}d`;
      isSoon = true;
    } else {
      label = `Zahltag ${shortDate(payDate)}`;
    }
  } else {
    return null;
  }

  const payoutStr = payout && payout > 0 ? ` · ca. ${eur(payout)}` : '';
  const cls = isSoon
    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
    : 'bg-teal-500/10 text-teal-300 border-teal-500/30';

  return (
    <span
      title={`Dividende: ${exDate ? `Ex-Tag: ${exDate}` : ''} ${payDate ? `· Zahltag: ${payDate}` : ''} ${payout ? `· Betrag: ${eur(payout)}` : ''}`}
      className={`inline-flex items-center gap-1 font-medium rounded-md border shrink-0 ${cls} ${
        compact ? 'text-[10px] px-1.5 py-0.2 leading-tight' : 'text-[11px] px-2 py-0.5'
      }`}
    >
      <span className="text-[10px]">💰</span>
      <span className="font-semibold">{label}{payoutStr}</span>
    </span>
  );
}
