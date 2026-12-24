// The small "Simulation" / "real" sign of a depot, and the user's choice behind it (/api/depot-marks).
import { put, useData } from './cache';
import { kindOf } from './depots';
import { t } from './i18n';

export const DEPOT_MARKS = '/api/depot-marks';
export const useDepotMarks = () => useData(DEPOT_MARKS).data?.marks;

export function KindTag({ kind }) {
  return <span data-kind={kind} className="text-[10px] px-1.5 py-px rounded border border-slate-600/70 text-slate-300 font-medium whitespace-nowrap">{t(`depot_kind.${kind}`)}</span>;
}

export function DepotTag({ id }) {
  return <KindTag kind={kindOf(useDepotMarks(), id)} />;
}

export async function saveMarks(marks) {
  const res = await fetch(DEPOT_MARKS, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ marks }) });
  if (!res.ok) throw new Error(res.statusText);
  put(DEPOT_MARKS, await res.json());
}
