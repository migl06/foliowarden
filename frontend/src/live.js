// Live refresh: one user-chosen interval drives quotes, charts and all derived numbers.
import { useEffect, useRef, useState } from 'react';

// Yahoo rate-limits hard; below ~5 s every position would need its own request per second.
// the first one is a text key
export const REFRESH_OPTIONS = [[0, 'live.off'], [5, '5 s'], [15, '15 s'], [30, '30 s'], [60, '1 min'], [300, '5 min']];

export function useRefreshSetting() {
  const [sec, setSec] = useState(() => {
    try { return Number(localStorage.getItem('depot.refreshSec') ?? 60); } catch { return 60; }
  });
  const set = (v) => { setSec(v); try { localStorage.setItem('depot.refreshSec', String(v)); } catch { /* private mode */ } };
  return [sec, set];
}

const GAP = 15; // seconds: whoever switches between apps does not order quotes every time

/** The calls behind useLiveRefresh; `state` outlives a change of the interval. Returns the function that ends them. */
export function startTicker(sec, run, { opening = false, state = {}, page = document } = {}) {
  let timer;
  const tick = async (first) => {
    if (state.busy) return;
    state.busy = true;
    state.began = Date.now();
    try { await run(first === true); } catch { /* keep last data */ } finally { state.busy = false; }
  };
  const plan = () => { clearInterval(timer); if (sec) timer = setInterval(tick, sec * 1000); };
  const onVisible = () => {
    if (page.visibilityState !== 'visible' || !(sec || opening) || Date.now() - (state.began || 0) < Math.min(sec || GAP, GAP) * 1000) return;
    tick();
    plan(); // the interval counts from here
  };
  if (opening && !state.began) tick(true);
  plan();
  page.addEventListener('visibilitychange', onVisible);
  return () => {
    clearInterval(timer);
    page.removeEventListener('visibilitychange', onVisible);
  };
}

/** Calls fn every `sec` seconds (including in background tabs so tab title stays live) and on coming back to the app; never
 *  overlaps a still-running call. `opening`: also once at the start, fn(true), and both even if the interval is off. */
export function useLiveRefresh(sec, fn, { opening = false } = {}) {
  const fnRef = useRef(fn);
  const state = useRef({});
  useEffect(() => { fnRef.current = fn; });
  useEffect(() => startTicker(sec, (first) => fnRef.current(first), { opening, state: state.current }), [sec, opening]);
}
