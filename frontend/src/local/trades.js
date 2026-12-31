// Reading booked transactions: dates, prices paid, and what was bought today.
export function parseDate(s) {
  if (!s) return new Date(0);
  if (s.includes('.')) {
    const [d, m, y] = s.trim().split('.');
    return new Date(Date.UTC(+y, +m - 1, +d));
  }
  const d = new Date(`${s.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? new Date(0) : d;
}
export const dayKey = (s) => parseDate(s).toISOString().slice(0, 10);

/** What a share really cost or brought. An amount without a rate (tax.js) is NaN and must not read as nothing. */
export function effectivePrice(t) {
  if (Number.isNaN(t.total_amount) || Number.isNaN(t.price)) return NaN;
  const sh = Number(t.shares) || 0, tot = Number(t.total_amount) || 0;
  return sh > 0 && tot > 0 ? tot / sh : Number(t.price) || 0;
}

// Bookings carry only the date: on the same day the buy comes first, or a day trade reads as a sale of shares not owned yet
const sells = (t) => (/BUY|^KAUF/.test(String(t.type).toUpperCase()) ? 0 : 1);
export const chronological = (a, b) => parseDate(a.date) - parseDate(b.date) || sells(a) - sells(b) || a.id - b.id;

/** The booking in today's shares: Yahoo adjusts all past prices for later splits, so older share counts have to follow. */
export function comparable(t, splits = []) {
  let shares = Number(t.shares) || 0, price = Number(t.price) || 0;
  if (/Direkt-Depot$/.test(t.source_file || '') && price > 0 && t.total_amount > 0) shares = t.total_amount / price; // older syncs updated the amount, but not the count
  for (const s of splits) if (s.date > dayKey(t.date)) { shares *= s.ratio; price /= s.ratio; }
  return { ...t, shares, price };
}

/** The tax by which the payout of a sale or dividend is smaller; 0 if the amount was booked before tax. */
export function withheldTax(t) {
  const total = Number(t.total_amount) || 0, before = (Number(t.shares) || 0) * (Number(t.price) || 0) - (Number(t.fees) || 0);
  return total <= 0 || Math.abs(before - total) < 0.02 * (t.fx ?? 1) ? 0 : Number(t.taxes) || 0;
}

// Keys under which a position and its booked transactions recognise the same stock.
const stockKeys = (isin, name) => {
  const up = String(name || '').trim().toUpperCase(), keys = [isin, `name:${up}`];
  return keys.filter(Boolean);
};

export const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** Shares bought today: their day change starts at the purchase price, not at yesterday's close. Gives { shares, amount } for a position, or undefined. */
export function sharesBoughtToday(transactions) {
  const today = localDay(), bought = {};
  for (const t of transactions) {
    const type = String(t.type || '').toUpperCase();
    if (!(type.includes('BUY') || type.includes('KAUF')) || !t.date || dayKey(t.date) !== today) continue;
    const sh = Number(t.shares) || 0;
    // placeholder ISINs (…_NAME) differ from the transaction's ISIN, so also key by name and alias
    for (const k of stockKeys(t.isin, t.name)) {
      const b = (bought[k] ??= { shares: 0, amount: 0 });
      b.shares += sh; b.amount += sh * effectivePrice(t);
    }
  }
  return (p) => bought[stockKeys(p.isin, p.name).find((k) => k in bought)];
}
