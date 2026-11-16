// Börsenkalender (Xetra/Tradegate): an Wochenenden und Feiertagen gibt es keine Tagesänderung.
const easter = (y) => {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
  return new Date(Date.UTC(y, Math.floor(n / 31) - 1, (n % 31) + 1));
};

export function isTradingDay(date = new Date()) {
  const [y, m, d] = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Berlin' }).format(date).split('-').map(Number);
  const day = new Date(Date.UTC(y, m - 1, d));
  if (day.getUTCDay() === 0 || day.getUTCDay() === 6) return false;
  const e = easter(y).getTime(), t = day.getTime(), D = 864e5;
  if (t === e - 2 * D || t === e + D) return false; // Karfreitag, Ostermontag
  return !((m === 1 && d === 1) || (m === 5 && d === 1) || (m === 12 && [24, 25, 26, 31].includes(d)));
}
