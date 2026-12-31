// The short notes that go with the chosen currency (Settings → Currency).
import { CalendarOff } from 'lucide-react';
import { useData } from './cache';
import { EURO, SWITCH, currencyName } from './currency';
import { t } from './i18n';

/** The currency the user chose. What an answer is really in says the answer itself (`currency`, nothing for euro). */
export function useChosenCurrency() {
  const chosen = useData('/api/currency').data?.currency;
  return SWITCH.ready && chosen ? chosen : EURO;
}

/** The newest rate of a currency an answer came in; 1 for euro, undefined while it is not known. */
export function useRate(ccy) {
  const { data } = useData(ccy ? '/api/currency/rate' : '');
  return !ccy ? 1 : data?.currency === ccy ? data.rate ?? undefined : undefined;
}

/** For what is always in euro (the simulation, tax, AI cards): says so while another currency is chosen. */
export function EuroNote({ className = '' }) {
  return useChosenCurrency() === EURO ? null : <span data-euro-note className={`text-xs text-slate-500 ${className}`}>{t('currency.here_euro')}</span>;
}

/** Why the depot is in euro although another currency is chosen. */
export function MissingRate() {
  const ccy = useChosenCurrency();
  const { data } = useData(ccy === EURO ? '' : '/api/currency/rate');
  if (ccy === EURO || data?.missing === undefined) return null;
  return (
    <p data-missing-rate role="status" className="mb-3 rounded-xl border border-amber-500/30 bg-amber-500/[0.08] px-3 py-2 text-xs text-amber-200">
      {data.missing ? t('currency.missing', { name: currencyName(ccy), day: { date: data.missing } }) : t('currency.no_rate')}
    </p>
  );
}

/** Beside a position whose purchase day is not known. */
export const CostDay = ({ of: p }) => (p?.cost_day_missing ? (
  <span data-cost-day title={t('currency.cost_day')} className="inline-flex items-center gap-1 text-[11px] text-amber-300/80 whitespace-nowrap"><CalendarOff size={11} />{t('currency.cost_day_short')}</span>
) : null);
