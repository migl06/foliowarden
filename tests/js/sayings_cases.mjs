import { readFileSync } from 'node:fs';
import { sayingsFor, isHidden, sourceOf } from '../../frontend/src/sayings.js';

const library = JSON.parse(readFileSync(0, 'utf-8'));
const texts = (rows) => rows.map((q) => q.text);
console.log(JSON.stringify({
  ...Object.fromEntries(['de', 'en', 'fr'].map((l) => [l, texts(sayingsFor(library, l))])),
  sources: Object.fromEntries(['de', 'en', 'fr', 'es'].map((l) => {
    const words = JSON.parse(readFileSync(new URL(`../../frontend/src/locales/${l}.json`, import.meta.url), 'utf-8'));
    return [l, ['Warren Buffett, Aktionärsbrief 1992, https://a.example/b', 'Buffett (nach Ben Graham), Aktionärsbrief 2008', 'Mark Twain', '', null].map((q) => sourceOf(q, (k) => words[k]))];
  })),
  untranslated: [...new Set(JSON.parse(readFileSync(new URL('../../frontend/src/sprueche.json', import.meta.url), 'utf-8')).filter((q) => q.sprache === 'en')
    .map((q) => sourceOf(q.quelle, () => '')).filter((s) => /[äöüß]|(^|[ ,(])(der|die|das|in|am|an|bei|nach|aus|zitiert) /i.test(s.replace('Skin in', '').replace('Essays in', ''))))],
  hidden: texts(sayingsFor(library, 'de').filter((q) => !isHidden(q, ['One']))),
}));
