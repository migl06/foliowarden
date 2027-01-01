import { formatEarningsInfo, money, shortDate } from './utils';
import { t, date } from './i18n';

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
      title={t('earn.next', { fullText: info.fullText })}
      className={`inline-flex items-center gap-1 font-medium rounded-md border shrink-0 ${cls} ${
        compact ? 'text-[10px] px-1.5 py-0.2 leading-tight' : 'text-[11px] px-2 py-0.5'
      }`}
    >
      {showLabel && <span className="opacity-75">{t('earn.short')}</span>}
      <span className="font-semibold">{info.label}</span>
      {info.sub && <span className="opacity-70 text-[9px] font-normal">({info.sub})</span>}
    </span>
  );
}

export function DividendBadge({ exDate, payDate, daysEx, daysPay, payout, ccy, compact = false }) {
  if (!exDate && !payDate) return null;

  let label = '';
  let isSoon = false;

  if (daysEx != null && daysEx >= 0) {
    if (daysEx === 0) {
      label = t('div.ex_today');
      isSoon = true;
    } else if (daysEx === 1) {
      label = t('div.ex_tomorrow');
      isSoon = true;
    } else if (daysEx <= 14) {
      label = t('div.ex_in', { daysEx });
      isSoon = true;
    } else {
      label = t('div.ex_on', { exDate: shortDate(exDate) });
    }
  } else if (daysPay != null && daysPay >= 0) {
    if (daysPay === 0) {
      label = t('div.pay_today');
      isSoon = true;
    } else if (daysPay === 1) {
      label = t('div.pay_tomorrow');
      isSoon = true;
    } else if (daysPay <= 14) {
      label = t('div.pay_in', { daysPay });
      isSoon = true;
    } else {
      label = t('div.pay_on', { payDate: shortDate(payDate) });
    }
  } else {
    return null;
  }

  const payoutStr = payout && payout > 0 ? ` · ${t('div.about', { eur: money(payout, ccy) })}` : '';
  const cls = isSoon
    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
    : 'bg-teal-500/10 text-teal-300 border-teal-500/30';

  return (
    <span
      title={`${t('div.title')}: ${[exDate && t('div.ex', { date: date(exDate) }), payDate && t('div.pay', { date: date(payDate) }), payout && t('div.amount', { eur: money(payout, ccy) })].filter(Boolean).join(' · ')}`}
      className={`inline-flex items-center gap-1 font-medium rounded-md border shrink-0 ${cls} ${
        compact ? 'text-[10px] px-1.5 py-0.2 leading-tight' : 'text-[11px] px-2 py-0.5'
      }`}
    >
      <span className="font-semibold">{label}{payoutStr}</span>
    </span>
  );
}
