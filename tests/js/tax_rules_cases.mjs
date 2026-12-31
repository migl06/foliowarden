// Run by tests/test_tax_rules.py: calculations on stdin, what the phone's frontend/src/local/taxRules.js makes of them on stdout.
import { registerHooks } from 'node:module';
import { text } from 'node:stream/consumers';

registerHooks({
  resolve: (spec, context, next) => next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context),
  load(url, context, next) {
    if (url.endsWith('.json')) return next(url, { ...context, format: 'json', importAttributes: { type: 'json' } });
    return next(url, url.includes('/frontend/') ? { ...context, format: 'module' } : context);
  },
});
const R = await import('../../frontend/src/local/taxRules.js');
const { PROFILES } = await import('../../frontend/src/local/taxProfiles.js');

const { files, invented, years, sales, names } = JSON.parse(await text(process.stdin));
const out = { same_files: JSON.stringify(PROFILES) === JSON.stringify(files) };
Object.assign(PROFILES, invented);
out.years = years.map((args) => R.yearly(...args));
out.sales = sales.map((args) => R.sale(...args));
out.kinds = names.map(([isin, name]) => R.kindOf(isin, name));
console.log(JSON.stringify(out));
