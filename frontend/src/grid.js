import { useEffect, useState } from 'react';

/** Widens cards so that every row of a grid with `cols` columns is full: a card that would leave a hole grows into it. */
export function fillRows(spans, cols) {
  const out = spans.map((s) => Math.min(s, cols));
  let used = 0;
  out.forEach((s, i) => {
    if (used + s > cols) { out[i - 1] += cols - used; used = 0; }
    used = (used + s) % cols;
  });
  if (used) out[out.length - 1] += cols - used;
  return out;
}

export function useMedia(query) {
  const [hit, setHit] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setHit(m.matches);
    on();
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, [query]);
  return hit;
}
