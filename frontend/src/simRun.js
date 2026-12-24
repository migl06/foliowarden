import { useState } from 'react';
import { confirmDialog, promptDialog } from './dialog';
import { t } from './i18n';

/* State and actions of a Sim or real-money run, shared by its views */

// On the phone the simulation is read-only: rounds, start and end only run on the laptop
export const onPhone = () => !!window.__depotLocal;
export const phoneNote = () => t('sim.phone_note');
const post = (url, body) => fetch(url, { method: 'POST', ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) }).then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || t('common.error')); return j; });

/** Runs an action of the Sim-Depot (start, end, Claude round) and reloads the account afterwards. */
export function useSimAction(reload) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const act = async (url, confirmText, body) => {
    if (confirmText && !(await confirmDialog(confirmText))) return;
    setBusy(true); setMsg(null);
    try { const r = await post(url, body); setMsg(r.message || 'OK'); await reload?.(); } catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  return { busy, msg, act };
}

/** The real-money depot is its own book: it has the same views, but its words say what it is. */
export const isLive = (sim) => sim?.book === 'live';
const askCapital = async () => {
  const v = await promptDialog(t('sim.ask_capital'));
  const n = Number(String(v ?? '').replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
};
export async function startRun(live, act) {
  if (!live) return act('/api/sim/start', t('sim.start_confirm'));
  const capital = await askCapital();
  return capital ? act('/api/live/start', t('sim.live_start_confirm'), { capital }) : undefined;
}

/** Which AI model trades the Sim-Depot (pinned in sim_agent.py). */
export const simModelName = (sim) => sim?.instructions?.model_name || sim?.agent?.model_name || null;
export const isOldRun = (sim) => { const runs = sim.runs || []; return runs.length > 1 && sim.run.run_id !== Math.max(...runs.map((r) => r.run_id)); };
