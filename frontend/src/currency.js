// The currencies amounts can be shown in (data: currencies.json, the server reads it too). The choice itself: /api/currency.
import DATA from './currencies.json' with { type: 'json' };
import { locale } from './i18n.js';

export const EURO = 'EUR';
/** ready: the views convert. Until then the choice is not offered and everything is shown in euro; tests set it. */
export const SWITCH = { ready: DATA.ready };
export const known = (code) => typeof code === 'string' && Object.hasOwn(DATA.currencies, code);

export function currencyName(code) {
  try { return new Intl.DisplayNames([locale()], { type: 'currency' }).of(code); } catch { return code; }
}

/** [[code, name]], euro first, then by name. */
export const currencies = () => [[EURO, currencyName(EURO)],
  ...Object.keys(DATA.currencies).map((c) => [c, currencyName(c)]).sort((a, b) => a[1].localeCompare(b[1], locale()))];

/** The currency of the region the device is set to; null for euro, an unknown one or a language without a region. */
export function suggested(tag = globalThis.navigator?.language) {
  const region = /[-_]([A-Z]{2})\b/i.exec(String(tag || ''))?.[1].toUpperCase();
  return Object.keys(DATA.currencies).find((c) => DATA.currencies[c].regions.includes(region)) || null;
}
