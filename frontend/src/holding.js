// Holdings whose gain is tax-free in Germany once held for more than a year (private sales, § 23 EStG). Free of imports so node can test it.

// Gold bonds with a right to delivery, which the Bundesfinanzhof treats like gold: Xetra-Gold, EUWAX Gold I and II.
const SURE = new Set(['DE000A0S9GB0', 'DE000EWG0LD1', 'DE000EWG2LD7']);
// Other metal and crypto ETPs depend on their terms, so the user decides. Funds and mining shares never match.
const ASSET = /gold|silber|silver|platin|palladium|bitcoin|ethereum|solana|crypto|krypto/i;
const WRAPPER = /\b(etc|etp|etn)\b|physical|physisch/i;

/** 'yes', 'ask' or 'no'; the user's own choice wins. */
export function holdingKind({ isin, name }, choices = {}) {
  if (choices[isin] === 'yes' || choices[isin] === 'no') return choices[isin];
  if (SURE.has(isin)) return 'yes';
  return ASSET.test(name || '') && WRAPPER.test(name || '') && !/ucits/i.test(name) ? 'ask' : 'no';
}

const DAY = 864e5;
const utc = (s) => {
  const [y, m, d] = s.includes('.') ? s.split('.').reverse().map(Number) : s.slice(0, 10).split('-').map(Number);
  return Date.UTC(y, m - 1, d);
};

/** First day (ms, UTC) on which a sale is tax-free: the day after the one-year period. Without a 29 February it ends on the 28th. */
export function freeFrom(bought) {
  const d = new Date(utc(bought));
  const y = d.getUTCFullYear() + 1, m = d.getUTCMonth();
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return Date.UTC(y, m, Math.min(d.getUTCDate(), last)) + DAY;
}

/** The lots of one position with their day of tax freedom and the days still to wait (0 = free now). */
export function schedule(lots, today = new Date()) {
  const now = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return lots.map((l) => {
    const from = freeFrom(l.date);
    return { ...l, from: new Date(from).toISOString().slice(0, 10), days: Math.max(0, Math.round((from - now) / DAY)) };
  });
}
