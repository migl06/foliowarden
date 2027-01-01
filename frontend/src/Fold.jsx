import { useEffect, useState } from 'react';
import { ChevronDown } from 'lucide-react';

const NARROW = '(max-width: 767px)';
/** True on a phone-sized screen (same limit as Tailwind's md). */
export function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches);
  useEffect(() => {
    const m = window.matchMedia(NARROW);
    const on = () => setNarrow(m.matches);
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, []);
  return narrow;
}

/** Card that shows only its title until it is tapped; its content is built (and loaded) only then. */
export function Fold({ title, hint, badge, open: controlled, onToggle, defaultOpen = false, children }) {
  const [own, setOwn] = useState(defaultOpen);
  const open = controlled ?? own;
  return (
    <section className="@container min-w-0 rounded-2xl border border-slate-800 bg-slate-900/60">
      <button aria-expanded={open} onClick={() => (onToggle ? onToggle(!open) : setOwn(!open))} className="w-full min-h-13 flex items-center gap-2 px-4 py-3 text-left">
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-medium text-slate-200">{title}</span>
          {hint && <span className="block text-xs text-slate-500 md:truncate">{hint}</span>}
        </span>
        {badge}
        <ChevronDown size={17} className={`shrink-0 text-slate-500 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && <div className="px-4 pb-4">{children}</div>}
    </section>
  );
}
