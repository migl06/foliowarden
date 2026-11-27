// Android home-screen widgets: push the holdings; DepotWidget.java computes and renders today / total from them
// and refreshes the prices itself (Tradegate) every few minutes while the screen is on.
import { positionMarketClosed } from './tradingCalendar.js';
import { Native, isNative } from './net';
import { getPositions } from './db';

export async function refreshWidget() {
  const bg = typeof window !== 'undefined' && window.DepotBg;
  if (!bg && !isNative) return;
  try {
    const positions = await getPositions();
    const data = JSON.stringify({
      time: new Date().toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }),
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
