// Switching the depot: what is cached shows at once, parts appear together, a slow or failed one does not hold the page,
// and each depot opens where it was left. Run by tests/test_depot_switch.py.
import assert from 'node:assert/strict';
import { load, loadTogether, put } from '../../frontend/src/cache.js';
import { makePlaces } from '../../frontend/src/places.js';

const answers = new Map(); // url -> [delay in ms, fails]
globalThis.fetch = (url) => new Promise((done) => {
  const [ms, fails] = answers.get(url);
  setTimeout(() => done({ ok: !fails, json: async () => url }), ms);
});
const seen = [];
const part = (url) => [url, () => seen.push(url), () => seen.push(`failed ${url}`)];
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

put('/a', 1);
put('/b', 2);
answers.set('/a', [20]).set('/b', [20]);
let all = loadTogether([part('/a'), part('/b')]);
assert.deepEqual(seen.splice(0), ['/a', '/b'], 'cached: applied before the first frame');
await all;
assert.deepEqual(seen.splice(0), ['/a', '/b'], 'and again with the fresh answers');

answers.set('/c', [10]).set('/d', [80]);
all = loadTogether([part('/c'), part('/d')], 1000);
await wait(40);
assert.deepEqual(seen, [], 'one is missing: nothing yet');
await all;
assert.deepEqual(seen.splice(0), ['/c', '/d']);

answers.set('/e', [10]).set('/f', [200]).set('/g', [10, true]);
all = loadTogether([part('/e'), part('/f'), part('/g')], 60);
await wait(120);
assert.deepEqual(seen, ['/e', 'failed /g'], 'the slow one holds back only for a while');
await all;
assert.deepEqual(seen.splice(0), ['/e', 'failed /g', '/f']);

await load('/g').catch(() => {});
all = loadTogether([part('/g')]);
assert.deepEqual(seen.splice(0), ['failed /g'], 'a known failure does not make the page wait again');
await all;

const places = makePlaces();
assert.deepEqual(places.swap('real', { tab: 'positions', y: 300 }, 'sim'), { tab: 'dashboard', y: 0 });
assert.deepEqual(places.swap('sim', { tab: 'agent', y: 50 }, 'real'), { tab: 'positions', y: 300 });
assert.deepEqual(places.swap('real', { tab: 'trades', y: 0 }, 'sim'), { tab: 'agent', y: 50 });
assert.deepEqual(places.swap('sim', { tab: 'dashboard', y: 0, board: 'b-1' }, 'real'), { tab: 'trades', y: 0 });
assert.deepEqual(places.swap('real', { tab: 'dashboard', y: 0 }, 'sim'), { tab: 'dashboard', y: 0, board: 'b-1' }, 'the open dashboard is part of the place');
