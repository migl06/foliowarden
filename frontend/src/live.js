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

/** Calls fn every `sec` seconds (including in background tabs so tab title stays live); never overlaps a still-running call. */
export function useLiveRefresh(sec, fn) {
  const fnRef = useRef(fn);
  useEffect(() => { fnRef.current = fn; });
  useEffect(() => {
    if (!sec) return undefined;
    let busy = false;
    const tick = async () => {
      if (busy) return;
      busy = true;
      try { await fnRef.current(); } catch { /* keep last data */ } finally { busy = false; }
    };
    const t = setInterval(tick, sec * 1000);
    const onVisible = () => {
      if (document.visibilityState === 'visible') tick();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(t);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [sec]);
}
