import { useEffect, useState, useSyncExternalStore } from 'react';

/* "Zeig mir" of the questions (KiChat): the place to show is a target {account, tab, sub, key, run, n}. Views that have to open
   something first (a sub view, older rounds) subscribe with useKiTarget; the element itself carries data-ki="<key>". */
let target = null;
let count = 0;
const listeners = new Set();
const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

export function pointAt(t) {
  target = t ? { ...t, n: ++count } : null;
  listeners.forEach((fn) => fn());
}

export const useKiTarget = () => useSyncExternalStore(subscribe, () => target);

/** '05.11.2026' or '2026-11-05T…' -> '2026-11-05', as the backend writes dates into its keys. */
export const isoDay = (v) => {
  const de = /^(\d{1,2})\.(\d{1,2})\.(\d{4})/.exec(v || '');
  return de ? `${de[3]}-${de[2].padStart(2, '0')}-${de[1].padStart(2, '0')}` : String(v || '').slice(0, 10);
};

const WAIT_MS = 20000;   // another account has to load first
const SHOW_MS = 6000;

/** Waits for the element, scrolls to it and lays a pulsing frame over it. `onMissing` if it never shows up. */
export function KiPointer({ onMissing }) {
  const t = useKiTarget();
  const [box, setBox] = useState(null);

  useEffect(() => {
    setBox(null);
    if (!t) return undefined;
    let frame, el, found = 0, settled = 0, last = '';
    const start = performance.now();
    const step = (now) => {
      if (!el?.isConnected) el = document.querySelector(`[data-ki="${CSS.escape(t.key)}"]`);
      if (el) {
        for (let d = el.closest('details'); d; d = d.parentElement?.closest('details')) d.open = true;
        const r = el.getBoundingClientRect();
        // the page is still moving while data arrive and cards fade in: scroll again until the element rests
        const at = `${Math.round(r.top + window.scrollY)}:${Math.round(r.height)}`;
        if (at !== last) { last = at; settled = now; el.scrollIntoView({ block: r.height > window.innerHeight * 0.7 ? 'start' : 'center', behavior: 'smooth' }); }
        if (!found && now - settled > 150) found = now;
        const pad = r.width < 40 && r.height < 40 ? 9 : 4;   // a single point in a chart gets a round frame
        setBox({ top: r.top - pad, left: r.left - pad, width: r.width + 2 * pad, height: r.height + 2 * pad, ...(pad > 4 ? { borderRadius: 999 } : {}) });
      } else if (!found && now - start > WAIT_MS) {
        onMissing?.();
        return;
      }
      if (found && now - found > SHOW_MS) { setBox(null); return; }
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [t]); // eslint-disable-line react-hooks/exhaustive-deps

  return box ? <div aria-hidden className="ki-point fixed z-[60] pointer-events-none rounded-xl" style={box} /> : null;
}
