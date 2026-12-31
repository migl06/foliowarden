// The tax rules in use: those the app comes with, the same files the PC reads (tax-profiles/), and newer ones loaded on request
// (taxLoad.js). A new file has to be listed here; tests/test_tax_rules.py checks it.
import papers from '../../../tax-profiles/papers.json';
import index from '../../../tax-profiles/index.json';
import at2016 from '../../../tax-profiles/at/2016.json';
import ch2025 from '../../../tax-profiles/ch/2025.json';
import de2009 from '../../../tax-profiles/de/2009.json';
import de2018 from '../../../tax-profiles/de/2018.json';
import de2023 from '../../../tax-profiles/de/2023.json';
import es2025 from '../../../tax-profiles/es/2025.json';
import fr2026 from '../../../tax-profiles/fr/2026.json';

export const PAPERS = papers;
const BUNDLED = [at2016, ch2025, de2009, de2018, de2023, es2025, fr2026].map((profile) => (
  [{ ...index.profiles.find((e) => e.country === profile.country && e.year === profile.from_year), downloaded: false }, profile]));

/** country -> its profiles, oldest first */
export const PROFILES = {};
/** 'de/2023.json' -> its line in the index, with `downloaded` */
export const ENTRIES = {};

/** Puts loaded profiles [[entry, profile]] beside the bundled ones; for each year the higher version counts. */
export function setLoaded(loaded) {
  const found = {};
  for (const [e, profile] of [...BUNDLED, ...loaded]) {
    if (!found[e.file] || e.version > found[e.file][0].version) found[e.file] = [e, profile];
  }
  for (const all of [PROFILES, ENTRIES]) for (const k of Object.keys(all)) delete all[k];
  for (const file of Object.keys(found).sort()) {
    const [e, profile] = found[file];
    ENTRIES[file] = e;
    (PROFILES[e.country] ??= []).push(profile);
  }
}
setLoaded([]);
