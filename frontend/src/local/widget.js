// Android home-screen widgets: push every depot that has data. Of the real one the holdings: WidgetDepot.java computes today / total from
// them, and DepotWidget.java refreshes the prices itself (Tradegate) every few minutes while the screen is on. In another currency these
// prices stay in euro, with the rates of now and of yesterday beside them; what the shares cost is converted here, the widget could not. The others are the PC's
// copy of the last sync: finished figures with the time of that copy (at), which no refresh on the phone makes newer.
import { positionMarketClosed, tradegateHolidays } from './tradingCalendar.js';
import { Native, isNative } from './net';
import { getPositions, getTransactions, kvGet } from './db';
import { localDay, sharesBoughtToday } from './trades';
import { view as depotMarks } from './depotMarks';
import { currentDay } from './simDay';
import { DEPOTS, kindOf } from '../depots.js';
import { locale, moneyFormat, t, widgetForms } from '../i18n';
import * as CV from './converted';
import { EURO } from '../currency.js';

// texts of the widget, the notification channels and the broker window, see Texts.java
const TEXTS = ['updated', 'today', 'total', 'position', 'open_app', 'locked', 'capture', 'cancel', 'sign_in', 'pair_data_missing', 'pc_unreachable',
  'channel_alerts', 'channel_alerts_text', 'channel_info', 'channel_info_text', 'thousand', 'million', 'billion',
  'simulation', 'real', 'depot', 'value', 'positions', 'movers', 'gainers', 'losers', 'all_depots', 'depot_gone', 'no_positions', 'no_movers', 'next_view', 'previous_view', 'widget_depot', 'widget_figures', 'widget_two', 'widget_save', 'widget_locked', 'widget_none', 'widgets'];
/** money: how amounts of the chosen currency are written; none for euro. forms: numbers, dates and times of the region (Forms.java). */
const nativeTexts = (ccy) => ({ locale: locale(), money: ccy === EURO ? {} : { [ccy]: moneyFormat(ccy) }, euro: moneyFormat(EURO).pattern, percent: widgetForms().percent, forms: widgetForms(),
  ...Object.fromEntries(TEXTS.map((k) => [k, t(`native.${k}`)])) });

/** Today's change as in the app's summary (portfolio.js): from the close before, for shares bought today from their price; none (prev 0) while nothing trades. */
const real = async (positions, booked, fx) => {
  const boughtToday = sharesBoughtToday(CV.bookings(booked, fx)), costs = await CV.holdings(positions, fx), now = fx?.latest();
  return {
    ...(fx ? { currency: fx.ccy, rate: now.rate, rate_before: CV.before(fx).rate, rate_at: Date.parse(now.day) } : {}),
    at: Date.now(),
    today: localDay(),
    holdings: positions.map((p, i) => [p, costs[i]]).filter(([p]) => Number(p.shares) > 0).map(([p, cost]) => {
      const shares = Number(p.shares), buy = Number(cost.buy_price) || 0, price = Number(p.current_price) || (fx ? buy / now.rate : buy);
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
  const [positions, transactions, snap, { marks }, fx] = await Promise.all([getPositions(), getTransactions(null, null), kvGet('sim_snapshot', null), depotMarks(), CV.depot().catch(() => null)]);
  const depots = await Promise.all(DEPOTS.map(async (d) => {
    let data = null;
    try { data = d.id === 'real' ? await real(positions, transactions, fx) : copied(snap, d.id); } catch { /* a broken copy must not take the other depots along */ }
    return data && (!data.holdings || data.holdings.length) ? { id: d.id, name: t(d.label), kind: kindOf(marks, d.id), ...data } : null;
  }));
  return { texts: nativeTexts(fx?.ccy || EURO), holidays: tradegateHolidays(), depots: depots.filter(Boolean) };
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
