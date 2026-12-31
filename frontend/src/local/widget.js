// Android home-screen widgets: push every depot that has data. Of the real one the holdings: WidgetDepot.java computes today / total from
// them, and DepotWidget.java refreshes the prices itself (Tradegate) every few minutes while the screen is on. The others are the PC's
// copy of the last sync: finished figures with the time of that copy (at), which no refresh on the phone makes newer.
import { positionMarketClosed, tradegateHolidays } from './tradingCalendar.js';
import { Native, isNative } from './net';
import { getPositions, getTransactions, kvGet } from './db';
import { localDay, sharesBoughtToday } from './trades';
import { view as depotMarks } from './depotMarks';
import { currentDay } from './simDay';
import { DEPOTS, kindOf } from '../depots.js';
import { LOCALES } from '../locales/index.js';
import { getLang, locale, moneyFormat, t } from '../i18n';
import { current as currency } from './currency';

// texts of the widget, the notification channels and the broker window, see Texts.java
const TEXTS = ['updated', 'today', 'total', 'position', 'open_app', 'locked', 'capture', 'cancel', 'sign_in', 'pair_data_missing', 'pc_unreachable',
  'channel_alerts', 'channel_alerts_text', 'channel_info', 'channel_info_text', 'thousand', 'million', 'billion',
  'simulation', 'real', 'depot', 'value', 'positions', 'movers', 'gainers', 'losers', 'all_depots', 'depot_gone', 'no_positions', 'no_movers', 'next_view', 'previous_view', 'widget_depot', 'widget_figures', 'widget_two', 'widget_save', 'widget_locked', 'widget_none', 'widgets'];
/** money: how amounts of the chosen currency are written; none for euro. */
const nativeTexts = (ccy) => ({ locale: locale(), money: ccy === 'EUR' ? {} : { [ccy]: moneyFormat(ccy) }, euro: LOCALES[getLang()]._meta.euro, percent: LOCALES[getLang()]._meta.percent,
  ...Object.fromEntries(TEXTS.map((k) => [k, t(`native.${k}`)])) });

/** Today's change as in the app's summary (portfolio.js): from the close before, for shares bought today from their price; none (prev 0) while nothing trades. */
const real = (positions, transactions) => {
  const boughtToday = sharesBoughtToday(transactions);
  return {
    at: Date.now(),
    today: localDay(),
    holdings: positions.filter((p) => Number(p.shares) > 0).map((p) => {
      const shares = Number(p.shares), buy = Number(p.buy_price) || 0, price = Number(p.current_price || p.buy_price) || 0;
      const closed = positionMarketClosed(p.isin), b = closed ? null : boughtToday(p);
      return { isin: p.isin, name: p.name, shares, price, prev: closed ? 0 : price - (Number(p.day_change_amount) || 0), buy_price: buy,
        ...(b?.shares > 0 ? { bought: Math.min(b.shares, shares), bought_price: b.shares >= shares ? buy : b.amount / b.shares } : {}) };
    }),
  };
};

/** The figures the app shows for a depot copied from the PC; null without a run. */
function copied(snap, book) {
  const account = snap?.books?.[book]?.account;
  const at = new Date(snap?.saved_at).getTime();
  if (!account?.portfolio?.summary || !at) return null;
  const { summary: s, positions } = currentDay({ ...account, snapshot_saved_at: snap.saved_at }).portfolio;
  if (!Number.isFinite(s.total_value)) return null;
  return { at, value: s.total_value, day: s.day_change_amount, day_pct: s.day_change_percent, total: s.all_time_profit, total_pct: s.all_time_profit_percent,
    positions: (positions || []).map((p) => ({ name: p.name, value: p.total_value, day_pct: p.day_change_percent, total_pct: p.profit_loss_percent })) };
}

export async function widgetData() {
  const [positions, transactions, snap, { marks }, ccy] = await Promise.all([getPositions(), getTransactions(null, null), kvGet('sim_snapshot', null), depotMarks(), currency()]);
  const depots = DEPOTS.map((d) => {
    let data = null;
    try { data = d.id === 'real' ? real(positions, transactions) : copied(snap, d.id); } catch { /* a broken copy must not take the other depots along */ }
    return data && (!data.holdings || data.holdings.length) ? { id: d.id, name: t(d.label), kind: kindOf(marks, d.id), ...data } : null;
  });
  return { texts: nativeTexts(ccy), holidays: tradegateHolidays(), depots: depots.filter(Boolean) };
}

export async function refreshWidget() {
  const bg = typeof window !== 'undefined' && window.DepotBg;
  if (!bg && !isNative) return;
  try {
    const data = JSON.stringify(await widgetData());
    if (bg?.updateWidget) bg.updateWidget(data);
    else await Native.updateWidget({ data });
  } catch { /* widget is optional */ }
}
