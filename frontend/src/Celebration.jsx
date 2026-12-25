// The full-screen moment of an occasion: its scene and the figure in the middle. Goes away by itself or on a tap.
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LENGTH, sceneFor } from './scenes';
import { Medal, Spark } from './SurpriseCard';
import { t } from './i18n';

const still = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const FADE = 0.8;

export function Celebration({ occasion, eyebrow, title, text, amount, format, onDone }) {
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
        <div className="celebrate-card flex w-full max-w-sm flex-col items-center rounded-3xl border border-white/10 bg-slate-900/90 px-6 pb-5 pt-7 text-center shadow-2xl">
          <Medal occasion={occasion} big />
          <div className="mt-4 text-[11px] font-semibold uppercase tracking-[.18em] text-slate-400">{eyebrow}</div>
          <div className="mt-1 text-xl font-semibold text-balance text-slate-50">{title}</div>
          <div className={`mt-3 text-4xl sm:text-5xl font-bold tracking-tight tabular-nums ${win ? 'text-emerald-300' : 'text-rose-300'}`}>{format(shown)}</div>
          <Spark values={occasion.spark} tone={occasion.tone} className="mt-4 h-16 w-full" />
          <div className="mt-3 text-sm leading-relaxed text-slate-400">{text}</div>
          <button type="button" className="mt-5 w-full rounded-xl bg-white/10 py-2.5 text-sm font-semibold text-slate-100 hover:bg-white/15">{t('surprise.ok')}</button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
