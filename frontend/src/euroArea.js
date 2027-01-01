// Does a name the user gave their tax rules speak of a country that pays in euro? Only for the note that a currency has to be checked.
import { languages } from './i18n.js';

// the members of the euro area and the small countries that use the euro too
const REGIONS = ['AT', 'BE', 'BG', 'CY', 'DE', 'EE', 'ES', 'FI', 'FR', 'GR', 'HR', 'IE', 'IT', 'LT', 'LU', 'LV', 'MT', 'NL', 'PT', 'SI', 'SK', 'AD', 'MC', 'ME', 'SM', 'VA', 'XK'];
const plain = (s) => ` ${String(s ?? '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}]+/gu, ' ').trim()} `;

export function inEuroArea(name) {
  const text = plain(name);
  return languages().some(([lang]) => {
    try {
      const names = new Intl.DisplayNames([lang], { type: 'region' });
      return REGIONS.some((r) => text.includes(plain(names.of(r))));
    } catch { return false; }
  });
}
