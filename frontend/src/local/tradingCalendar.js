// Börsenkalender (Xetra/Tradegate = "TG"): an Wochenenden und Feiertagen gibt es keine Tagesänderung.
// US- und Schweizer Aktien haben zusätzlich ihren eigenen Kalender: handelt nur ihre Heimatbörse (deutscher Feiertag),
// kommt der Kurs von Yahoo statt vom stehenden Tradegate. Spiegel von backend/trading_calendar.py.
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

/** Weekday holidays of Tradegate from today on (yyyy-mm-dd, German date), for the native widget refresh. */
export function tradegateHolidays(from = new Date(), days = 366) {
  const { t } = berlinDay(from), out = [];
  for (let i = 0; i < days; i++) {
    const noon = new Date(t + i * D + D / 2), wd = noon.getUTCDay();
    if (wd !== 0 && wd !== 6 && !exchangeTrades('TG', noon)) out.push(noon.toISOString().slice(0, 10));
  }
  return out;
}

/** Calendar of a position's home market: US and Swiss stocks have their own holidays, everything else the German one. */
export const homeExchange = (isin) => { const p = String(isin || '').slice(0, 2).toUpperCase(); return p === 'US' ? 'US' : p === 'CH' ? 'CH' : 'TG'; };

/** Nothing trades in this position today (neither Tradegate nor its home market): no day change. On a US holiday
 *  Tradegate still quotes US stocks and they stay tradable at the broker, so their price and day change are real. */
export const positionMarketClosed = (isin, date = new Date()) => !(exchangeTrades('TG', date) || exchangeTrades(homeExchange(isin), date));

/** Tradegate is the price while it trades, also on US/Swiss holidays. Only when it is shut on a weekday (German holiday)
 *  but the US/Swiss exchange trades, Tradegate is stale and those stocks take Yahoo (live). */
export function tradegateUsable(isin, date = new Date()) {
  if ([0, 6].includes(berlinDay(date).wd) || exchangeTrades('TG', date)) return true;
  return !exchangeTrades(homeExchange(isin), date);
}
