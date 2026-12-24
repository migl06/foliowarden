import { useEffect, useRef, useState } from 'react';

const reduced = () => typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export const EASE = 'cubic-bezier(.22, 1, .36, 1)';

let still = false;
const wake = () => { still = false; };

/** After a switch of the depot everything is there at once: nothing fades in or grows until the next click or key. */
export function holdStill() {
  still = true;
  for (const type of ['pointerdown', 'keydown']) window.addEventListener(type, wake, { capture: true, once: true });
}
const atRest = () => still || reduced(); // what an element starts with when it appears

/** [ref, seen]: `seen` is true while the element is on screen and resets once it has fully left, so animations replay on return. */
export function useInView(threshold = 0.2) {
  const [el, setEl] = useState(null); // callback ref: also works when the element is rendered later (e.g. after data loaded)
  const off = reduced() || typeof IntersectionObserver === 'undefined';
  const [seen, setSeen] = useState(() => off || still);
  useEffect(() => {
    if (off || !el) return undefined;
    const io = new IntersectionObserver(([e]) => {
      if (e.intersectionRatio >= threshold) setSeen(true);
      else if (e.intersectionRatio === 0) setSeen(false);
    }, { threshold: [0, threshold], rootMargin: '0px 0px -8% 0px' });
    io.observe(el);
    return () => io.disconnect();
  }, [off, threshold, el]);
  return [setEl, seen];
}

/** [on, ref]: attach ref to the element; `on` turns true shortly after it becomes visible and false after it left – drives "grow from zero". */
export function useGrow(delay = 0) {
  const [ref, seen] = useInView();
  const [on, setOn] = useState(atRest);
  useEffect(() => {
    if (reduced()) return undefined;
    if (!seen) { setOn(false); return undefined; }
    const t = setTimeout(() => requestAnimationFrame(() => setOn(true)), delay + 30);
    return () => clearTimeout(t);
  }, [seen, delay]);
  return [on, ref];
}

/** Number that counts up from 0 (and between later values) each time it comes into view. */
export function CountUp({ value, format = (v) => String(Math.round(v)), duration = 1000, delay = 0 }) {
  const [ref, seen] = useInView(0.3);
  const [shown, setShown] = useState(() => (atRest() ? value : 0));
  const from = useRef(shown ?? 0);
  useEffect(() => {
    if (value == null || Number.isNaN(value)) return undefined;
    if (reduced()) { setShown(value); return undefined; }
    if (!seen) { from.current = 0; setShown(0); return undefined; }
    let raf;
    const start = performance.now() + delay;
    const a = from.current;
    const tick = (now) => {
      const p = Math.min(1, Math.max(0, (now - start) / duration));
      setShown(a + (value - a) * (1 - (1 - p) ** 4));
      if (p < 1) raf = requestAnimationFrame(tick);
      else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [seen, value, duration, delay]);
  return <span ref={ref}>{value == null || Number.isNaN(value) ? '–' : format(shown)}</span>;
}

/** Horizontal bar that grows from 0 to `pct` % of its track once visible. */
export function GrowBar({ pct, color = '#38bdf8', delay = 0, height = 6, className = '', track = 'bg-slate-800' }) {
  const [on, ref] = useGrow(delay);
  const w = Math.max(0, Math.min(100, pct || 0));
  return (
    <div ref={ref} className={`rounded-full overflow-hidden ${track} ${className}`} style={{ height }}>
      <div className="h-full rounded-full" style={{ width: on ? `${w}%` : '0%', background: color, transition: `width 1s ${EASE} ${delay}ms` }} />
    </div>
  );
}

/** Bar fill that grows along `axis` to `pct` % of its parent each time it comes into view. */
export function GrowFill({ pct, className = '', style, delay = 0, axis = 'x', ...rest }) {
  const [on, ref] = useGrow(delay);
  const v = on ? `${Math.max(0, Math.min(100, pct || 0))}%` : '0%';
  return <div ref={ref} className={className} style={{ ...style, [axis === 'y' ? 'height' : 'width']: v, transition: `${axis === 'y' ? 'height' : 'width'} 1s ${EASE} ${delay}ms` }} {...rest} />;
}

/** Fades the page's cards (top-level `.rounded-2xl.border` boxes) in whenever they scroll into view, also after content changed. */
export function useAutoReveal(rootRef) {
  useEffect(() => {
    const root = rootRef.current;
    if (!root || reduced() || typeof IntersectionObserver === 'undefined') return undefined;
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.intersectionRatio >= 0.06) e.target.classList.add('reveal-in');
      else if (e.intersectionRatio === 0) e.target.classList.remove('reveal-in');
    }), { threshold: [0, 0.06], rootMargin: '0px 0px -6% 0px' });
    const tracked = new WeakSet();
    const scan = () => root.querySelectorAll('.rounded-2xl.border').forEach((el) => {
      if (tracked.has(el) || el.classList.contains('reveal') || /(^|\s)opacity-/.test(el.className) || el.parentElement?.closest('.rounded-2xl.border')) return;
      tracked.add(el);
      el.classList.add('reveal', ...(still ? ['reveal-in'] : []));
      io.observe(el);
    });
    let raf;
    const mo = new MutationObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(scan); });
    scan();
    mo.observe(root, { childList: true, subtree: true });
    return () => { cancelAnimationFrame(raf); io.disconnect(); mo.disconnect(); };
  }, [rootRef]);
}

/** Fades/slides its children in when scrolled into view. */
export function Reveal({ children, delay = 0, className = '', as: Tag = 'div', style, ...rest }) {
  const [ref, seen] = useInView(0.08);
  return (
    <Tag ref={ref} className={`${className} reveal ${seen ? 'reveal-in' : ''}`} style={{ transitionDelay: `${delay}ms`, ...style }} {...rest}>
      {children}
    </Tag>
  );
}
