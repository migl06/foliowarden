// Android home-screen widgets: push the holdings; DepotWidget.java computes and renders today / total from them
// and refreshes the prices itself (Tradegate) every few minutes while the screen is on.
import { positionMarketClosed, tradegateHolidays } from './tradingCalendar.js';
import { Native, isNative } from './net';
import { getPositions } from './db';
import { LOCALES } from '../locales/index.js';
import { date, getLang, locale, t } from '../i18n';

// texts of the widget, the notification channels and the broker window, see Texts.java
const TEXTS = ['updated', 'today', 'total', 'position', 'open_app', 'locked', 'capture', 'cancel', 'sign_in', 'pair_data_missing', 'pc_unreachable',
  'channel_alerts', 'channel_alerts_text', 'channel_info', 'channel_info_text'];
const nativeTexts = () => ({ locale: locale(), euro: LOCALES[getLang()]._meta.euro, percent: LOCALES[getLang()]._meta.percent,
  ...Object.fromEntries(TEXTS.map((k) => [k, t(`native.${k}`)])) });

export async function refreshWidget() {
  const bg = typeof window !== 'undefined' && window.DepotBg;
  if (!bg && !isNative) return;
  try {
    const positions = await getPositions();
    const data = JSON.stringify({
      texts: nativeTexts(),
      time: date(new Date(), 'time'),
      holidays: tradegateHolidays(),
      holdings: positions.filter((p) => Number(p.shares) > 0).map((p) => {
        const price = Number(p.current_price || p.buy_price) || 0;
        // same day change as the app's summary: shares x day_change_amount (per share)
        return { isin: p.isin, name: p.name, shares: Number(p.shares), price, prev: price - (positionMarketClosed(p.isin) ? 0 : Number(p.day_change_amount) || 0),
          buy_price: Number(p.buy_price) || 0 };
      }),
    });
    if (bg?.updateWidget) bg.updateWidget(data);
    else await Native.updateWidget({ data });
  } catch { /* widget is optional */ }
}
