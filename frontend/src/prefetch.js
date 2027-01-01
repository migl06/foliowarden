// Everything the tabs show, asked for in the background after the start (see the rule in cache.js).
import { keep, peek, prefetch, settled } from './cache';
import { compareRequest, intradayKey, positionRequest, DEPOT_KEYS } from './widgets';
import { chartItems, chosenLines, lineRequest, COMPARISONS } from './comparisonList';
import { kiRequest } from './KiCards';
import { taxSimRequest } from './TaxTracker';

/** One after the other, so that the screen's own requests are never queued behind a pile of these. */
async function inTurn(requests) {
  for (const [key, loader] of requests.filter(Boolean)) await prefetch(key, loader);
}

/** The values of the AI cards of all dashboards: there before their tab is opened, and kept up to date. */
export function keepKiCards(boards) {
  const requests = boards.map((b) => kiRequest(b.cards)).filter(Boolean);
  keep(requests.map(([key]) => key));
  inTurn(requests);
}

export async function prefetchTabs(shown) {
  await prefetch(COMPARISONS); // the price requests below depend on the list
  prefetchAll(shown, peek(COMPARISONS));
}

function prefetchAll({ account, live, onPc, cards, history, positions, currency }, list) {
  const phone = !!window.__depotLocal;
  const real = account === 'real';
  const books = live ? ['ki', 'regel', 'live'] : ['ki', 'regel'];
  const own = [...DEPOT_KEYS, ...(live ? ['/api/sim/account?book=live'] : []), ...books.map((b) => `/api/sim/account/analysis?book=${b}`),
    '/api/portfolio', '/api/portfolio/closed-trades', '/api/transactions?all=1', '/api/portfolio/analysis', '/api/portfolio/analytics', '/api/portfolio/stats',
    '/api/alerts/settings', '/api/depot-marks', '/api/notifications', '/api/surprise', '/api/watchlists', '/api/alert-rules', '/api/costs/yearly', '/api/tax/yearly', '/api/tax/summary', '/api/tax/lots', '/api/tax/settings',
    ...(phone ? ['/api/backup/paired'] : ['/api/sync/device/status', '/api/sim/profile', '/api/app', '/api/mcp', '/api/ai-models', '/api/backups']), ...(onPc ? ['/api/ki/blocks'] : [])].map((k) => [k]);
  inTurn(own).then(() => {
    const first = real && positions[0];
    inTurn([first && taxSimRequest(first, first.shares || 1)]);
    // the price comparisons of the other depots, so that switching the account does not load either
    const others = books.map((b) => peek(`/api/sim/account?book=${b}`)).filter((d) => d?.portfolio)
      .map((d) => [d.portfolio.positions, d.history?.points]);
    if (!real) others.push([peek('/api/portfolio')?.positions || [], peek('/api/portfolio/history')?.points || [], peek('/api/portfolio')?.summary.currency]);
    inTurn(others.flatMap(([p, h, ccy]) => cardRequests(p, h, ccy)));
  });

  // prices: the cards of all dashboards with their own settings, and those of "Handel" with the default ones
  const cardRequests = (p, h, ccy) => [
    positionRequest(p, '1W', ccy), compareRequest(h, 'MAX', list, ccy),
    ...cards.map((w) => {
      if (w.type === 'position_compare') return positionRequest(p, w.opts.range, ccy);
      if (w.type === 'broker_compare') return ['/api/portfolio/history/brokers'];
      if (w.type === 'compare') return compareRequest(h, w.opts.range, list, ccy);
      if (w.type === 'depot_compare' && w.opts.view === 'assets') return compareRequest(h, w.opts.assetRange || 'MAX', list, ccy);
      return null;
    }),
  ];
  inTurn([
    ...cardRequests(positions, history, currency),
    ...cards.filter((w) => w.type === 'value_chart').flatMap((w) => {
      const intraday = real && intradayKey(w.opts.range);
      const lines = chosenLines(w.opts, list).map((id) => chartItems(list).find((i) => i.id === id)).filter(Boolean);
      return [intraday && [intraday], ...lines.map((i) => lineRequest(i, intraday ? w.opts.range : '', currency))];
    }),
  ]);
  // many requests for tabs nobody has opened yet: after the figures and charts on the screen
  settled(['/api/portfolio', '/api/portfolio/history']).then(() => inTurn(['/api/swing-trades', '/api/analysts/radar', ...(phone ? [] : ['/api/market/hot-stocks'])].map((k) => [k])));   // the phone asks Yahoo only when the page is opened
}
