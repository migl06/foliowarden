// The currencies amounts can be shown in (data: currencies.json, the server reads it too). The choice itself: /api/currency.
import DATA from './currencies.json' with { type: 'json' };
import { locale } from './i18n.js';

export const EURO = 'EUR';
/** ready: the views convert. Until then the choice is not offered and everything is shown in euro; tests set it. */
export const SWITCH = { ready: DATA.ready };
export const known = (code) => typeof code === 'string' && Object.hasOwn(DATA.currencies, code);

/** [currency, how many of these make one of it] of a code as a broker writes it (GBX: pence); null for one without rates of the ECB. */
export const unit = (code) => (typeof code !== 'string' ? null : Object.hasOwn(DATA.minor, code) ? DATA.minor[code] : code === EURO || known(code) ? [code, 1] : null);

/** [amount, currency] of a limit or target: as it was typed, or the stored euros. `typed` is [amount, currency, the euros stored with it];
 * if the euros were changed since, by an older app or an AI, they count (written by typed() in local/converted.js). */
export function asTyped(euros, typed) {
  const ok = Array.isArray(typed) && Number.isFinite(typed[0]) && known(typed[1]) && Number(euros) === typed[2];
  return ok ? [typed[0], typed[1]] : [euros, EURO];
}

/** What a broker wrote where it was not in euro, kept beside the euros of a booking or a position; missing otherwise. orig_rate: units
 * per euro, orig_source: bank or ecb. */
export const ORIG = ['orig_currency', 'orig_amount', 'orig_price', 'orig_fees', 'orig_taxes', 'orig_rate', 'orig_source', 'orig_buy_price'];

export function currencyName(code) {
  try { return new Intl.DisplayNames([locale()], { type: 'currency' }).of(code); } catch { return code; }
}

/** A country as the language calls it. */
export function countryName(code) {
  try { return new Intl.DisplayNames([locale()], { type: 'region' }).of(code); } catch { return code; }
}

/** [[code, name]], euro first, then by name. */
export const currencies = () => [[EURO, currencyName(EURO)],
  ...Object.keys(DATA.currencies).map((c) => [c, currencyName(c)]).sort((a, b) => a[1].localeCompare(b[1], locale()))];

/** The currency of the region the device is set to; null for euro, an unknown one or a language without a region. */
export function suggested(tag = globalThis.navigator?.language) {
  const region = /[-_]([A-Z]{2})\b/i.exec(String(tag || ''))?.[1].toUpperCase();
  return Object.keys(DATA.currencies).find((c) => DATA.currencies[c].regions.includes(region)) || null;
}
