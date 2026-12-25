// The full-screen moment of an occasion: its scene and the figure in the middle. Goes away by itself or on a tap.
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LENGTH, sceneFor } from './scenes';

const still = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const FADE = 0.8;

export function Celebration({ occasion, title, text, amount, format, onDone }) {
  const canvas = useRef(null);
  const done = useRef(onDone);
  const [leaving, setLeaving] = useState(false);
  const [shown, setShown] = useState(() => (still() ? amount : 0));
  const win = occasion.tone === 'win';

  useEffect(() => { done.current = onDone; });

  useEffect(() => {
    const out = setTimeout(() => setLeaving(true), (LENGTH - FADE) * 1000);
    const end = setTimeout(() => done.current(), LENGTH * 1000);
    const key = (e) => { if (e.key === 'Escape') done.current(); };
    window.addEventListener('keydown', key);
    return () => { clearTimeout(out); clearTimeout(end); window.removeEventListener('keydown', key); };
  }, []);

  useEffect(() => {
    if (still()) return undefined;
    const el = canvas.current, ctx = el.getContext('2d');
    const scene = sceneFor(occasion);
    let w, h, raf, start, last;
    const size = () => {
      const ratio = Math.min(2, window.devicePixelRatio || 1);
      w = el.clientWidth; h = el.clientHeight;
      el.width = w * ratio; el.height = h * ratio;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    const frame = (now) => {
      start ??= now;
      const t = (now - start) / 1000, dt = Math.min(0.05, (now - (last ?? now)) / 1000);
      last = now;
      ctx.clearRect(0, 0, w, h);
      scene(ctx, t, dt, w, h);
      ctx.globalAlpha = 1;
      const p = Math.min(1, t / 1.6);
      setShown(amount * (1 - (1 - p) ** 4));
      if (t < LENGTH) raf = requestAnimationFrame(frame);
    };
    size();
    window.addEventListener('resize', size);
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', size); };
  }, [occasion, amount]);

  return createPortal(
    <div role="dialog" aria-label={title} onClick={onDone} className={`celebrate fixed inset-0 z-[90] cursor-pointer select-none ${win ? 'celebrate-win' : 'celebrate-loss'} ${leaving ? 'celebrate-out' : ''}`}>
      <canvas ref={canvas} aria-hidden="true" className="absolute inset-0 h-full w-full" />
      <div className="relative flex h-full items-center justify-center p-6">
        <div className="celebrate-card max-w-md rounded-3xl border border-white/15 bg-slate-950/75 px-7 py-6 text-center shadow-2xl">
          <div className={`text-lg font-semibold ${win ? 'text-emerald-100' : 'text-slate-200'}`}>{title}</div>
          <div className={`my-2 text-4xl sm:text-5xl font-bold tabular-nums ${win ? 'text-emerald-300' : 'text-rose-300'}`}>{format(shown)}</div>
          <div className="text-sm text-slate-400">{text}</div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
