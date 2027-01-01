// The short notes that go with the chosen currency (Settings → Currency).
import { CalendarOff } from 'lucide-react';
import { useData } from './cache';
import { EURO, SWITCH, currencyName } from './currency';
import { t } from './i18n';
import { money } from './utils';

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

/** What a broker wrote in another currency than the one shown: "US$1,100.00 at 1.1000". */
export function Written({ tx, ccy = EURO }) {
  if (!tx.orig_currency || tx.orig_currency === ccy) return null;
  return (
    <div data-written className="text-[11px] font-normal text-slate-500" title={t(tx.orig_source === 'bank' ? 'currency.written_bank' : 'currency.written_ecb')}>
      {t('currency.written', { amount: money(tx.orig_amount, tx.orig_currency), rate: { n: tx.orig_rate, d: 4 } })}
    </div>
  );
}

/** For what is always in euro (the simulation, AI cards): says so while another currency is chosen. */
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
