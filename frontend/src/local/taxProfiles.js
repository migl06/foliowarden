// The tax rules the app comes with, the same files the PC reads (tax-profiles/). A new file has to be listed here; tests/test_tax_rules.py checks it.
import papers from '../../../tax-profiles/papers.json';
import de2009 from '../../../tax-profiles/de/2009.json';
import de2018 from '../../../tax-profiles/de/2018.json';
import de2023 from '../../../tax-profiles/de/2023.json';

export const PAPERS = papers;
/** country -> its profiles, oldest first */
export const PROFILES = { de: [de2009, de2018, de2023] };
