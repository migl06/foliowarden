// Undo and "Cancel" of the dashboards. A state is the list of a depot's dashboards.
const LIMIT = 30;
export const noHistory = { steps: [], start: null, outer: [] };

export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** `before` is the state a change is about to replace. */
export const remember = (h, before) => ({ ...h, steps: [...h.steps, before].slice(-LIMIT) });

/** [the state to go back to or null, the history without it] */
export const undo = (h) => (h.steps.length ? [h.steps.at(-1), { ...h, steps: h.steps.slice(0, -1) }] : [null, h]);

/** Editing begins: undo now stops here. */
export const begin = (h, now) => ({ steps: [], start: now, outer: h.steps });

/** [the state from before editing, the history of then] */
export const cancel = (h) => [h.start, { ...noHistory, steps: h.outer }];

/** Editing ends: all of it is one step that can be taken back. */
export const done = (h, now) => ({ ...noHistory, steps: same(h.start, now) ? h.outer : [...h.outer, h.start].slice(-LIMIT) });
