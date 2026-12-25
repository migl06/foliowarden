import { readFileSync } from 'node:fs';
import { sayingsFor, isHidden } from '../../frontend/src/sayings.js';

const library = JSON.parse(readFileSync(0, 'utf-8'));
const texts = (rows) => rows.map((q) => q.text);
console.log(JSON.stringify({
  ...Object.fromEntries(['de', 'en', 'fr'].map((l) => [l, texts(sayingsFor(library, l))])),
  hidden: texts(sayingsFor(library, 'de').filter((q) => !isHidden(q, ['One']))),
}));
