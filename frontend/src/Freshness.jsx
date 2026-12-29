// Small note over the depot: the figures are older and newer ones are on their way, or from when they are if none came.
import { useSyncExternalStore } from 'react';
import { awaited, subscribeAwaited } from './cache';
import { noteOf } from './freshNote.js';
import { date, t } from './i18n';

export function Freshness({ positions, seconds, busy }) {
  const charts = useSyncExternalStore(subscribeAwaited, () => awaited('/api/portfolio/history'));
  const note = noteOf({ positions, seconds, busy, charts });
  return (
    <div role="status" className="pointer-events-none absolute right-4 sm:right-6 top-0 h-4 sm:h-6 flex items-center text-[11px] leading-none text-slate-500 tabular-nums">
      {note && t(note.key, { time: date(note.at, 'moment') })}
    </div>
  );
}
