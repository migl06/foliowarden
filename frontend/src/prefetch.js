// Everything the tabs show, asked for in the background after the start (see the rule in cache.js).
import { peek, prefetch } from './cache';
import { compareRequest, intradayKey, positionRequest, DEPOT_KEYS } from './widgets';
import { chartItems, chosenLines, lineRequest, COMPARISONS } from './comparisonList';
import { kiDataRequest } from './KiDashboard';
import { taxSimRequest } from './TaxTracker';

/** One after the other, so that the screen's own requests are never queued behind a pile of these. */
async function inTurn(requests) {
  for (const [key, loader] of requests.filter(Boolean)) await prefetch(key, loader);
}

export async function prefetchTabs(shown) {
  await prefetch(COMPARISONS); // the price requests below depend on the list
  prefetchAll(shown, peek(COMPARISONS));
}

function prefetchAll({ account, live, onPc, config, history, positions }, list) {
  const phone = !!window.__depotLocal;
  const real = account === 'real';
  const books = live ? ['ki', 'regel', 'live'] : ['ki', 'regel'];
  const own = [...DEPOT_KEYS, ...(live ? ['/api/sim/account?book=live'] : []), ...books.map((b) => `/api/sim/account/analysis?book=${b}`),
    '/api/portfolio', '/api/portfolio/closed-trades', '/api/transactions', '/api/portfolio/analysis', '/api/portfolio/analytics', '/api/portfolio/stats',
    '/api/alerts/settings', '/api/notifications', '/api/surprise', '/api/watchlists', '/api/alert-rules', '/api/costs/yearly', '/api/tax/yearly', '/api/tax/summary',
    ...(phone ? ['/api/backup/paired'] : ['/api/sync/device/status', '/api/sim/profile', '/api/app', '/api/mcp']), ...(onPc ? ['/api/ki/dashboards'] : [])].map((k) => [k]);
  inTurn(own).then(() => {
    const first = real && positions[0];
    inTurn([first && taxSimRequest(first, first.shares || 1), ...(onPc ? [kiDataRequest()] : [])]);
    // the price comparisons of the other depots, so that switching the account does not load either
    inTurn(books.flatMap((b) => {
      const d = peek(`/api/sim/account?book=${b}`);
      return d?.portfolio ? [positionRequest(d.portfolio.positions, '1W'), compareRequest(d.history?.points, 'MAX', list)] : [];
    }));
  });

  // prices: the cards of the dashboard with their own settings, and those of "Handel" with the default ones
  const cards = config.views.flatMap((v) => v.widgets);
  inTurn([
    positionRequest(positions, '1W'), compareRequest(history, 'MAX', list),
    ...cards.map((w) => {
      if (w.type === 'position_compare') return positionRequest(positions, w.opts.range);
      if (w.type === 'compare') return compareRequest(history, w.opts.range, list);
      if (w.type === 'depot_compare' && w.opts.view === 'assets') return compareRequest(history, w.opts.assetRange || 'MAX', list);
      return null;
    }),
    ...cards.filter((w) => w.type === 'value_chart').flatMap((w) => {
      const intraday = real && intradayKey(w.opts.range);
      const lines = chosenLines(w.opts, list).map((id) => chartItems(list).find((i) => i.id === id)).filter(Boolean);
      return [intraday && [intraday], ...lines.map((i) => lineRequest(i, intraday ? w.opts.range : ''))];
    }),
  ]);
  inTurn(['/api/swing-trades', '/api/analysts/radar', '/api/market/hot-stocks'].map((k) => [k]));
}
