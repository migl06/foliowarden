// The depots the app can show side by side, how each is marked for the reader, and the arithmetic of the comparison.
// The mark ("Simulation" or "real") is only shown: nothing decides by it, and it is never part of what an AI gets.
// Keep DEPOT_IDS and the default kinds in step with backend/depot_marks.py and local/depotMarks.js.

/** Another depot is one more line here. `url` answers with { history: { points } } (the real depot with { points }). */
export const DEPOTS = [
  { id: 'real', kind: 'real', url: '/api/portfolio/history', label: 'account.real', sub: 'depots.your_depot', cls: 'border-sky-500/40 bg-sky-500/10', text: 'text-sky-200', barColor: '#38bdf8' },  // i18n-ok
  { id: 'ki', kind: 'sim', url: '/api/sim/account?book=ki', label: 'line.sim_ki', sub: 'depots.ki_sub', cls: 'border-amber-500/40 bg-amber-500/10', text: 'text-amber-200', barColor: '#f59e0b' },  // i18n-ok
  { id: 'regel', kind: 'sim', url: '/api/sim/account?book=regel', label: 'depots.algorithm', sub: 'depots.rule_sub', cls: 'border-teal-500/40 bg-teal-500/10', text: 'text-teal-200', barColor: '#14b8a6' },  // i18n-ok
  { id: 'live', kind: 'real', url: '/api/sim/account?book=live', label: 'account.live', sub: 'depots.live_sub', cls: 'border-rose-500/40 bg-rose-500/10', text: 'text-rose-200', barColor: '#f43f5e' },  // i18n-ok
];
export const KINDS = ['sim', 'real'];

export const kindOf = (marks, id) => (KINDS.includes(marks?.[id]) ? marks[id] : DEPOTS.find((d) => d.id === id)?.kind || 'sim');

/** Depots that can have data: the live one is only asked for once the server says it has a run. The simulation is always in euro, so
 * with another currency chosen the real depot is asked for in euro, too. */
export const askedDepots = (books, ccy = 'EUR') => DEPOTS.filter((d) => d.id !== 'live' || books?.live)
  .map((d) => (d.id === 'real' && ccy !== 'EUR' ? { ...d, url: `${d.url}?currency=EUR` } : d));

const day = (point) => point.date.slice(0, 10);

/** Time-weighted return (%) of a history series over the window; null if it has no points. */
export function windowReturn(points, fromIso) {
  if (!points?.length) return null;
  const last = points[points.length - 1];
  let base = null;
  for (let i = points.length - 1; i >= 0; i--) {
    if (day(points[i]) < fromIso) {
      base = points[i];
      break;
    }
  }
  if (!base) base = { twr: 0, date: points[0].date };   // started inside the window: since its start
  return { ret: ((1 + (last.twr ?? 0) / 100) / (1 + (base.twr ?? 0) / 100) - 1) * 100, from: day(base), to: day(last) };
}

/** First day from which every one of the series has data: the start of the youngest. */
export function commonStart(series) {
  return series.filter((s) => s.length).map((s) => day(s[0])).sort().pop() || null;
}

function rangeStart(lastDate, range) {
  const d = new Date(`${lastDate}T00:00:00Z`);
  const months = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12 }[range];
  if (months) d.setUTCMonth(d.getUTCMonth() - months);
  else d.setUTCDate(d.getUTCDate() - (range === '2W' ? 14 : 7));
  return d.toISOString().slice(0, 10);
}

/**
 * entries: [{ id, points }], only those with points are depots that exist. range: '1W' … '3M', or 'SIM' for the common
 * period. The index comes with the history of the simulation, so it is taken from the longest series that carries it.
 * Returns null without any depot, else { from, rows: [{ id, r }], index: { r, source } | null }.
 */
export function compareDepots(entries, range) {
  const shown = entries.filter((e) => e.points?.length);
  if (!shown.length) return null;
  const lastDate = shown.map((e) => day(e.points[e.points.length - 1])).sort().pop();
  const from = range === 'SIM' ? commonStart(shown.map((e) => e.points)) : rangeStart(lastDate, range);
  const source = shown.filter((e) => e.points[0].benchmark).sort((a, b) => day(a.points[0]).localeCompare(day(b.points[0])))[0];
  let index = null;
  if (source) {
    const start = source.points[0].benchmark;
    const line = source.points.filter((p) => p.benchmark).map((p) => ({ date: p.date, twr: (p.benchmark / start - 1) * 100 }));
    index = { source: source.id, r: windowReturn(line, from) };
  }
  return { from, rows: shown.map((e) => ({ id: e.id, r: windowReturn(e.points, from) })), index };
}
