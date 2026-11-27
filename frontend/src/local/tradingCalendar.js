// Börsenkalender (Xetra/Tradegate = "TG"): an Wochenenden und Feiertagen gibt es keine Tagesänderung.
// US- und Schweizer Aktien folgen dem Kalender ihrer Heimatbörse (Thanksgiving, Auffahrt, ...): dann zeigt Tradegate
// nur Market-Maker-Kurse mit breiter Spanne. Spiegel von backend/trading_calendar.py und backend/market_calendar.py.
const D = 864e5;
const utc = (y, m, d) => Date.UTC(y, m - 1, d);

const easter = (y) => {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
  return new Date(Date.UTC(y, Math.floor(n / 31) - 1, (n % 31) + 1));
};

/** n-th weekday (0 = Sunday) of a month; n = -1 is the last one. */
const nthWeekday = (y, m, wd, n) => {
  if (n > 0) return utc(y, m, 1 + ((wd - new Date(utc(y, m, 1)).getUTCDay() + 7) % 7) + 7 * (n - 1));
  const last = utc(y, m + 1, 0);
  return last - ((new Date(last).getUTCDay() - wd + 7) % 7) * D;
};
/** NYSE: a holiday on Saturday is taken on Friday, on Sunday on Monday. */
const usObserved = (t) => { const w = new Date(t).getUTCDay(); return w === 6 ? t - D : w === 0 ? t + D : t; };

const holidayCache = {};
function holidays(ex, y) {
  const key = `${ex}${y}`;
  if (holidayCache[key]) return holidayCache[key];
  const e = easter(y).getTime();
  const common = [e - 2 * D, e + D]; // Karfreitag, Ostermontag
  let h;
  if (ex === 'US') {
    h = [nthWeekday(y, 1, 1, 3), nthWeekday(y, 2, 1, 3), e - 2 * D, nthWeekday(y, 5, 1, -1), usObserved(utc(y, 6, 19)), usObserved(utc(y, 7, 4)),
      nthWeekday(y, 9, 1, 1), nthWeekday(y, 11, 4, 4), usObserved(utc(y, 12, 25))];
    if (new Date(utc(y, 1, 1)).getUTCDay() !== 6) h.push(usObserved(utc(y, 1, 1))); // New Year on a Saturday is not made up on the Friday before
  } else if (ex === 'CH') {
    h = [...common, utc(y, 1, 1), utc(y, 1, 2), utc(y, 5, 1), e + 39 * D, e + 50 * D, utc(y, 8, 1), utc(y, 12, 24), utc(y, 12, 25), utc(y, 12, 26), utc(y, 12, 31)];
  } else {
    h = [...common, utc(y, 1, 1), utc(y, 5, 1), utc(y, 12, 24), utc(y, 12, 25), utc(y, 12, 26), utc(y, 12, 31)];
  }
  return (holidayCache[key] = new Set(h));
}

const berlinDay = (date) => {
  const [y, m, d] = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Berlin' }).format(date).split('-').map(Number);
  return { y, t: utc(y, m, d), wd: new Date(utc(y, m, d)).getUTCDay() };
};

/** Does the exchange ("TG", "US" or "CH") trade on this (German) date? */
export function exchangeTrades(ex, date = new Date()) {
  const { y, t, wd } = berlinDay(date);
  return wd !== 0 && wd !== 6 && !holidays(ex, y).has(t);
}

export const isTradingDay = (date = new Date()) => exchangeTrades('TG', date);

/** Calendar of a position's home market: US and Swiss stocks have their own holidays, everything else the German one. */
export const homeExchange = (isin) => { const p = String(isin || '').slice(0, 2).toUpperCase(); return p === 'US' ? 'US' : p === 'CH' ? 'CH' : 'TG'; };

/** The position's home market does not trade today: no day change. */
export const homeMarketClosed = (isin, date = new Date()) => !exchangeTrades(homeExchange(isin), date);

/** Tradegate is only a real price while the home market trades too; otherwise US/Swiss stocks take Yahoo (live or last close). */
export function tradegateUsable(isin, date = new Date()) {
  const ex = homeExchange(isin);
  if (ex === 'TG' || [0, 6].includes(berlinDay(date).wd)) return true; // at the weekend Tradegate's last trade is the close
  return exchangeTrades('TG', date) && exchangeTrades(ex, date);
}
