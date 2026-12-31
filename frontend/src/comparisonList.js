// The user's list of comparisons as the views need it (stored by /api/comparisons, presets in comparisons.json).
import { useData } from './cache';
import { linePoints } from './local/compare';
import { has, preset, t } from './i18n';

export const COMPARISONS = '/api/comparisons';
export const useComparisons = () => useData(COMPARISONS).data;
export const shownItems = (list) => (list?.items || []).filter((i) => !i.hidden);
const LINE_SOURCES = ['price', 'rate', 'ecb_deposit']; // sources the value chart can draw
export const drawable = (i) => LINE_SOURCES.includes(i.source.type);
export const chartItems = (list) => shownItems(list).filter((i) => i.chart);
export const hasSim = (list) => !!(list?.books?.ki || list?.books?.regel);

/** ccy: the currency of the depot the line is drawn with, nothing for euro. */
export const benchmarkKey = (id, range, ccy) => `/api/portfolio/benchmark?id=${encodeURIComponent(id)}&range=${encodeURIComponent(range || '')}${ccy ? `&currency=${ccy}` : ''}`;

/** Name and hint of the presets in the language of the app, unless the user renamed them. ccy: what the depot is shown in, nothing
    for euro. */
export const itemName = (i) => preset(`cmp.${i.id}`, i.name);
export function itemHint(i, ccy) {
  const key = `cmp.${i.id}_hint`, text = i.hint ? preset(key, i.hint) : '';
  return ccy && has(`${key}_in`) && text === t(key) ? t(`${key}_in`, { ccy }) : text;
}

/** [key, loader] of a comparison's line in the chart: prices come from the server, interest is computed here. */
export function lineRequest(item, range, ccy) {
  const source = item.line || item.source;
  return source.type === 'price' ? [benchmarkKey(item.id, range, ccy)] : [`line:${JSON.stringify(source)}`, () => linePoints(source)];
}

/** Which lines a value chart shows. Never saved = the first one of the list. */
export function chosenLines(opts, list) {
  if (Array.isArray(opts.benchmarks)) return opts.benchmarks;
  if (typeof opts.benchmark === 'string') return opts.benchmark === 'none' ? [] : [opts.benchmark];
  return chartItems(list).slice(0, 1).map((i) => i.id);
}

/** Short name of a simulation's comparison index (part of the run's rules, not of the list). */
export const indexName = (name) => (!name || /msci\s*world/i.test(name) ? 'MSCI World' : name);
