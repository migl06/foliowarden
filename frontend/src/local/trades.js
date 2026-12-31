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

export function effectivePrice(t) {
  const sh = Number(t.shares) || 0, tot = Number(t.total_amount) || 0;
  return sh > 0 && tot > 0 ? tot / sh : Number(t.price) || 0;
}

/** The tax by which the payout of a sale or dividend is smaller; 0 if the amount was booked before tax. */
export function withheldTax(t) {
  const total = Number(t.total_amount) || 0, before = (Number(t.shares) || 0) * (Number(t.price) || 0) - (Number(t.fees) || 0);
  return total <= 0 || Math.abs(before - total) < 0.02 ? 0 : Number(t.taxes) || 0;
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
